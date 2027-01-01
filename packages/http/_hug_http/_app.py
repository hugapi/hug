"""Answer one request. This knows nothing of servers, sockets or threads."""

import json
import re
import sys
import traceback
from urllib.parse import parse_qsl, unquote_to_bytes

import hug
from hug._errors import public_correction

from ._routes import BODY, EMPTY, UNSAFE, operations

GUARDED = (
    ("cache-control", "no-store"),
    (
        "content-security-policy",
        (
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        ),
    ),
)
JSON = ("content-type", "application/json")
ITEMS = 128
SHAPE = (
    "Expected one JSON object with unique field names. Use nested objects instead "
    "of dotted keys."
)
# For each kind: the code, and what is asked for. Both are part of the contract.
KINDS = {
    "str": ("invalid_text", "text"),
    "int": ("invalid_integer", "an integer"),
    "float": ("invalid_float", "a number"),
    "bool": ("invalid_boolean", "true or false"),
    "path": ("invalid_text", "text"),
    "date": ("invalid_date", "a date such as 2026-12-31"),
    "time": ("invalid_time", "a local time such as 14:30"),
    "datetime": ("invalid_text", "text"),
}
MOMENT = "Expected an ISO date and time with optional UTC offset."


class Request:
    """What a check may ask about a call. It has the headers and not the body."""

    def __init__(self, method, path, headers):
        self.method, self.path = method, path
        self.headers = {name.lower(): value for name, value in headers}
        self.context, self.env = {}, {}

    def get_header(self, name, default=None):
        return self.headers.get(name.lower(), default)


class _Refused(Exception):
    """An answer that is known before the function runs."""

    def __init__(self, status, errors=None):
        self.status, self.errors = status, errors


def _issue(source, field, code, message):
    return {"source": source, "field": field, "code": code, "message": message}


def _malformed():
    return _Refused(
        400, [_issue("request", "", "invalid_request", "Invalid request arguments.")]
    )


def _encoded(value):
    """Keys are sorted, as the server of hug-dev does, so equal data is equal text."""
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _object(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("A name stands twice.")
    return found


def _document(body):
    """A JSON object, read strictly: no repeated name, NaN or half a character."""

    def constant(name):
        raise ValueError(name)

    try:
        text = body.decode("utf-8")
        if text[:1] == "\ufeff":
            raise ValueError("A byte order mark is no JSON.")
        found = json.loads(text, object_pairs_hook=_object, parse_constant=constant)
        if type(found) is not dict or any("." in name for name in found):
            raise ValueError("Expected an object.")
        json.dumps(found, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise _Refused(400, [_issue("body", "", "invalid_json", SHAPE)]) from None
    if not _holds(found):
        message = "JSON number is outside the supported range."
        raise _Refused(400, [_issue("body", "", "invalid_json", message)])
    return found


def _holds(value):
    """Whether a float can hold every number."""
    if type(value) is dict:
        return all(map(_holds, value.values()))
    if type(value) is list:
        return all(map(_holds, value))
    if type(value) in (int, float):
        try:
            return abs(float(value)) != float("inf")
        except OverflowError:
            return False
    return True


class App:
    """The routes of a group, ready to answer."""

    def __init__(self, group):
        self.operations = operations(group)
        self.tree = {}
        for operation in self.operations:
            methods = self.tree.setdefault(operation.shape, {})
            methods[operation.method] = operation
        # A fixed part is a better match than a parameter, from left to right.
        self.shapes = sorted(
            self.tree, key=lambda shape: [part == "{}" for part in shape]
        )
        self.schema = None
        if ("openapi.json",) not in self.tree:
            from ._openapi import document

            self.schema = json.dumps(document(group, self.operations)).encode()

    def limit(self, method, target):
        """The largest body that this request may have."""
        methods = self._match(target.partition("?")[0])
        operation = methods and methods.get(method.lower())
        return operation.limit if operation else 65536

    def _match(self, path):
        parts = path[1:].split("/")
        for shape in self.shapes:
            if len(shape) == len(parts) and all(
                part != "" if wanted == "{}" else part == wanted
                for wanted, part in zip(shape, parts, strict=True)
            ):
                return self.tree[shape]
        return None

    def answer(self, method, target, headers=(), body=b""):
        """Return the status, the headers and the body."""
        path, mark, query = target.partition("?")
        method = method.lower()
        if path == "/openapi.json" and self.schema is not None:
            if method != "get":
                return self._reply(405, allow="GET")
            return self._reply(200, self.schema)
        methods = self._match(path)
        if methods is None:
            other = path[:-1] if path.endswith("/") else path + "/"
            if other and self._match(other):
                return 307, [("location", other + mark + query), _length(b"")], b""
            return 404, [_length(b"")], b""
        operation = methods.get(method)
        if operation is None:
            return self._reply(405, allow=", ".join(sorted(methods)).upper())
        request = Request(method.upper(), path, headers)
        try:
            status, data = self._run(operation, request, path, query, body)
        except _Refused as refused:
            status, data = refused.status, None
            if refused.errors is not None:
                if status == 400 and refused.errors[0]["source"] != "request":
                    status = operation.invalid
                data = _encoded({"errors": refused.errors})
        except PermissionError:
            status, data = 403, None
        except hug.Busy as error:
            if error.args:  # It may say more than the caller should read.
                traceback.print_exc(file=sys.stderr)
                return self._reply(500)
            message = "The application is busy. Wait a moment, then submit again."
            status, data = 503, _encoded({"code": "busy", "error": message})
        except Exception:  # noqa: BLE001 - the caller learns nothing about it
            traceback.print_exc(file=sys.stderr)
            status, data = 500, None
        status, fields, data = self._reply(status, data)
        return status, fields, b"" if method == "head" else data

    @staticmethod
    def _reply(status, data=None, allow=None):
        fields = [JSON] if data is not None else []
        if allow:
            fields.append(("allow", allow))
        data = data or b""
        return status, [*fields, *GUARDED, _length(data)], data

    def _run(self, operation, request, path, query, body):
        given = self._body(operation, request, body)
        self._permit(operation, request)
        values, places = self._collect(operation, path, query, given)
        checked = self._check(operation, values, places)
        try:
            result = operation.prepared.run(checked)
        except hug.InputError as error:
            correction = public_correction(error)
            if correction is None or correction[0] not in operation.inputs:
                raise RuntimeError("A correction must name an input.") from error
            place = places.get(correction[0]) or self._place(operation, correction[0])
            issue = _issue(place, correction[0], "input_error", correction[1])
            raise _Refused(400, [issue]) from None
        shown = operation.publish(result)
        if operation.status in EMPTY:
            if shown is not None:
                raise TypeError(f"Return None with status {operation.status}.")
            return operation.status, None
        return operation.status, _encoded(shown)

    @staticmethod
    def _permit(operation, request):
        for check, wanted in operation.checks:
            allowed = check(**{name: _SUPPLY[name](request) for name in wanted})
            if allowed is not True:
                raise PermissionError("A check must return True to allow the call.")

    @staticmethod
    def _place(operation, name):
        if name in operation.names:
            return "path"
        return "body" if operation.method in BODY else "query"

    @staticmethod
    def _body(operation, request, body):
        """The values in the body: an object, pairs of a form, or nothing."""
        if operation.method not in BODY:
            if body:
                raise _malformed()
            return {}
        if len(body) > operation.limit:
            raise _Refused(413)
        if not body:
            return {}
        media = request.get_header("content-type", "").partition(";")[0].strip().lower()
        if media == "application/json" or media.endswith("+json"):
            return _document(body)
        if media != "application/x-www-form-urlencoded":
            raise _Refused(415)
        found = {}
        try:
            pairs = parse_qsl(
                body.decode("ascii"), keep_blank_values=True, errors="strict"
            )
        except ValueError:
            raise _malformed() from None
        for name, value in pairs:
            found.setdefault(name, []).append(value)
        for name, parts in found.items():
            if len(parts) > 1 and not operation.inputs.get(name, {}).get("many"):
                raise _malformed()
        return _Form(found)

    def _collect(self, operation, path, query, given):
        """Bring the values together. Each may stand in one place only."""
        parts = path[1:].split("/")
        values, places = {}, {}
        for shape, part in zip(operation.parts, parts, strict=True):
            if shape[:1] == "{":
                raw = unquote_to_bytes(part)
                try:
                    value = raw.decode("utf-8")
                except UnicodeDecodeError:
                    raise _malformed() from None
                if re.search(UNSAFE, value):
                    raise _malformed()
                values[shape[1:-1]], places[shape[1:-1]] = value, "path"
        found = {}
        for name, value in parse_qsl(query, keep_blank_values=True, errors="replace"):
            found.setdefault(name, []).append(value)
        takes_body = operation.method in BODY
        for name, texts in found.items():
            if name in values:
                place = "query" if takes_body else "path"
                raise self._twice(place, name, "Supply this value only in the path.")
            many = operation.inputs.get(name, {}).get("many")
            if takes_body and name not in operation.inputs:
                message = "Use a declared request parameter."
                issue = _issue("query", name, "unexpected_source", message)
                raise _Refused(400, [issue])
            if name in given or takes_body and len(texts) > 1 and not many:
                message = "Supply this value in only one location."
                raise self._twice("query", name, message)
            if len(texts) > 1 and not many:
                message = "Supply scalar query parameters once."
                raise self._twice("query", "", message)
            values[name], places[name] = texts if many else texts[0], "query"
        form = isinstance(given, _Form)
        for name, value in given.items():
            if name in values:
                raise self._twice("path", name, "Supply this value only in the path.")
            if form and not operation.inputs.get(name, {}).get("many"):
                value = value[0]
            values[name] = value
            places[name] = "form" if form else "body"
        return values, places

    @staticmethod
    def _twice(place, name, message):
        return _Refused(400, [_issue(place, name, "duplicate_source", message)])

    def _check(self, operation, values, places):
        """Report everything that is wrong at once, in the order of the function."""
        errors = [
            _issue(_shown(places[name]), name, "unexpected", "Unexpected argument.")
            for name in sorted(values)
            if name not in operation.inputs
        ]
        prepared, checked = operation.prepared, {}
        texts = {n: v for n, v in values.items() if places[n] != "body"}
        data = {n: v for n, v in values.items() if places[n] == "body"}
        # Dates have one spelling on the wire, also in a query.
        wire = {
            name: texts.pop(name)
            for name in list(texts)
            if operation.inputs.get(name, {}).get("kind") in _WIRE
        }
        problems = {}
        for part, source in ((texts, "text"), (data | wire, "json")):
            right, wrong = prepared.examine(part, source)
            checked |= right
            problems |= wrong
        late = []
        for name, item in operation.inputs.items():
            place = _shown(places.get(name) or self._place(operation, name))
            if name not in values:
                if item["required"]:
                    message = f"{name} is required."
                    errors.append(_issue(place, name, "required", message))
                continue
            if item["kind"] == "datetime" and name in problems:
                given = values[name]
                if type(given) is str:  # Right so far, and read after the rest.
                    late.append(_issue(place, name, "input_error", MOMENT))
                    continue
            code = self._code(item, values[name], checked.get(name), name in problems)
            if code:
                text = _sentence(item, code, problems.get(name, ""))
                errors.append(_issue(place, name, code, f"{name} {text}"))
        if errors or late:
            path = [issue for issue in errors if issue["source"] == "path"]
            if operation.method in BODY and path:
                errors = path  # The body says nothing without its address.
            raise _Refused(400, errors or late)
        return checked

    @staticmethod
    def _code(item, given, value, wrong):
        kind = KINDS[item["kind"]][0]
        if (
            item.get("many")
            and given is not None
            and (type(given) is not list or len(given) > ITEMS)
        ):
            return "invalid_list"
        if not wrong:
            # The wire has 64 bits for an integer, as the description says.
            numbers = value if type(value) is list else [value]
            wide = any(type(n) is int and not -(2**63) <= n < 2**63 for n in numbers)
            return kind if wide and item["kind"] == "int" else None
        parts = given if type(given) is list else [given]
        if item.get("choices"):
            return "invalid_choice"
        if item.get("requirement") and _fits(item, parts):
            formats = {"email": "invalid_email", "nonempty": "empty"}
            return formats.get(item.get("format"), "outside_bounds")
        return kind


_WIRE = ("path", "date", "time", "datetime")
_SUPPLY = {"request": lambda r: r, "context": lambda r: r.context}


class _Form(dict):
    """Values of a form. Each is a list of text."""


def _shown(place):
    return "body" if place == "form" else place


def _fits(item, values):
    """Whether the type is right, so that only the rule can be wrong."""
    from hug._check import _reader

    plain = {"kind": item["kind"], "nullable": item.get("nullable")}
    return any(
        _reader(plain, source)(value)[1] is None
        for source in ("json", "text")
        for value in values
        if type(value) is str or source == "json"
    )


def _sentence(item, code, problem):
    """The words of the core after the name of the input."""
    if code == "invalid_list":
        return f"must be a list of up to {ITEMS} values."
    wrong, wanted = KINDS[item["kind"]]
    if code == wrong:
        return f"must be {wanted}."
    return problem[0].lower() + problem[1:]


def _length(data):
    return "content-length", str(len(data))


def local(target):
    """Whether this can be the target of a request to one server."""
    return target.startswith("/") and not target.startswith("//") and "#" not in target

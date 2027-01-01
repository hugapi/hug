"""Answer one request. This knows nothing of servers, sockets or threads."""

import json
import re
import sys
import traceback
from urllib.parse import parse_qsl, unquote_to_bytes

import hug
from hug._errors import public_correction
from hug._meaning import _Content
from hug._public import planning
from hug._wire import examine, flatten, issue_of

from ._routes import AGREED, BODY, EMPTY, UNSAFE, operations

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
SHAPE = (
    "Expected one JSON object with unique field names. Use nested objects instead "
    "of dotted keys."
)


class Request:
    """What a check may ask about a call. It has the headers and not the body.

    Combine Accept lines in order. For other repeated headers, a checked call
    cannot know which value a proxy acted on and refuses the request.
    """

    def __init__(self, method, path, headers):
        names = [name.lower() for name, _ in headers]
        self.repeated = {name for name in names if names.count(name) > 1}
        self.method, self.path = method, path
        self.headers = {name.lower(): value for name, value in headers}
        if "accept" in self.repeated:
            self.headers["accept"] = ", ".join(
                value for name, value in headers if name.lower() == "accept"
            )
            self.repeated.remove("accept")
        self.context, self.env = {}, {}

    def get_header(self, name, default=None):
        return self.headers.get(name.lower(), default)


class _Refused(Exception):
    """An answer that is known before the function runs."""

    def __init__(self, status, errors=None):
        self.status, self.errors = status, errors


def _malformed():
    return _Refused(
        400, [issue_of("request", "", "invalid_request", "Invalid request arguments.")]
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
    if len(found) != len(pairs) or any("." in name for name in found):
        raise ValueError("A name stands twice, or has a dot.")
    return found


def _document(body, whole):
    """A JSON object, read strictly: no repeated name, NaN or half a character."""

    def constant(name):
        raise ValueError(name)

    try:
        text = body.decode("utf-8")
        if text[:1] == "\ufeff":
            raise ValueError("A byte order mark is no JSON.")
        found = json.loads(
            text,
            object_pairs_hook=_object,
            parse_constant=constant,
            parse_int=_whole,
        )
        if type(found) is not dict and not whole:
            raise ValueError("Expected an object.")
        json.dumps(found, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        words = SHAPE.replace("JSON object", "JSON value") if whole else SHAPE
        raise _Refused(400, [issue_of("body", "", "invalid_json", words)]) from None
    if not _holds(found):
        message = "JSON number is outside the supported range."
        raise _Refused(400, [issue_of("body", "", "invalid_json", message)])
    return found


def _whole(text):
    """Python stops at 4,300 digits, and no float holds even a tenth of that."""
    return int(text) if len(text) <= 400 else float("inf")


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

    @planning()
    def __init__(self, group, prefix=""):
        self.operations, self.prefix = operations(group), prefix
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
        request = Request(method.upper(), path, headers)
        if "content-type" in request.repeated:
            return 400, [], b""
        if path == "/openapi.json" and self.schema is not None:
            if method != "get":
                return self._reply(405, allow="GET")
            return self._reply(200, self.schema)
        methods = self._match(path)
        if methods is None:
            other = path[:-1] if path.endswith("/") else path + "/"
            if other and self._match(other):
                place = "location", self.prefix + other + mark + query
                return 307, [place, _length(b"")], b""
            return 404, [_length(b"")], b""
        operation = methods.get(method)
        if operation is None:
            return self._reply(405, allow=", ".join(sorted(methods)).upper())
        media = JSON
        vary = False
        try:
            status, data, media, vary = self._run(operation, request, path, query, body)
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
        status, fields, data = self._reply(status, data, media=media)
        if vary:
            fields.append(("vary", "Accept"))
        return status, fields, b"" if method == "head" else data

    @staticmethod
    def _reply(status, data=None, allow=None, *, media=JSON):
        fields = [media] if data is not None else []
        if allow:
            fields.append(("allow", allow))
        data = data or b""
        return status, [*fields, *GUARDED, _length(data)], data

    def _run(self, operation, request, path, query, body):
        given = self._body(operation, request, body)
        guarded = operation.checks or operation.confirm
        if request.repeated if guarded else "authorization" in request.repeated:
            raise _malformed()
        self._permit(operation, request)
        if operation.confirm and request.get_header(AGREED, "").lower() != "yes":
            issue = issue_of(
                "header", AGREED, "confirmation_required", operation.confirm
            )
            raise _Refused(428, [issue])
        values, places = self._collect(operation, path, query, given)
        checked = self._check(operation, values, places)
        accept = (
            "*/*" if operation.status in EMPTY else request.get_header("accept", "*/*")
        )
        offered = [] if operation.output else ["application/json"]
        if operation.human or operation.output:
            offered.append("text/plain")
        try:
            choice = _choose(accept, offered)
        except ValueError:
            raise _Refused(400) from None
        if not choice and operation.status not in EMPTY:
            raise _Refused(406)
        text = False
        human = None
        vary = False

        def publish(result):
            nonlocal text, human, vary
            vary = bool(
                operation.human
                and not operation.output
                and (not operation.dynamic or operation.runtime_text(result))
            )
            if (
                not operation.output
                and operation.dynamic
                and operation.status not in EMPTY
                and isinstance(result, _Content)
            ):
                text = vary = True
                return str(result)
            if vary and choice == "text/plain":
                text = True
                human = operation.human(result)
                if not operation.prepared.description["guarantees"]:
                    return human
            return operation.publish(result)

        try:
            shown = operation.prepared.run(checked, confirmed=True, publish=publish)
        except hug.InputError as error:
            correction = public_correction(operation.prepared.correct(error))
            if correction is None or correction[0] not in operation.inputs:
                raise RuntimeError("A correction must name an input.") from error
            place = places.get(correction[0]) or self._place(operation, correction[0])
            issue = issue_of(place, correction[0], "input_error", correction[1])
            raise _Refused(400, [issue]) from None
        if operation.status not in EMPTY:
            actual = "text/plain" if text or operation.output else "application/json"
            if not _choose(accept, [actual]):
                raise _Refused(406)
        if human is not None:
            shown = human
        if operation.output:
            try:
                shown = operation.output(shown)
            except Exception:  # noqa: BLE001 - withhold application details
                raise RuntimeError(
                    "Output formatting failed. Check the outcome."
                ) from None
            text = True
        if text:
            if type(shown) is not str:
                raise TypeError("Return text from the HTTP formatter.")
            return (
                operation.status,
                shown.encode(),
                ("content-type", "text/plain; charset=utf-8"),
                vary,
            )
        if operation.status in EMPTY:
            if shown is not None:
                raise TypeError(f"Return None with status {operation.status}.")
            return operation.status, None, JSON, False
        return operation.status, _encoded(shown), JSON, vary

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
            found = _document(body, operation.whole)
            return {operation.whole: found} if operation.whole else found
        if media != "application/x-www-form-urlencoded" or operation.whole:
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
            if takes_body and (name not in operation.inputs or "." in name):
                message = "Use a declared request parameter."
                code = "duplicate_source" if name in given else "unexpected_source"
                issue = issue_of("query", name, code, message)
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
        return _Refused(400, [issue_of(place, name, "duplicate_source", message)])

    def _check(self, operation, values, places):
        """Report everything that is wrong at once, in the order of the function."""
        shapes = []
        if operation.method in BODY and "form" not in places.values():
            body = {n: v for n, v in values.items() if places[n] == "body"}
            body, shapes = flatten(operation.inputs, body)
            values = {n: v for n, v in values.items() if places[n] != "body"} | body
            places = {name: places.get(name, "body") for name in values}
        shown = {name: _shown(place) for name, place in places.items()}
        for name in operation.inputs:
            shown.setdefault(name, self._place(operation, name))
        text = {name for name, place in places.items() if place != "body"}
        checked, errors = examine(
            operation.prepared, operation.inputs, values, text, shown
        )
        if errors or shapes:
            path = [issue for issue in errors if issue["source"] == "path"]
            if operation.method in BODY and path:
                errors = path  # The body says nothing without its address.
            if shapes:
                # Without its objects, nothing can be said about the body.
                given = [name for name in values if shown[name] != "body"]
                errors = [i for i in errors if i["field"] in given] or shapes
            for issue in errors:
                issue["field"] = _public(issue["field"])
            raise _Refused(400, errors)
        return checked


_SUPPLY = {"request": lambda r: r, "context": lambda r: r.context}


class _Form(dict):
    """Values of a form. Each is a list of text."""


def _public(name):
    """Do not repeat a private name. The part before it is enough."""
    at = f".{name}".find("._")
    return name if at < 0 else name[: max(at - 1, 0)]


def _shown(place):
    return "body" if place == "form" else place


def _length(data):
    return "content-length", str(len(data))


def local(target):
    """Whether this can be the target of a request to one server."""
    return target.startswith("/") and not target.startswith("//") and "#" not in target


def _choose(accept, offered):
    """A more specific range overrides a wildcard, including a refusal."""
    candidates = []
    for index, part in enumerate(accept.lower().split(",")):
        media, *params = map(str.strip, part.split(";"))
        q = 1.0
        for param in params:
            if param.startswith("q="):
                q = float(param[2:])
                if not 0 <= q <= 1:
                    raise ValueError
        candidates.append((media, q, -index))
    matches = []
    for index, key in enumerate(offered):
        ranges = ("*/*", key.split("/")[0] + "/*", key)
        best = max(
            ((ranges.index(m), q, i) for m, q, i in candidates if m in ranges),
            default=None,
        )
        if best and best[1]:
            matches.append((best[1], best[0], best[2], -index, key))
    return max(matches)[-1] if matches else None

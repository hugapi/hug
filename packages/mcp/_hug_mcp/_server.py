"""Tools for an AI client. Each is an ordinary function with its own rules."""

import json
import re
import sys
import traceback
import typing
from collections.abc import Callable, Iterable, Mapping

import hug
from hug._check import GuaranteeError, _own, permit
from hug._errors import _safe_message, public_correction
from hug._formats import (
    dynamic_result,
    formats,
    human_projection,
    paired_views,
    projection,
)
from hug._group import _checks
from hug._json_schema import entries, result
from hug._public import planning
from hug._sensitive import _sensitive
from hug._wire import examine, flatten
from hug.running import execution

from ._convert import convert, strictly

_Checks = Callable[[], bool] | Iterable[Callable[[], bool]] | None
F = typing.TypeVar("F", bound=Callable[..., typing.Any])
# What a tool takes here. Each says something that any MCP client can read.
VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
# The input that a tool gets when its function asks for a person's agreement.
AGREED = "confirm"
HINTS = {
    "read": {"readOnlyHint": True},
    "change": {"readOnlyHint": False, "destructiveHint": False},
    "delete": {"readOnlyHint": False, "destructiveHint": True},
}
UNKNOWN = "Tool failed. Check the outcome before trying again."
# hug-dev has these too, with the SDK of MCP.
MORE = frozenset(
    [
        "Image",
        "Result",
        "as_tools",
        "completion",
        "disable",
        "elicit",
        "enable",
        "from_openapi",
        "hide",
        "http_app",
        "in_request",
        "log",
        "mount",
        "progress",
        "prompt",
        "render_prompt",
        "request_id",
        "reset",
        "resource",
        "show",
        "state",
        "versions",
        "with_context",
    ]
)


def _more(name):
    return ImportError(
        f"MCP.{name} needs hug-dev and the SDK of MCP. Install them with: "
        'pip install "hug[mcp-sdk]"',
        name="_hug_dev",
    )


class _Names(type):
    """Say what to install for a name of the class that is not here."""

    def __getattr__(cls, name):
        if name in MORE:
            raise _more(name)
        raise AttributeError(f"type object 'MCP' has no attribute {name!r}")


class MCP(metaclass=_Names):
    """Named functions for one MCP server, and nothing that was not named."""

    class Error(ValueError):
        """A public failure of a tool. Never include private values."""

    class InvalidArguments(Error):
        """The arguments were refused, and the function did not run."""

    def __init__(
        self,
        name: str = "hug",
        instructions: str | None = None,
        *,
        version: str | float | None = None,
        strict_input_validation: bool = False,
        requires: _Checks = None,
        **more: typing.Any,
    ) -> None:
        """requires guards every tool, as it does for hug.Group.

        It is a function without arguments that returns True to allow a call, or a
        list of them. Without it whoever can start the server can use the tools.
        """
        for setting in more:
            raise _more(f"{setting}=")
        if type(name) is not str or not name.strip():
            raise ValueError("Use text for the name of the server.")
        self.name, self.instructions = name, instructions
        self.version = None if version is None else str(version)
        self.strict_input_validation = strict_input_validation
        self.requires = _checks(requires)
        self._tools: dict[str, tuple[Callable[..., typing.Any], dict[str, typing.Any]]]
        self._tools, self._ready = {}, None

    def __getattr__(self, name: str) -> typing.Any:
        if name in MORE:
            raise _more(name)
        raise AttributeError(f"'MCP' object has no attribute {name!r}")

    @typing.overload
    def tool(self, fn: F) -> F: ...
    @typing.overload
    def tool(
        self,
        fn: str | None = None,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: Mapping[str, typing.Any] | None = None,
        requires: _Checks = None,
        **more: typing.Any,
    ) -> Callable[[F], F]: ...
    def tool(
        self,
        fn: typing.Any = None,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: Mapping[str, typing.Any] | None = None,
        requires: _Checks = None,
        **more: typing.Any,
    ) -> typing.Any:
        """Offer a function as a tool. It stays an ordinary function."""
        for setting in more:
            raise _more(f"tool({setting}=)")
        if type(fn) is str:
            if name is not None:
                raise TypeError("Give the name of the tool once.")
            fn, name = None, fn
        said = {"title": title, "description": description, "annotations": annotations}
        said["requires"] = (*self.requires, *_checks(requires))

        def offer(function):
            if not callable(function):
                raise TypeError("Register a Python function.")
            given = function.__name__ if name is None else name
            if type(given) is not str or not re.fullmatch(
                r"[\w.-]{1,128}", given, re.ASCII
            ):
                raise ValueError(
                    f"Invalid MCP registration: {given!r}. Use letters, digits, "
                    "dots, dashes and underscores."
                )
            if given in self._tools:
                raise ValueError(f"Duplicate MCP registration: {given!r}")
            self._tools[given] = function, said
            self._ready = None
            return function

        return offer if fn is None else offer(fn)

    def run(self, *, transport: str = "stdio", **more: typing.Any) -> None:
        """Serve one client over standard input and output, until it leaves."""
        for setting in more:
            raise _more(f"run({setting}=)")
        if transport != "stdio":
            raise _more(f"run(transport={transport!r})")
        from ._stdio import serve

        serve(self)

    def _compiled(self):
        if self._ready is None:
            self._ready = {
                name: Tool(name, function, said)
                for name, (function, said) in self._tools.items()
            }
        return self._ready


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _trimmed(schema):
    """An object that requires nothing does not say so."""
    if "properties" in schema:
        for part in schema["properties"].values():
            _trimmed(part)
        if not schema["required"]:
            del schema["required"]
    return schema


def _unsized(schema):
    """A record without the number formats of OpenAPI."""
    if "properties" in schema:
        for name, part in schema["properties"].items():
            schema["properties"][name] = _unsized(part)
    elif isinstance(schema.get("items"), dict):
        schema["items"] = _unsized(schema["items"])
    if schema.get("format") in ("int64", "double"):
        del schema["format"]
    return schema


def _adapted(schema):
    """The schema without the number formats of OpenAPI, and null as a choice."""
    if isinstance(schema, list):
        return [_adapted(part) for part in schema]
    if not isinstance(schema, dict):
        return schema
    found = {
        key: value if key in ("default", "enum", "required") else _adapted(value)
        for key, value in schema.items()
        if (key, value) not in (("format", "int64"), ("format", "double"))
    }
    if isinstance(found.get("type"), list):
        kept = {key: found.pop(key) for key in ("default",) if key in found}
        found["type"] = found["type"][0]
        found.get("enum", [None]).pop()
        if "enum" in found and None in found["enum"]:
            found["enum"].remove(None)
        found = {"anyOf": [found, {"type": "null"}], **kept}
    return found


class Tool:
    """One function, described and ready to call."""

    @planning()
    def __init__(self, name, function, said):
        self.name, self.requires = name, said["requires"]
        try:
            self._prepare(function)
        except (TypeError, ValueError) as error:
            raise type(error)(f"Tool {name}: {error}") from None
        shown = self.prepared.description["text"]
        words = name.replace("_", " ").replace("-", " ").title()
        self.about = {
            "name": name,
            "title": said["title"] or words,
            "description": said["description"] or shown or None,
            "inputSchema": self._takes(),
            "outputSchema": self._gives(),
            "annotations": self._hints(said["annotations"]) or None,
        }
        self.about = {k: v for k, v in self.about.items() if v is not None}

    def _prepare(self, function):
        self.prepared = hug.prepare(function)
        for name, marks in self.prepared.markers.items():
            # How a command spells an input says nothing about a tool.
            if any(type(m).__module__.partition(".")[0] != "_hug_cli" for m in marks):
                raise TypeError(f"{name}: a tool cannot keep what this type says.")
        self.inputs = {
            item["name"]: _own(item) for item in self.prepared.description["inputs"]
        }
        for name in self.inputs:
            if _sensitive(name):  # A model would read it, and a log keep it.
                raise ValueError(f"{name}: secret values require a custom interface")
        hints = typing.get_type_hints(self.prepared.function, include_extras=True)
        self.hint = hints.get("return", typing.Any)
        self.converters = formats(function, "json", "mcp")
        self.publish = projection(self.hint, self.converters)
        self.human = human_projection(function, self.hint)

    def _hints(self, given):
        """What the function says it does, in the words that AI clients act on."""
        said = HINTS.get(self.prepared.description.get("action", {}).get("kind"), {})
        given = dict(given or {})
        for name, value in said.items():
            if given.setdefault(name, value) is not value:
                raise ValueError(f"{name} disagrees with hug.action.")
        return given

    def permitted(self):
        try:
            permit(self.requires)
        except PermissionError:
            return False
        return True

    def _takes(self):
        schema = entries(self.inputs)
        shapes, needed = schema["properties"], schema["required"]
        for name, shape in shapes.items():
            inside = "properties" in shape
            shapes[name] = _unsized(shape) if inside else _adapted(shape)
        if text := self.prepared.confirm:
            if AGREED in shapes:
                raise ValueError(f"{AGREED}: this name is taken to ask a person.")
            about = f"Ask the person first, and set this only if they agree. {text}"
            shapes[AGREED] = {"type": "boolean", "description": about}
            needed.append(AGREED)
        return _trimmed(schema)

    def _gives(self):
        """Structured content is an object, so anything else goes under result."""
        self.wrapped = False
        if (
            dynamic_result(self.hint)
            or (self.hint in (None, type(None)) and type(None) not in self.converters)
            or (
                self.hint in (list, tuple, set)
                and self.hint not in self.converters
                and not self.human
            )
        ):
            return None
        schema = _moments(
            _adapted(result(self.hint, converters=self.converters, semantic=True))
        )
        if schema.get("type") == "object":
            return schema
        self.wrapped = True
        return {
            "type": "object",
            "properties": {"result": schema},
            "required": ["result"],
            # MCP clients of other tools know this name for the same thing.
            "x-fastmcp-wrap-result": True,
        }

    def call(self, given, strict, report):
        """The result as MCP has it. What fails says whether the function ran."""
        if not self.permitted():
            return failed("Permission denied.") | {"_meta": {"hug/error": "denied"}}
        if text := self.prepared.confirm:
            if given.get(AGREED) is not True:
                return refused(
                    f"{text} Ask the person, and call again with {AGREED} set to "
                    "true if they agree."
                )
            given = {name: value for name, value in given.items() if name != AGREED}
        readable = _readable(given)
        if strict and readable:
            given, missing = flatten(self.inputs, given)
            if missing or not strictly(self.inputs, given):
                return refused(
                    "Invalid tool arguments. Check required fields and types."
                )
        else:
            given, problem = convert(self.inputs, given)
            if problem:
                return refused(problem)
            if not readable:
                return refused("Input validation failed. Invalid arguments.")
            given, missing = flatten(self.inputs, given)
            if missing:
                return refused(_said(missing, self.inputs, given))
        places = dict.fromkeys((*self.inputs, *given), "body")
        checked, issues = examine(self.prepared, self.inputs, given, (), places)
        if issues:
            return refused(_said(issues, self.inputs, given))
        human = None

        def publish(raw):
            nonlocal human
            if not self.human:
                return self.publish(raw)
            with paired_views():
                public = self.publish(raw)
                human = self.human(raw)
                return public

        try:
            with execution(report):
                value = self.prepared.run(
                    checked,
                    confirmed=True,
                    publish=publish,
                )
        except hug.InputError as error:
            correction = public_correction(self.prepared.correct(error))
            if correction is None or correction[0] not in self.inputs:
                return self._failed()
            field, message = correction
            issue = {"code": "input_error", "field": field, "message": message}
            return failed(message, {"errors": [issue]})
        except hug.Busy as error:
            if error.args:  # It may say more than the client should read.
                return self._failed()
            return failed("The tool is busy and declined this call.")
        except MCP.Error as error:
            # Only one line that the function wrote for the client. A subclass
            # may say more, and InvalidArguments cannot be true after a call.
            if type(error) is not MCP.Error or len(error.args) != 1:
                return self._failed()
            text = error.args[0]
            return failed(text) if _safe_message(text) else self._failed()
        except GuaranteeError as error:
            if "finite number" in str(error):
                return failed(
                    "The tool returned a non-finite float. Check the outcome before "
                    "trying again."
                )
            return self._failed()
        except Exception:  # noqa: BLE001 - the client learns nothing about it
            return self._failed()
        return self._reply(value, human)

    @staticmethod
    def _failed():
        traceback.print_exc(file=sys.stderr)
        return failed(UNKNOWN)

    def _reply(self, value, human):
        content = []
        if value is not None or self.wrapped or human is not None:
            text = value if type(value) is str else encoded(value)
            if type(value) in (dict, list):
                value = json.loads(text)  # In the same order as the text.
            if human is not None:
                text = human if type(human) is str else encoded(human)
            content = [{"type": "text", "text": text}]
        reply = {"content": content, "isError": False}
        if self.wrapped or (human is not None and type(value) is not dict):
            reply["structuredContent"] = {"result": value}
            reply["_meta"] = {"fastmcp": {"wrap_result": True}}
        elif type(value) is dict:
            reply["structuredContent"] = value
        return reply


def _readable(given):
    """Whether all text is whole, and no name could mean a field of a record.

    Half of a surrogate pair is no character.
    """
    if _dotted(given):
        return False
    try:
        json.dumps(given, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _dotted(value):
    if isinstance(value, dict):
        return any("." in name or _dotted(part) for name, part in value.items())
    return isinstance(value, list) and any(map(_dotted, value))


def _moments(schema):
    """Say that a result is a time. Its text is Python's, as the words explain."""
    if isinstance(schema, list):
        return [_moments(part) for part in schema]
    if not isinstance(schema, dict):
        return schema
    formats = {
        "Local wall time without an offset": "time",
        "ISO datetime with optional UTC offset": "date-time",
    }
    found = {key: _moments(value) for key, value in schema.items()}
    if type(schema.get("description")) is str and schema["description"] in formats:
        found["format"] = formats[schema["description"]]
    return found


def _said(issues, inputs, given):
    """The issues in the words that models know from other MCP servers."""
    if issues[0]["code"] == "input_error":  # Only a moment ends this way.
        name = issues[0]["field"]
        return f"Invalid {name}: Input should be a valid datetime in ISO format."
    return "Input validation failed. " + " ".join(
        _sentence(issue, inputs.get(issue["field"]), given) for issue in issues
    )


def _sentence(issue, item, given):
    name, code = issue["field"], issue["code"]
    if code == "required":
        return f"{name} is missing and required."
    if "." in name:
        return issue["message"]
    if code == "invalid_choice" and 1 < len(item["choices"]) <= 16:
        *first, last = map(repr, item["choices"])
        return f"{name}: Input should be {', '.join(first)} or {last}."
    if code == "outside_bounds" and type(given[name]) in (int, float):
        limits = item["limits"]
        if "ge" in limits and given[name] < limits["ge"]:
            return f"{name}: Input should be greater than or equal to {limits['ge']}."
        if "le" in limits and given[name] > limits["le"]:
            return f"{name}: Input should be less than or equal to {limits['le']}."
    return issue["message"]


def failed(text, data=None):
    reply = {"content": [{"type": "text", "text": text}], "isError": True}
    return reply | ({"structuredContent": data} if data else {})


def refused(text):
    """The function did not run, so the client may correct itself and try again."""
    return failed(text) | {"_meta": {"hug/error": "invalid_arguments"}}


class Session:
    """The conversation with one client, one message at a time.

    notify takes a message that the client did not ask for.
    """

    def __init__(self, app, notify=lambda message: None):
        self.app, self.tools, self.notify = app, app._compiled(), notify
        self.begun = False

    def answer(self, message):
        """The reply to one decoded message, or None for a notification."""
        if (
            type(message) is not dict
            or message.get("jsonrpc") != "2.0"
            or type(message.get("method")) is not str
        ):
            # Also an answer to a request, which this server never sends.
            replied = type(message) is dict and {"result", "error"} & message.keys()
            return None if replied else _error(None, -32600, "Invalid request")
        if "id" not in message:
            return None
        number, method = message["id"], message["method"]
        given = message.get("params", {})
        if type(number) not in (str, int):
            return _error(None, -32600, "Invalid request")
        if type(given) is not dict:
            return _error(number, -32602, "Invalid request parameters")
        if method == "ping":
            return _reply(number, {})
        if method == "initialize":
            self.begun = True
            return _reply(number, self._about(given.get("protocolVersion")))
        if not self.begun:
            return _error(number, -32602, "Initialize first")
        if method == "tools/list":
            tools = [t.about for t in self.tools.values() if t.permitted()]
            return _reply(number, {"tools": tools})
        if method == "tools/call":
            arguments = given.get("arguments")
            if arguments is None:
                arguments = {}
            if type(given.get("name")) is not str or type(arguments) is not dict:
                return _error(number, -32602, "Invalid request parameters")
            tool = self.tools.get(given["name"])
            if tool is None:
                known = "Unknown tool. List tools to see the selected names."
                return _reply(number, failed(known))
            strict = self.app.strict_input_validation
            return _reply(number, tool.call(arguments, strict, self._report(given)))
        return _error(number, -32601, "Method not found")

    def _report(self, given):
        """What tells the client how far a call is, if it asked for that."""
        meta = given.get("_meta")
        token = meta.get("progressToken") if type(meta) is dict else None
        last = -1

        def report(progress):
            nonlocal last
            percent = int(progress.fraction * 100)
            if percent <= last:  # It may only grow, and a client needs no more.
                return
            last = percent
            # The words stay here, as with hug-dev. They may be private.
            about = {"progress": progress.fraction, "total": 1.0}
            self.notify(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/progress",
                    "params": {"progressToken": token} | about,
                }
            )

        return report if type(token) in (str, int) else lambda progress: None

    def _about(self, version):
        about = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[-1],
            "capabilities": {"tools": {}},
            "serverInfo": {
                "name": self.app.name,
                "version": self.app.version or hug.__version__,
            },
        }
        if self.app.instructions:
            about["instructions"] = self.app.instructions
        return about


def _reply(number, found):
    return {"jsonrpc": "2.0", "id": number, "result": found}


def _error(number, code, message):
    return {
        "jsonrpc": "2.0",
        "id": number,
        "error": {"code": code, "message": message},
    }

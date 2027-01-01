"""Call the same function through each interface and describe what happened.

Every adapter returns an Outcome in one vocabulary. Nothing here decides
whether an outcome is right. The cases and listed differences do that.
"""

import asyncio
import inspect
import io
import json
import re
import subprocess
import sys
import types
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent


class Outcome(NamedTuple):
    """kind is ok, rejected, unnamed, withheld, refused, returned_errors or failed.

    rejected means before the function ran and names the field at fault.
    unnamed means the same without saying which field.
    withheld means a broken promise about the result was caught afterwards.
    refused means the interface declined the whole function when binding it.
    """

    kind: str
    detail: object = None
    message: str = ""


def load(name, hug):
    """Execute a fresh copy of a declaration file against one implementation."""
    path = HERE / f"{name}.py"
    previous = sys.modules.get("hug")
    sys.modules["hug"] = hug
    try:
        return build(path.read_text("utf-8"), f"corpus_{name}", str(path))
    finally:
        if previous is None:
            del sys.modules["hug"]
        else:
            sys.modules["hug"] = previous


def build(source, name, path="<corpus>"):
    module = types.ModuleType(name)
    module.__file__ = path
    sys.modules[name] = module
    exec(compile(source, path, "exec"), vars(module))  # noqa: S102 - our own files
    return module


def words(function, inputs, *, operands):
    """Spell Python values as argv. operands puts required inputs first by position."""
    positional, options = [], []
    parameters = inspect.signature(function).parameters
    for key, value in inputs.items():
        param = parameters.get(key)
        flag = key.replace("_", "-")
        if type(value) is bool:
            options.append(("--" if value else "--no-") + flag)
        elif (
            operands
            and param is not None
            and param.kind is param.POSITIONAL_OR_KEYWORD
            and param.default is param.empty
        ):
            positional.append(str(value))
        else:
            items = value if isinstance(value, list) else [value]
            options.extend(f"--{flag}={item}" for item in items)
    return [*options, *(["--", *positional] if positional else [])]


def plain(value):
    """Compare public JSON values, not each interface's containers."""
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    return value


class Adapter:
    name = ""
    typed_words = False  # Accepts argv cases.
    operands = False

    def __init__(self, hug):
        self.hug = hug
        self.modules = {}
        self.bound = {}

    def function(self, module, name):
        if module not in self.modules:
            self.modules[module] = load(module, self.hug)
        return getattr(self.modules[module], name)

    def bind(self, function):
        raise NotImplementedError

    def call(self, bound, function, case):
        raise NotImplementedError

    def argv(self, function, case):
        if case.argv is not None:
            return list(case.argv)
        return words(function, case.inputs, operands=self.operands)

    def observe(self, case):
        """Return the outcome and whether the function ran."""
        self.public = ""  # Everything the caller could read.
        function = self.function(case.module, case.function)
        key = (case.module, case.function)
        if key not in self.bound:
            try:
                self.bound[key] = self.bind(function)
            except (TypeError, ValueError, OverflowError) as error:
                self.bound[key] = error
        bound = self.bound[key]
        calls = self.modules[case.module].CALLS
        calls.clear()
        if isinstance(bound, Exception):
            return Outcome("refused", message=str(bound)), False
        with redirect_stderr(io.StringIO()):
            outcome = self.call(bound, function, case)
        ran = case.function in calls
        if outcome.kind == "failed" and ran and "guarantee" in outcome.message:
            outcome = outcome._replace(kind="withheld")
        return outcome, ran

    def close(self):
        pass


class Command(Adapter):
    """The Python parser, shared by full Hug and hug-cli."""

    name = "command"
    typed_words = True

    def bind(self, function):
        return self.hug.Command(function)

    def call(self, bound, function, case):
        with redirect_stderr(io.StringIO()) as errors:
            try:
                return Outcome("ok", plain(bound.invoke(self.argv(function, case))))
            except SystemExit as exit:
                assert exit.code == 2, exit.code
        message = errors.getvalue().rsplit("error: ", 1)[-1].strip()
        found = re.match(
            r"(?:argument|the following arguments are required:) (\S+?)(?:[:,]|$)",
            message,
        )
        return Outcome("rejected", self.field(bound, found), message)

    @staticmethod
    def field(bound, found):
        if not found:
            return None
        first = found[1].split("/")[0]
        return bound.flags[first].name if first in bound.flags else first


class SmallCommand(Command):
    name = "hug-cli"


class Native(Adapter):
    """hug.CLI, planned in Python and parsed by the Rust core."""

    name = "cli"
    typed_words = True
    operands = True

    def bind(self, function):
        group = self.hug.Group()
        group.cli("corpus", output="json")(function)
        return self.hug.CliRunner(group)

    def call(self, bound, function, case):
        result = bound.invoke(["corpus", *self.argv(function, case)])
        self.public = result.stdout + result.stderr
        if result.exit_code == 0:
            return Outcome("ok", json.loads(result.stdout))
        if result.exit_code == 2:
            message = result.stderr.strip()
            found = re.match(
                r"corpus: (\w+)(?: / \w+ ·| \(\w+\):)|Invalid value for '--(\w+)'",
                message,
            )
            return Outcome("rejected", found and (found[1] or found[2]), message)
        return Outcome("failed", message=str(result.exception))


class Http(Adapter):
    name = "http"

    def bind(self, function):
        group = self.hug.Group()
        group.post("/corpus")(function)
        with redirect_stdout(io.StringIO()):
            client = self.hug.TestClient(group)
            client.__enter__()
        return client

    def call(self, bound, function, case):
        with (
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as errors,
        ):
            response = bound.post("/corpus", json=case.inputs)
        self.public = str(response.data)
        if response.status_code == 200:
            return Outcome("ok", response.data)
        if response.status_code == 400:
            error = response.data["errors"][0]
            return Outcome("rejected", error["field"], error["message"])
        assert response.status_code == 500, response.status_code
        return Outcome("failed", message=errors.getvalue())

    def close(self):
        for client in self.bound.values():
            if not isinstance(client, Exception):
                client.__exit__(None, None, None)


class Mcp(Adapter):
    name = "mcp"

    def __init__(self, hug):
        super().__init__(hug)
        self.loop = asyncio.new_event_loop()

    def bind(self, function):
        app = self.hug.MCP("corpus")
        app.tool()(function)
        self.session(app, lambda client: client.list_tools())
        return app

    def session(self, app, use):
        async def once():
            async with self.hug.MCPClient(app) as client:
                return await use(client)

        return self.loop.run_until_complete(once())

    def call(self, bound, function, case):
        app = self.hug.MCP
        with redirect_stderr(io.StringIO()) as errors:
            try:
                result = self.session(
                    bound, lambda c: c.call_tool(case.function, case.inputs)
                )
            except (app.Error, app.InvalidArguments) as error:
                message = self.public = str(error)
                if "Check the outcome" in message:
                    return Outcome("failed", message=errors.getvalue())
                if "Unexpected argument" in message:
                    return Outcome("rejected", None, message)
                found = re.match(
                    r"(?:Invalid |Input validation failed\. )(\w+)",
                    message,
                )
                if not found and isinstance(error, app.Error):
                    return Outcome("unnamed", None, message)
                return Outcome("rejected", found and found[1], message)
        value = result.structured_content
        return Outcome(
            "ok", value["result"] if value.keys() == {"result"} else plain(value)
        )

    def close(self):
        self.loop.close()


class Local(Adapter):
    """hug.local, meant to become the one path the others use."""

    name = "local"

    def bind(self, function):
        return self.hug.local()(function)

    def call(self, bound, function, case):
        try:
            value = bound(**case.python)
        except self.hug.InputError as error:
            return Outcome("rejected", error.field, error.message)
        except TypeError as error:
            return Outcome("rejected", None, str(error))
        except Exception as error:  # noqa: BLE001 - any failure is an outcome
            self.public = str(error)
            return Outcome("failed", message=str(error))
        if type(value) is dict and value.keys() == {"errors"}:
            field, message = next(iter(value["errors"].items()))
            return Outcome("returned_errors", field, str(message))
        return Outcome("ok", value)


class SmallHttp(Adapter):
    name = "hug-http"

    def bind(self, function):
        import hug_http

        return hug_http.application(function, authorize=lambda environ: True)

    @staticmethod
    def request(app, method, path, body=b""):
        status = []
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        data = b"".join(app(environ, lambda line, headers: status.append(line)))
        return int(status[0].split()[0]), json.loads(data)

    def call(self, bound, function, case):
        body = json.dumps(case.inputs).encode()
        status, data = self.request(bound, "POST", "/", body)
        if status == 200:
            return Outcome("ok", data["result"])
        assert status == 422, (status, data)
        field = data["error"].partition(":")[0] if ":" in data["error"] else None
        return Outcome("rejected", field, data["error"])


class SmallMcp(Adapter):
    """One subprocess per call, because hug-mcp owns both standard streams."""

    name = "hug-mcp"

    def bind(self, function):
        from hug_core.binding import Binding

        return Binding(function)  # The same check hug_mcp.serve makes first.

    def exchange(self, case, *requests):
        frames = [
            (
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "corpus", "version": "1"},
                },
            ),
            ("notifications/initialized", {}),
            *requests,
        ]
        text = ""
        for index, (method, params) in enumerate(frames):
            frame = {"jsonrpc": "2.0", "method": method, "params": params}
            if not method.startswith("notifications/"):
                frame["id"] = index
            text += json.dumps(frame) + "\n"
        result = subprocess.run(
            [sys.executable, "-I", __file__, case.module, case.function],
            input=text,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        # The other process reports what really ran. An error may come after.
        self.modules[case.module].CALLS.extend(json.loads(result.stderr))
        return [json.loads(line)["result"] for line in result.stdout.splitlines()][1:]

    def call(self, bound, function, case):
        request = {"name": case.function, "arguments": case.inputs}
        (result,) = self.exchange(case, ("tools/call", request))
        text = result["content"][0]["text"]
        if not result["isError"]:
            return Outcome("ok", text if bound.output is str else json.loads(text))
        field = text.partition(":")[0] if ":" in text else None
        return Outcome("rejected", field, text)


class Core(Adapter):
    """The shared core through hug.local, with Python values."""

    name = "core"

    def bind(self, function):
        return self.hug.local(function)

    def run(self, bound, case):
        return bound(**case.python)

    def call(self, bound, function, case):
        try:
            return Outcome("ok", self.run(bound, case))
        except self.hug.InputError as error:
            return Outcome("rejected", error.field or None, error.message)
        except self.hug.GuaranteeError as error:
            self.public = str(error)
            return Outcome("withheld", message=str(error))


class CoreJson(Core):
    """The same checks on decoded JSON, which HTTP and MCP will use."""

    name = "core-json"

    def bind(self, function):
        return self.hug.prepare(function)

    def run(self, bound, case):
        return bound.call(case.inputs, "json")


class CoreCommand(Command):
    """hug-cli on the shared core."""

    name = "core-cli"

    def bind(self, function):
        return self.hug.Command(function)

    def call(self, bound, function, case):
        try:
            return super().call(bound, function, case)
        except self.hug.GuaranteeError as error:
            self.public = str(error)
            return Outcome("withheld", message=str(error))

    @staticmethod
    def field(bound, found):
        if not found:
            return None
        first = found[1].split("/")[0]
        return bound.flags.get(first, first)


class SavedCommand(CoreCommand):
    """The same command from a plan that went through a saved file."""

    name = "core-saved"

    def bind(self, function):
        from _hug_cli import _launch, _save

        command = super().bind(function)
        space = {}
        text = _save.MODULE.format(source="corpus", plan=_save._literal(command.plan))
        exec(text, space)  # noqa: S102 - written by the line above
        plan = space["PLAN"]
        prepared = _launch._fitted(plan, command)
        if prepared is None:
            raise ValueError("The saved plan does not fit its own command.")
        command._built = prepared, plan
        return command


FULL = (Command, Native, Http, Mcp, Local)
SMALL = (SmallCommand, SmallHttp, SmallMcp)
CORE = (Core, CoreJson, CoreCommand, SavedCommand)
ADAPTERS = {item.name: item for item in (*FULL, *SMALL, *CORE)}
FIXED = ("hug-http", "hug-mcp")  # Closed scalar contracts, too narrow to fuzz.


def implementation(adapter):
    """Load the names an adapter needs, preferring full Hug when it is installed."""
    import importlib

    if adapter in FULL or adapter in CORE:
        return importlib.import_module("hug")
    if adapter is SmallCommand:
        small = importlib.import_module("hug_cli")
    try:
        full = importlib.import_module("hug")
    except ModuleNotFoundError as error:
        if error.name != "hug":
            raise
        # These packages have no Option of their own, so borrow inert markers.
        return small if adapter is SmallCommand else markers()
    if adapter is not SmallCommand:
        return full
    # Declare with full Hug and run with the sibling, as a mixed install does.
    mixed = types.ModuleType("hug")
    mixed.__getattr__ = lambda name: getattr(full, name)
    mixed.Command = small.Command
    return mixed


def markers():
    module = types.ModuleType("hug")
    module.Option = module.Argument = lambda *args, **settings: None
    return module


if __name__ == "__main__":
    from hug_mcp import serve

    module = load(sys.argv[1], implementation(SmallMcp))
    errors = sys.stderr
    try:
        serve(getattr(module, sys.argv[2]), authorize=lambda: True)
    finally:
        print(json.dumps(module.CALLS), file=errors)

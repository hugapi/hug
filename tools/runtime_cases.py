"""Invoked with -I inside a disposable installed environment."""

import json
import subprocess
import sys


def twice(value: int) -> int:
    if value == -2:
        return 10**5000
    if value == -3:
        raise SystemExit
    if value == 21 and sys.argv[1] == "server":
        print("saved output", file=sys.__stdout__)
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; print('noise'); assert not sys.stdin.read()",
            ],
            check=True,
        )
    if value < 0:
        raise RuntimeError("private detail")
    return value * 2


def cli():
    from typing import Annotated

    from hug_cli import Argument, Command, Group, Option

    calls = []
    group = Group()

    @group.command("copy", result="print")
    def copy(name: Annotated[str, Argument()], count: Annotated[int, Option("-n")] = 1):
        calls.append(name)
        return name * count

    assert group.complete(["co"]) == ["copy"]
    assert "-n" in group.complete(["copy", "-"])
    assert group.main(["--help"]) == 0
    assert group.main(["missing"]) == 2
    try:
        group.main(
            [
                "copy",
                "foo",
                "-n?",
            ]
        )
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError
    assert not calls
    assert group.main(["copy", "a", "-n2"]) == 0 and calls == ["a"]
    assert copy("b", 3) == "bbb"
    command = Command(copy)
    copy.__hug_protected__ = True
    try:
        command.main(["bad"])
    except TypeError:
        pass
    else:
        raise AssertionError


def http():
    from http.client import HTTPConnection
    from threading import Thread
    from wsgiref.simple_server import make_server

    from hug_http import application

    def secret(api_key: str = "private") -> str:
        return api_key

    try:
        application(secret, authorize=lambda env: True)
    except TypeError:
        pass
    else:
        raise AssertionError("Sensitive default accepted")

    calls = []

    def double(value: int) -> int:
        calls.append(value)
        return twice(value)

    app = application(
        double,
        authorize=lambda env: env.get("HTTP_X_TEST") == "yes",
        fast="fast" in sys.argv,
    )
    with make_server("127.0.0.1", 0, app) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(body, status, allowed=True):
            client = HTTPConnection(*server.server_address, timeout=5)
            client.request(
                "GET" if body is None else "POST",
                "/schema" if body is None else "/",
                body,
                {
                    "Content-Type": "application/json",
                    "X-Test": "yes" if allowed else "no",
                },
            )
            response = client.getresponse()
            data = response.read()
            client.close()
            assert response.status == status and b"private" not in data, data
            return json.loads(data)

        try:
            assert request(None, 200)["input"]["required"] == ["value"]
            request(None, 403, False)
            request('{"value":1}', 403, False)
            request('{"value":true}', 422)
            request('{"value":1,"value":2}', 400)
            request('{"value":1,"admin":true}', 422)
            assert not calls
            for n in (21, 2**90):
                assert request(json.dumps({"value": n}), 200) == {"result": 2 * n}
            request('{"value":-1}', 500)
            request('{"value":-2}', 500)
            assert calls == [21, 2**90, -1, -2]
        finally:
            server.shutdown()
            thread.join()


def mcp():
    init = {
        "protocolVersion": "2025-06-18",
        "clientInfo": {"name": "test", "version": "1"},
        "capabilities": {},
    }
    messages = [
        ("tools/list", {}),
        ("initialize", init),
        ("notifications/initialized", {}),
        ("tools/list", {}),
    ]
    messages.extend(
        ("tools/call", {"name": "twice", "arguments": {"value": n}})
        for n in (True, 21, 2**90, -1, -2, -3, 3)
    )
    data = ""
    for i, (method, params) in enumerate(messages):
        frame = {"jsonrpc": "2.0", "method": method, "params": params}
        if i != 2:
            frame["id"] = i
        data += json.dumps(frame) + "\n"
    for allowed in ("yes", "no"):
        result = subprocess.run(
            [sys.executable, "-I", __file__, "server", allowed, *sys.argv[2:]],
            input=data,
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
        )
        assert "private" not in result.stdout
        replies = {r["id"]: r for r in map(json.loads, result.stdout.splitlines())}
        assert len(replies) == 10 and "error" in replies[0]
        assert replies[1]["result"]["protocolVersion"] == init["protocolVersion"]
        tools = replies[3]["result"]["tools"]
        if allowed == "no":
            assert tools == [] and all(
                replies[i]["result"]["isError"] for i in range(4, 11)
            )
        else:
            assert tools[0]["inputSchema"]["required"] == ["value"]
            assert replies[4]["result"]["isError"] and replies[7]["result"]["isError"]
            assert replies[8]["result"]["isError"] and replies[9]["result"]["isError"]
            for i, n in [(5, 42), (6, 2**91), (10, 6)]:
                assert replies[i]["result"]["content"][0]["text"] == str(n)


def terminal():
    from hug_tui import View, run, ui

    @ui.page("/", state=list)
    def page(items):
        return ui.column(
            ui.display(str(len(items))), ui.button("Add", items.append, 1, key="add")
        )

    def tasks(state):
        return ui.checkbox(
            "Task", state.get("checked", False), state.update, key="task"
        )

    session = ui.session(tasks, state=dict)
    view = View(session)
    for mark, checked in (("[ ]", True), ("[x]", False)):
        assert any(mark in span.text for span in view.frame(40, 8))
        view.key("Enter")
        assert session.state == {"checked": checked}
    view.close()
    session = ui.session(page)
    view = View(session)
    assert view.frame(60, 20)
    view.key("Enter")
    assert session.state == [1]
    view.frame(30, 10)
    view.close()
    assert session.closed
    try:
        run(page)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Accepted redirected streams")


def mixed():
    from typing import Annotated

    import hug_cli
    import hug_http
    import hug_mcp
    import hug_tui

    import hug

    assert (
        hug_cli.InputError
        is hug_http.InputError
        is hug_mcp.InputError
        is hug_tui.InputError
    )
    for left, right in [(hug, hug_cli), (hug_cli, hug)]:

        def echo(count: Annotated[int, left.Option("-n")]):
            return count

        assert right.Command(echo).invoke(["-n5"]) == 5

        def greet(name: Annotated[str, left.Argument(help="Who")]):
            return name

        assert right.Command(greet).invoke(["Ada"]) == "Ada"

        def misuse(name: Annotated[str, left.Argument(default="private")]):
            return name

        try:
            right.Command(misuse)
        except TypeError as exc:
            assert "cannot declare a default" in str(exc)
            assert "private" not in str(exc)
        else:
            raise AssertionError("Argument default lost")
    for left, right in [(hug, hug_tui), (hug_tui, hug)]:
        from hug.tui import View

        session = left.ui.session(
            lambda items, left=left: left.ui.button("Go", items.append, 1, key="go"),
            state=list,
        )
        view = (View if right is hug else right.View)(session)
        view.frame(60, 12)
        view.key("Enter")
        view.close()
        assert session.state == [1] and session.closed

    from hug_core.binding import Binding
    from hug_core.wire import execute

    def reject(value: int) -> int:
        if value:
            raise hug.Busy()
        raise hug.InputError("value", "Check value.")

    binding = Binding(reject)
    assert execute(binding, {"value": 0}, lambda: True) == (422, "value: Check value.")
    assert execute(binding, {"value": 1}, lambda: True)[0] == 503

    @hug.post("/limited", max_body_size=4)
    def limited(value: int) -> int:
        return value

    try:
        Binding(limited)
    except TypeError:
        pass
    else:
        raise AssertionError("Full route policy lost")

    @hug.post("/twice")
    def full_double(value: int) -> int:
        return twice(value)

    for value, status in ((21, 200), (True, 400), (2**90, 400)):
        response = hug.test.post(sys.modules[__name__], "/twice", {"value": value})
        assert response.status_code == status
        if status == 200:
            assert response.data == 42

    from functools import partial
    from types import FunctionType

    def tool(path, **options):
        return hug.MCP("tools").tool(name="external", timeout=1)

    def frozen(path, **options):
        return lambda function: hug.MCP("frozen").tool(partial(function), name="fixed")

    def resource(path, **options):
        return hug.MCP("resources").resource("data://items/{value}")

    def prompt(path, **options):
        return hug.MCP("prompts").prompt(name="external")

    def direct(path, **options):
        return hug.mcp("external")

    for register in (
        hug.post,
        hug.Group().post,
        tool,
        frozen,
        resource,
        prompt,
        direct,
    ):
        external = FunctionType(twice.__code__, {"__name__": "other_application"})
        external.__annotations__ = {"value": int, "return": int}
        prior = Binding(external)
        register("/external", max_body_size=4)(external)
        for check in (
            lambda external=external: Binding(external),
            lambda prior=prior: prior.call({"value": 21}),
        ):
            try:
                check()
            except TypeError:
                pass
            else:
                raise AssertionError("Cross-module policy lost")

    def deploy():
        raise AssertionError

    command = hug_cli.Command(deploy)
    hug.cli(result="silent")(deploy)
    try:
        command.main([])
    except TypeError:
        pass
    else:
        raise AssertionError


if __name__ == "__main__":
    case = sys.argv[1]
    if case == "server":
        from hug_mcp import serve

        serve(twice, authorize=lambda: sys.argv[2] == "yes", fast="fast" in sys.argv)
    elif case == "mixed":
        if "reverse" in sys.argv:
            __import__("hug_cli")
            __import__("hug_tui")
        else:
            __import__("hug")
        mixed()
    else:
        {"cli": cli, "http": http, "mcp": mcp, "tui": terminal}[case]()
        assert "hug" not in sys.modules
        if "fast" in sys.argv:
            from hug_core.wire import encoder

            assert encoder(True).__name__ == "accelerated"

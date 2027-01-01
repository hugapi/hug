"""What a call does, and who agreed to it. One promise for every interface."""

import asyncio
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path

import hug

ALONE = hug._dev is None
TEXT = "Delete this order for good."
MCP = find_spec("_hug_mcp") if ALONE else find_spec("mcp")
HTTP = find_spec("_hug_http") or not ALONE
CLI = find_spec("_hug_cli")


class Declaration(unittest.TestCase):
    def test_record_defaults_must_match_their_type(self):
        from dataclasses import dataclass
        from typing import Annotated

        @dataclass
        class Item:
            amount: Annotated[int, hug.Range(ge=1)] = False

        def use(item: Item) -> int:
            return item.amount

        with self.assertRaisesRegex(ValueError, "Invalid default"):
            hug.prepare(use)

    def test_a_description_says_only_what_was_stated(self):
        def plain() -> None: ...

        @hug.action("read")
        def read() -> None: ...

        @hug.action("delete", confirm=TEXT)
        def delete() -> None: ...

        self.assertNotIn("action", hug.describe(plain))
        self.assertEqual(hug.describe(read)["action"], {"kind": "read"})
        found = hug.describe(delete)["action"]
        self.assertEqual(found, {"kind": "delete", "confirm": TEXT})

    def test_mistakes(self):
        for use in (
            lambda: hug.action("write"),
            lambda: hug.action("read", confirm=TEXT),
            lambda: hug.action("delete", confirm=" "),
            lambda: hug.action("delete", confirm="a\nb"),
            lambda: hug.action("read")(hug.action("read")(lambda: 1)),
        ):
            self.assertRaises(ValueError, use)
        self.assertRaises(TypeError, hug.action("read"), print)

    def test_no_interface_can_forget_to_ask(self):
        calls = []

        @hug.action("delete", confirm=TEXT)
        def delete(number: int) -> int:
            calls.append(number)
            return number

        prepared = hug.prepare(delete)
        for call in (
            lambda: prepared.call({"number": 1}),
            lambda: prepared.run({"number": 1}),
            lambda: prepared.call({"number": 1}, confirmed="yes"),
        ):
            with self.assertRaises(hug.NotConfirmed) as caught:
                call()
            self.assertEqual(str(caught.exception), TEXT)
        self.assertIsInstance(caught.exception, PermissionError)
        self.assertEqual(calls, [])
        self.assertEqual(prepared.call({"number": 1}, confirmed=True), 1)
        # A program that calls in Python acts on its own account.
        self.assertEqual((delete(2), hug.local(delete)(3)), (2, 3))


COMMAND = f"""
import hug

@hug.action("delete", confirm={TEXT!r})
def delete(number: int) -> str:
    return f"deleted {{number}}"

if "START" == "group":
    group = hug.Group()
    group.cli(SETTINGS)(delete)
else:
    command = hug.Command(delete, result="print")
if __name__ == "__main__":
    raise SystemExit(START.main())
"""


@unittest.skipUnless(CLI, "needs hug-cli")
class Commands(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def starts(self):
        """A command, a group and, with hug-dev, a group that only it can run."""
        yield "command", "", []
        yield "group", "", ["delete"]
        if not ALONE:
            yield "group", "panel='Orders'", ["delete"]

    def script(self, start, settings):
        path = self.folder / "orders.py"
        text = COMMAND.replace("START", start).replace("(SETTINGS)", f"({settings})")
        path.write_text(text, "utf-8")
        return path

    def test_confirmation_is_a_whole_word(self):
        from typing import Annotated

        calls = []

        @hug.action("delete", confirm=TEXT)
        def delete(verbose: Annotated[bool, hug.Option("-v")] = False) -> None:
            calls.append(verbose)

        for shortened in (False, True):
            command = hug.Command(delete, abbreviate=shortened)
            for words in (["-v-yes"], ["-vv-yes"], ["--y"], ["--ye"]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    command.main(words)
            self.assertEqual(calls, [])
        self.assertEqual(command.main(["-v", "--yes"]), 0)
        self.assertEqual(calls, [True])

    def test_without_a_person(self):
        """A script or a pipe has to say --yes. Mistakes come first."""
        for start, settings, words in self.starts():
            path = self.script(start, settings)

            def run(*more, given="y\n", path=path, words=words):
                return subprocess.run(
                    [sys.executable, "-I", path, *words, *more],
                    input=given,
                    capture_output=True,
                    text=True,
                    check=False,
                )

            with self.subTest(start=start, settings=settings):
                refused = run("7")
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))
                self.assertIn(TEXT, refused.stderr)
                self.assertIn("--yes", refused.stderr)
                done = run("7", "--yes")
                self.assertEqual((done.returncode, done.stdout), (0, "deleted 7\n"))
                self.assertEqual(run("--yes", "x").returncode, 2)
                self.assertIn("--yes", run("--help").stdout)
                # After -- it is a value like any other.
                self.assertEqual(run("--", "--yes").returncode, 2)

    def test_a_forgotten_value(self):
        """--yes in the place of a value neither agrees nor lets a later word in."""
        for start, settings, words in self.starts():
            path = self.script(start, settings)
            text = path.read_text("utf-8")
            text = text.replace("number: int", "*, number: int = 7, note: str = ''")
            path.write_text(text, "utf-8")
            for more, code in (
                (["--note", "--yes", "x"], 2),
                (["--note", "--yes"], 2),
                (["--note=--yes"], 2),
                (["--note", "x", "--yes"], 0),
                (["--yes", "--note", "x"], 0),
            ):
                with self.subTest(start=start, settings=settings, more=more):
                    done = subprocess.run(
                        [sys.executable, "-I", path, *words, *more],
                        input="",
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(done.returncode, code, done.stderr)
                    self.assertEqual(done.stdout, "" if code else "deleted 7\n")

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a terminal")
    def test_a_person(self):
        import pty

        for start, settings, words in self.starts():
            path = self.script(start, settings)
            for answer, code, shown in (
                ("y\n", 0, "deleted 7"),
                ("n\n", 1, ""),
                ("\n", 1, ""),
            ):
                parent, child = pty.openpty()
                with (
                    self.subTest(start=start, settings=settings, answer=answer),
                    subprocess.Popen(
                        [sys.executable, "-I", path, *words, "7"],
                        stdin=child,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    ) as process,
                ):
                    os.write(parent, answer.encode())
                    out, err = process.communicate(timeout=20)
                    self.assertEqual((process.returncode, out.strip()), (code, shown))
                    self.assertIn(TEXT, err)
                os.close(parent)
                os.close(child)

    def test_a_saved_command_follows_the_function(self):
        path = self.script("command", "")
        path.write_text(path.read_text("utf-8").replace(f", confirm={TEXT!r}", ""))

        def run(*words):
            return subprocess.run(
                [sys.executable, *words],
                cwd=self.folder,
                input="",
                capture_output=True,
                text=True,
                check=False,
            )

        saved = run("-m", "hug", "save", "orders:command", "go.py")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(run("go.py", "7").stdout, "deleted 7\n")
        self.script("command", "")
        later = run("go.py", "7")
        self.assertEqual((later.returncode, later.stdout), (2, ""), later.stderr)
        # It learns the new option when it is saved again, as for any other.
        saved = run("-m", "hug", "save", "orders:command", "go.py")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(run("go.py", "7", "--yes").stdout, "deleted 7\n")

    def test_the_name_is_taken(self):
        @hug.action("delete", confirm=TEXT)
        def delete(*, yes: bool = False) -> None: ...

        with self.assertRaises((TypeError, ValueError)):
            hug.Command(delete).parse_args([])


@unittest.skipUnless(HTTP, "needs hug-http")
class Http(unittest.TestCase):
    def client(self, group):
        with redirect_stdout(io.StringIO()):
            return hug.TestClient(group).__enter__()

    def test_iterator_permission_is_retained(self):
        calls = []

        def deny():
            calls.append("checked")
            return False

        app = hug.Group(requires=iter([deny]))

        @app.get("/restricted")
        def restricted() -> str:
            calls.append("ran")
            return "private"

        with hug.TestClient(app) as client:
            for _ in range(2):
                self.assertEqual(client.get("/restricted").status_code, 403)
        self.assertEqual(calls, ["checked", "checked"])

    @unittest.skipUnless(ALONE, "standalone decorators accept iterators")
    def test_reused_decorator_keeps_permission(self):
        app, calls = hug.Group(), []
        restricted = app.get(requires=iter([lambda: False]))

        @restricted
        def first() -> str:
            calls.append(1)
            return "one"

        @restricted
        def second() -> str:
            calls.append(2)
            return "two"

        with hug.TestClient(app) as client:
            for route in ("/first", "/second"):
                self.assertEqual(client.get(route).status_code, 403)
        self.assertEqual(calls, [])

    def test_changed_action_invalidates_the_route(self):
        app, calls = hug.Group(), []

        @app.get("/read")
        def read() -> str:
            calls.append("ran")
            return "done"

        with hug.TestClient(app) as client, redirect_stderr(io.StringIO()):
            hug.action("delete", confirm=TEXT)(read)
            self.assertEqual(client.get("/read").status_code, 500)
        self.assertEqual(calls, [])

    def test_confirmation(self):
        calls = []

        @hug.action("delete", confirm=TEXT)
        def delete(number: int) -> int:
            calls.append(number)
            return number

        group = hug.Group()
        group.delete("/orders/{number}")(delete)
        group.delete("/closed/{number}", requires=lambda: False)(delete)
        client = self.client(group)
        for given in ({}, {"Hug-Confirm": "no"}, {"Hug-Confirm": ""}):
            got = client.delete("/orders/7", headers=given)
            self.assertEqual(got.status_code, 428)
            self.assertEqual(
                got.json()["errors"],
                [
                    {
                        "source": "header",
                        "field": "Hug-Confirm",
                        "code": "confirmation_required",
                        "message": TEXT,
                    }
                ],
            )
        self.assertEqual(calls, [])
        yes = {"Hug-Confirm": "yes"}
        self.assertEqual(client.delete("/closed/7", headers=yes).status_code, 403)
        self.assertEqual(client.delete("/closed/7").status_code, 403)
        self.assertEqual(client.delete("/orders/x", headers=yes).status_code, 400)
        self.assertEqual(client.delete("/orders/7", headers=yes).data, 7)
        self.assertEqual(calls, [7])
        described = group.openapi()["paths"]["/orders/{number}"]["delete"]
        self.assertEqual(described["x-hug-action"], "delete")
        self.assertIn("428", described["responses"])
        (header,) = [p for p in described["parameters"] if p["in"] == "header"]
        self.assertEqual((header["name"], header["required"]), ("Hug-Confirm", True))

    def test_a_get_cannot_change_anything(self):
        """A browser may send it ahead, and a proxy may send it twice."""
        for kind, method, fine in (
            ("read", "get", True),
            ("read", "post", True),
            ("change", "post", True),
            ("change", "get", False),
            ("delete", "get", False),
            ("change", "head", False),
        ):

            @hug.action(kind)
            def act() -> int:
                return 1

            group = hug.Group()
            with self.subTest(kind=kind, method=method):
                if fine:
                    getattr(group, method)("/x")(act)
                    self.assertEqual(getattr(self.client(group), method)("/x").data, 1)
                else:
                    with self.assertRaisesRegex(ValueError, "Use POST"):
                        getattr(group, method)("/x")(act)
                        self.client(group)


@unittest.skipUnless(MCP, "needs MCP")
class Tools(unittest.TestCase):
    def talk(self, app, use):
        async def main():
            async with hug.MCPClient(app) as client:
                return await use(client)

        with redirect_stderr(io.StringIO()):
            return asyncio.run(main())

    def test_hints_and_confirmation(self):
        app, calls = hug.MCP("orders"), []

        @app.tool()
        @hug.action("read")
        def find() -> int:
            return 1

        @app.tool()
        @hug.action("change")
        def change() -> int:
            return 2

        @app.tool()
        @hug.action("delete", confirm=TEXT)
        def delete(number: int) -> int:
            calls.append(number)
            return number

        @app.tool()
        def unstated() -> int:
            return 3

        tools = {t.name: t for t in self.talk(app, lambda c: c.list_tools())}

        def hint(name, key):
            notes = tools[name].annotations
            return notes.get(key) if isinstance(notes, dict) else getattr(notes, key)

        self.assertIs(hint("find", "readOnlyHint"), True)
        self.assertIs(hint("change", "readOnlyHint"), False)
        self.assertIs(hint("change", "destructiveHint"), False)
        self.assertIs(hint("delete", "destructiveHint"), True)
        self.assertIsNone(tools["unstated"].annotations)
        schema = tools["delete"].inputSchema
        self.assertEqual(schema["required"], ["number", "confirm"])
        self.assertIn(TEXT, schema["properties"]["confirm"]["description"])
        for given in (
            {"number": 7},
            {"number": 7, "confirm": False},
            {"number": 7, "confirm": "true"},
        ):
            with self.assertRaises(hug.MCP.InvalidArguments) as caught:
                self.talk(app, lambda c, g=given: c.call_tool("delete", g))
            self.assertIn(TEXT, str(caught.exception))
        self.assertEqual(calls, [])
        given = {"number": 7, "confirm": True}
        done = self.talk(app, lambda c: c.call_tool("delete", given))
        self.assertEqual((done.data, calls), (7, [7]))

    def test_mistakes(self):
        @hug.action("delete", confirm=TEXT)
        def taken(confirm: str) -> None: ...

        @hug.action("read")
        def wrong() -> None: ...

        for function, settings in (
            (taken, {}),
            (wrong, {"annotations": {"readOnlyHint": False}}),
        ):
            app = hug.MCP("mistakes")
            app.tool(**settings)(function)
            with self.assertRaises(ValueError):
                self.talk(app, lambda c: c.list_tools())

    def test_permission(self):
        """It works as for hug.Group, and a refused tool is not even listed."""
        calls, allowed = [], {"app": True, "tool": True}
        app = hug.MCP("shop", requires=iter([lambda: allowed["app"]]))

        @app.tool(requires=iter([lambda: allowed["tool"]]))
        def guarded(a: int) -> int:
            calls.append("guarded")
            return a

        @app.tool()
        def other() -> int:
            calls.append("other")
            return 1

        def look():
            tools = self.talk(app, lambda c: c.list_tools())
            found = [tool.name for tool in tools]
            for name, given in (("guarded", {"a": "x"}), ("other", {})):
                got = self.talk(
                    app,
                    lambda c, n=name, g=given: c.call_tool(n, g, raise_on_error=False),
                )
                found.append("denied" in got.content[0].text)
            return found

        self.assertEqual(look(), ["guarded", "other", False, False])
        allowed["tool"] = False
        self.assertEqual(look(), ["other", True, False])
        calls.clear()
        for answer in (False, None, 1, "yes"):
            allowed["app"] = answer
            self.assertEqual(look(), [True, True])
        self.assertEqual(calls, [])
        for wrong in ("x", 5, [5]):
            self.assertRaises(TypeError, lambda w=wrong: hug.MCP("x", requires=w))

    @unittest.skipIf(ALONE, "hug-dev has these")
    def test_permission_covers_everything_that_is_published(self):
        allowed = False
        app = hug.MCP("all", requires=lambda: allowed)
        app.resource("note://one")(lambda: "LEAK")
        app.prompt("ask")(lambda: "LEAK")
        app.as_tools("resources", "prompts")
        child = hug.MCP("child", requires=lambda: allowed)
        child.tool(name="inner")(lambda: "LEAK")
        host = hug.MCP("host")
        host.mount(child, "sub")

        async def everything(client):
            shown = [
                *await client.list_tools(),
                *await client.list_resources(),
                *await client.list_prompts(),
            ]
            for use in (
                lambda: client.read_resource("note://one"),
                lambda: client.get_prompt("ask"),
                lambda: client.call_tool("read_resource", {"uri": "note://one"}),
                lambda: client.call_tool("sub_inner", {}),
            ):
                try:
                    shown.append(await use())
                except Exception as error:  # noqa: BLE001 - any refusal will do
                    self.assertNotIn("LEAK", str(error))
            return shown

        for server in (app, host):
            self.assertEqual(self.talk(server, everything), [])
        allowed = True
        self.assertEqual(len(self.talk(app, everything)), 9)
        self.assertEqual(len(self.talk(host, everything)), 2)

    def test_a_check_that_fails_refuses(self):
        def broken():
            raise RuntimeError("private")

        app = hug.MCP("broken", requires=broken)
        app.tool(name="one")(lambda: 1)
        self.assertEqual(self.talk(app, lambda c: c.list_tools()), [])
        with self.assertRaises(hug.MCP.Error) as caught:
            self.talk(app, lambda c: c.call_tool("one", {}))
        self.assertNotIn("private", str(caught.exception))


@unittest.skipUnless(find_spec("_hug_tui") and find_spec("curses"), "needs hug-tui")
class Form(unittest.TestCase):
    def test_refused_input_cannot_turn_into_agreement(self):
        from hug._tui_form import Form

        answers, calls = iter([False, True]), []

        @hug.action("delete", confirm=TEXT)
        @hug.require(lambda n: next(answers), field="n", message="Refused.")
        def delete(n: int) -> None:
            calls.append(n)

        class Screen:
            def confirm(self, text):
                calls.append(text)
                return False

        form, screen = Form(delete), Screen()
        form.draft["n"] = "7"
        form.submit(screen)
        self.assertEqual((screen.message, calls), ("n: Refused.", []))
        form.submit(screen)
        self.assertEqual(calls, [TEXT])

    def test_it_asks_about_a_call_that_can_work(self):
        from hug._tui_form import Form

        calls, asked = [], []

        @hug.action("delete", confirm=TEXT)
        def delete(number: int) -> str:
            calls.append(number)
            return "gone"

        class Screen:
            message, answer = "", False

            def confirm(self, text):
                asked.append(text)
                return self.answer

        form, screen = Form(delete), Screen()
        form.submit(screen)
        self.assertEqual((screen.message, asked), ("number: Required.", []))
        form.draft["number"] = "7"
        form.submit(screen)
        self.assertEqual(
            (screen.message, asked), ("Stopped. Nothing was done.", [TEXT])
        )
        self.assertEqual(calls, [])
        screen.answer = True
        form.submit(screen)
        self.assertEqual((screen.message, calls), ("gone", [7]))


if __name__ == "__main__":
    unittest.main()

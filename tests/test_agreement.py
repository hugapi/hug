"""Nobody agrees to more than one call of hug.action(confirm=) in hug-dev."""

import asyncio
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType

import hug
from hug import _native, _worker
from hug._async import AsyncBridge
from hug._signatures import signature


class Agreement(unittest.TestCase):
    def setUp(self):
        self.ran = []

        @hug.action("delete", confirm="Delete everything.")
        def delete(number: int) -> str:
            self.ran.append(number)
            return "deleted"

        def nested():
            """Another interface, used from inside a call."""
            with AsyncBridge() as bridge:
                with _worker.planning():
                    plan = _worker._handler(
                        delete, signature(delete), "form", None, bridge
                    )
                form = _native.desktop_form(plan)
                return str(_native.desktop_submit(form, {"number": "7"}))

        self.nested = nested

    def test_a_command_agrees_for_itself(self):
        group = hug.Group()

        @group.cli(panel="Notes")
        @hug.action("change", confirm="Edit a note.")
        def edit() -> str:
            self.ran.append("edit")
            return self.nested()

        @group.cli(panel="Notes")
        def plain() -> str:
            return self.nested()

        for words in (["edit", "--yes"], ["plain"]):
            with self.subTest(words=words), redirect_stderr(io.StringIO()):
                hug.CliRunner(group).invoke(words)
        self.assertEqual(self.ran, ["edit"])

    def test_a_tool_agrees_for_itself(self):
        app, ran = hug.MCP("notes", website_url="https://example.com"), self.ran

        @app.resource("db://delete")
        @hug.action("delete", confirm="Delete everything.")
        def resource() -> str:
            ran.append("resource")
            return "deleted"

        @app.tool()
        @hug.action("change", confirm="Edit a note.")
        async def edit() -> str:
            ran.append("edit")
            return str(await app.read_resource("db://delete"))

        @app.tool()
        @hug.action("change", confirm="Edit a note.")
        def form() -> str:
            ran.append("form")
            return self.nested()

        async def main():
            async with hug.MCPClient(app) as client:
                for name in ("edit", "form"):
                    await client.call_tool(
                        name, {"confirm": True}, raise_on_error=False
                    )

        with redirect_stderr(io.StringIO()):
            asyncio.run(main())
        self.assertEqual(ran, ["edit", "form"])

    def test_a_form_cannot_ask(self):
        """With or without a provider for the identity."""

        source = """
import hug
def actor(request):
    return "ada"
@hug.ui("/delete"SETTINGS)
@hug.action("delete"CONFIRM)
def delete(numberACTOR) -> str:
    return "deleted"
"""
        provided = ", provide={'_actor': actor}", ": int, _actor: str"
        confirm = ", confirm='Delete everything.'"
        for settings, inputs in (("", ": int"), provided):
            for asks in (confirm, ""):
                code = source.replace("SETTINGS", settings).replace("ACTOR", inputs)
                module = ModuleType("forms")
                module.__file__ = "forms.py"
                sys.modules["forms"] = module
                self.addCleanup(sys.modules.pop, "forms", None)
                exec(code.replace("CONFIRM", asks), module.__dict__)  # noqa: S102
                refused = self.assertRaisesRegex(Exception, "cannot ask hug.action")
                with (
                    self.subTest(settings=settings, asks=asks),
                    redirect_stdout(io.StringIO()),
                    refused if asks else nullcontext(),
                    hug.TestClient(module),
                ):
                    pass

    def test_words_for_another_program(self):
        """Only --yes before them agrees. The rest is for that program."""
        source = """
from typing import Annotated
import hug
group = hug.Group()
@group.cli()
@hug.action("change", confirm="Run it.")
def run(words: Annotated[list[str], hug.Argument(passthrough=True)]) -> str:
    return " ".join(words)
if __name__ == "__main__":
    raise SystemExit(group.main())
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "runs.py"
            path.write_text(source, "utf-8")
            for words, code, out in (
                (["--yes", "apt", "install"], 0, "apt install\n"),
                (["--yes", "apt", "--yes"], 0, "apt --yes\n"),
                (["apt", "--yes"], 2, ""),
                (["--", "--yes"], 2, ""),
            ):
                with self.subTest(words=words):
                    done = subprocess.run(
                        [sys.executable, "-I", path, "run", *words],
                        input="",
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        (done.returncode, done.stdout), (code, out), done.stderr
                    )


if __name__ == "__main__":
    unittest.main()

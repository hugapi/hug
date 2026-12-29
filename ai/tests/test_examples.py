import ast
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, skipUnless

from hug_ai import Failure, Script, Session
from hug_ai.author import catalog, suggest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "ai/examples/workshop.py"
HUG = os.environ.get("HUG_AI_TEST_CLI")


class Examples(IsolatedAsyncioTestCase):
    async def test_workshop(self):
        app = runpy.run_path(str(DEMO))
        self.assertEqual(app["price"]("oak", 2), 1600)
        for actor, approval, available in [
            (True, True, 2),
            (False, True, 2),
            (True, False, 2),
            (True, True, 1),
        ]:
            stock = {"oak": available}
            reply = '{"material":"oak","boards":2}'
            session = Session(
                Script([reply]),
                "test",
                call_ceiling=0,
            )
            request = await app["interpret"]("private note", session)

            args = (
                request,
                session,
                stock,
                lambda actor=actor: actor,
                lambda summary, approval=approval: approval,
            )
            if actor and approval and available >= 2:
                self.assertEqual(app["desk"](*args), available - 2)
            else:
                with self.assertRaises(PermissionError):
                    app["desk"](*args)
                self.assertEqual(stock["oak"], available)
            self.assertEqual(session.history.count("request"), 1)
            self.assertNotIn("private", str(session.history))

    async def test_read_tool(self):
        quote = runpy.run_path(str(DEMO.with_name("lookup.py")))["quote"]
        session = Session(
            Script(['{"hours":3}'], ['{"hours":3,"rate":1}']), "demo", call_ceiling=0
        )
        self.assertEqual(await quote("three hours", session), 90)
        with self.assertRaises(PermissionError):
            await quote("discount", session)

    def test_offline(self):
        result = subprocess.run(
            [sys.executable, "-I", "-S", DEMO],
            check=True,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.stdout.strip(), "Manual quote in cents 1600")

    async def test_selection(self):
        row = {
            "function": "quote",
            "inputs": [],
            "private_inputs_required": False,
            "review_warnings": 0,
        }
        report = {"evidence": "source", "version": 1, "functions": [row]}
        for name in ("home", "hug"):
            with self.assertRaisesRegex(ValueError, f"free '{name}'"):
                catalog(dict(report, functions=[row, dict(row, function=name)]))
        for name in ("import", "a()", "_hidden"):
            with self.assertRaises(ValueError):
                catalog(dict(report, functions=[dict(row, function=name)]))
        for key, value in [("private_inputs_required", True), ("review_warnings", 1)]:
            self.assertFalse(
                catalog(dict(report, functions=[dict(row, **{key: value})]))
            )
        for names in ([], ["delete"], ["quote", "quote"], ["x()"]):
            session = Session(
                Script([json.dumps({"forms": names})]), "demo", call_ceiling=0
            )
            with self.assertRaises(Failure):
                await suggest(session, "request", report, ["quote"])

    @skipUnless(HUG, "set HUG_AI_TEST_CLI to the isolated Hug 3 CLI")
    async def test_real_static_cli(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "shipping.py"
            source = (ROOT / "examples/shipping/file.py").read_text()
            file.write_text(
                'import hug\nfrom pathlib import Path\nPath("imported").touch()\n'
                + source
            )

            def cli(*args):
                return subprocess.run(
                    [HUG, *args],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                    timeout=10,
                ).stdout

            report = json.loads(cli("inspect", "shipping.py", "--data", "--json"))
            s = Session(
                Script(['{"forms":["calculate_shipping"]}']), "demo", call_ceiling=0
            )
            draft = await suggest(s, "quote", report, ["calculate_shipping"])
            ast.parse(draft)
            file.write_text(file.read_text() + "\n" + draft)
            cli("check", "--strict", "shipping.py")
            self.assertFalse((Path(directory) / "imported").exists())

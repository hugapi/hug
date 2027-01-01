"""Check the file saved from a completed async call and a dependent method."""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

from hug._workspace import Workspace

from test_fixture_sessions import ALL, SEVEN
from test_runtime import HUG


class SavedAsyncWorkflow(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        )
        workspace = Workspace()
        self.addCleanup(workspace.close)

        def request(op, **fields):
            response = workspace.request(dict(op=op, **fields))
            self.assertTrue(response["ok"], response)
            return response

        drink = request(
            "call",
            module="asyncio",
            name="sleep",
            args=[0],
            kwargs={"result": "café"},
            approval="once",
            label="drink",
        )["result"]
        sign = request(
            "invoke", token=drink["token"], name="upper", approval="once", label="sign"
        )["result"]
        self.assertEqual(sign["preview"]["text"], "CAFÉ")
        options = request("function_options")["options"]
        draft = {
            "name": "menu",
            "parameters": {"2": "word"},
            "result": "sign",
            "projection": "raw",
            "revision": options["revision"],
            "expected_json": '"CAFÉ"',
        }
        preview = request("function_preview", **draft)
        request(
            "save_function", filename="drinks.py", digest=preview["digest"], **draft
        )
        workspace.close()

    def test_fresh_python_reuses_the_edited_value(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """import runpy
menu = runpy.run_path("drinks.py")["menu"]
assert menu() == "CAFÉ"
assert menu(word="tea") == "TEA"
""",
            ],
            check=True,
            timeout=15,
        )

    def test_running_loop_refused_before_creating_a_coroutine(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """import asyncio, runpy
from unittest.mock import patch
menu = runpy.run_path("drinks.py")["menu"]

async def check():
    with patch("asyncio.sleep") as sleep:
        try:
            menu()
        except RuntimeError as exc:
            assert "asyncio.to_thread" in str(exc)
        else:
            raise AssertionError("expected loop guidance")
        sleep.assert_not_called()
    assert await asyncio.to_thread(menu, word="tea") == "TEA"

asyncio.run(check())
""",
            ],
            check=True,
            timeout=15,
        )

    @unittest.skipUnless(ALL, "requires Flutter, terminal and MCP adapters")
    def test_saved_example_across_adapters(self):
        report = subprocess.run(
            [
                HUG,
                "test",
                "drinks.py:menu",
                "--interfaces",
                "--examples",
                "all",
                "--json",
            ],
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(report.returncode, 0, report)
        data = json.loads(report.stdout)
        self.assertEqual(data["counts"], {"passed": 7})
        self.assertCountEqual([row["adapter"] for row in data["checks"]], SEVEN)

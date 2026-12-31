"""Run the installed public API with the actual example source."""

import json
import runpy
import sys
import unittest
from pathlib import Path

from hug import ui

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(folder):
    directory = EXAMPLES / folder
    sys.path.insert(0, str(directory))
    try:
        return runpy.run_path(str(directory / "app.py"))
    finally:
        sys.path.pop(0)


def send(session, key):
    reply = session.respond(
        {
            "action": "change",
            "session": session.token,
            "revision": session.revision,
            "id": key,
            "payload": {},
        }
    )
    return reply["root"]["tree"]


class LiveExamples(unittest.TestCase):
    def test_calculator(self):
        app = load("composed_calculator")
        one, two = [ui.session(app[name]) for name in ("classic", "modern")]
        for sequence, result in [
            ("0.1+0.2=", "0.3"),
            ("C200+10%=", "220"),
            ("C3×5±=", "-15"),
            ("C8÷0=", "Error"),
            ("4+2=", "6"),
            ("C1..5×2=", "3"),
            ("C10+−3=", "7"),
            (("C", "9", "+", "5", "CE", "4", "="), "13"),
            (("C", "2", "3", "Back"), "2"),
            ("C" + "1" * 80, "1" * 16),
        ]:
            for key in sequence:
                tree = send(one, key)
            self.assertEqual(tree["children"][1]["label"].strip(), result)
        self.assertEqual(two.state.entry, "0")
        self.assertEqual(two.revision, 0)
        self.assertNotIn("Calculator.press", json.dumps(one.root))

    def test_timer(self):
        session = ui.session(load("household_dial")["home"])
        for name in ("Read", "Stretch", "Water plants", "Tidy up"):
            tree = send(session, name)
            self.assertEqual(tree["children"][2]["children"][1]["kind"], "clock")
            self.assertEqual(session.state.name, name)
        send(session, "end")
        self.assertEqual(session.state.name, "")

    def test_exact_arithmetic_in_both_adapters(self):
        import os
        import subprocess

        from test_runtime import HUG, request, server

        folder = EXAMPLES / "composed_calculator"
        with server(
            folder, "arithmetic.py", api=True, api_options=("--explicit",)
        ) as host:
            for name, want in [
                ("add", "1.5"),
                ("subtract", "0.9"),
                ("multiply", "0.36"),
                ("divide", "4"),
            ]:
                command = subprocess.run(
                    [HUG, "run", "arithmetic.py", name, "1.2", "0.3"],
                    cwd=folder,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    check=True,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(command.stdout.strip(), want)
                status, _, body = request(host, path=f"/{name}?a=1.2&b=0.3")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), want)
            status, _, body = request(host, path="/divide?a=1&b=0")
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(body)["errors"][0]["field"], "b")

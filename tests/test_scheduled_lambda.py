"""Run the ordinary scheduled function from a freshly built ZIP, without AWS."""

import json
import runpy
import sys
import unittest
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/execution/scheduled"


class ScheduledLambda(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "managed Linux extension")
    def test_fixed_input_repeat_and_stale_version(self):
        rehearse = runpy.run_path(str(EXAMPLE / "rehearse.py"))["rehearse"]
        try:
            report = rehearse()
        except ValueError as error:
            if any(
                marker in str(error)
                for marker in ("newer glibc", "x86-64 Linux", "Hug Linux x86_64")
            ):
                self.skipTest(str(error))
            raise
        self.assertTrue(report["offline"])
        target = report["target_fragment"]
        self.assertTrue(target["Arn"].endswith(":function:hug-checklist:7"))
        event = json.loads(target["Input"])
        self.assertRegex(event.pop("id"), "^[a-f0-9]{64}$")
        self.assertEqual(
            event,
            {"action": "invoke", "name": "checklist", "values": {"station": "Saw"}},
        )
        self.assertEqual(
            report["first"],
            [
                {"status": "ok", "value": None},
                "Check the tool count at the Saw station.\n",
            ],
        )
        self.assertEqual(report["duplicate"], report["first"])
        failure, output = report["bad_choice"]
        self.assertEqual(output, "")
        self.assertEqual(failure["status"], "invalid")
        self.assertEqual(failure["errors"][0]["field"], "station")
        self.assertEqual(
            report["stale_input_on_version_8"], [{"status": "refused"}, ""]
        )

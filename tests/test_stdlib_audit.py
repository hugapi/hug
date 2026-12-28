"""Exercise a small, explicit inventory without running application targets."""

import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _explorer, _stdlib

audit = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "benchmarks" / "stdlib.py")
)["audit"]


class AuditTests(unittest.TestCase):
    def test_discovery_does_not_count_as_execution(self):
        rows = [
            r for r in _stdlib.inventory() if r["name"] in {"math", "os", "calendar"}
        ]
        with (
            patch.object(_stdlib, "inventory", return_value=rows),
            patch(
                "hug._explorer._run", side_effect=AssertionError("unexpected execution")
            ),
        ):
            report = audit(_explorer.Explorer())
        self.assertFalse(report["errors"])
        self.assertEqual(report["inventory"]["available_listed"], 3)
        self.assertFalse(report["inventory"]["missing_from_explorer"])
        counts = report["totals"]["with_stubs"]
        baseline = report["totals"]["source_only"]
        self.assertGreater(baseline["forms"], 0)
        self.assertGreater(counts["enabled_forms"], baseline["enabled_forms"])
        self.assertGreater(counts["stub_typed"], 0)
        self.assertGreater(counts["forms"], counts["enabled_forms"])
        self.assertGreater(counts["enabled_forms"], 0)
        self.assertEqual(
            counts["callables"], counts["unresolved"] + counts["signatures"]
        )
        self.assertEqual(counts["typed"] + counts["untyped"], counts["signatures"])
        self.assertEqual(
            counts["candidates"], report["totals"]["source_only"]["candidates"]
        )
        json.dumps(report)

    def test_failed_description_remains_visible(self):
        rows = [r for r in _stdlib.inventory() if r["name"] == "calendar"]
        with (
            patch.object(_stdlib, "inventory", return_value=rows),
            patch.object(_stdlib, "describe", side_effect=ValueError("broken")),
        ):
            report = audit(None)
        self.assertEqual(report["modules"][0]["name"], "calendar")
        self.assertEqual(
            report["errors"], [{"name": "calendar", "error": "ValueError: broken"}]
        )

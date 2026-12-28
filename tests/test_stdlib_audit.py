"""Exercise a small, explicit inventory without running application targets."""

import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _explorer, _stdlib

benchmark = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "benchmarks" / "stdlib.py")
)
audit = benchmark["audit"]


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
        groups = report["eligibility"]
        for label in ("source_only", "with_stubs"):
            totals = report["totals"][label]
            partition = groups[label + ".all"]
            self.assertEqual(sum(partition.values()), totals["callables"])
            self.assertEqual(partition["enabled"], totals["enabled_forms"])
            self.assertEqual(
                sum(groups[label + ".reasons"].values()),
                totals["callables"] - totals["enabled_forms"],
            )
            for prefix in ("kind.", "shape."):
                self.assertEqual(
                    sum(
                        sum(group.values())
                        for key, group in groups.items()
                        if key.startswith(label + "." + prefix)
                    ),
                    totals["callables"],
                )
        self.assertIsNone(report["rendering"])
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

    def test_fixed_examples(self):
        cases = benchmark["expanded_examples"]()
        self.assertEqual(cases[:12], benchmark["examples"]())
        self.assertEqual(len({(m, s) for m, s, _, _ in cases}), len(cases))
        self.assertGreaterEqual(len({m for m, *_ in cases}), 100)
        for _, _, values, _ in cases:
            self.assertTrue(all(isinstance(v, str) for v in values.values()))

    def test_actual_response_required(self):
        from unittest.mock import Mock

        explorer = Mock()
        page = {"symbols": [{"name": "example", "kind": "function", "reason": ""}]}
        denied = {"symbols": [dict(page["symbols"][0], reason="restricted")]}
        for replies, status in (
            ([{"error": "unavailable"}], "description_error"),
            ([{"symbols": []}], "missing_symbol"),
            ([denied], "disabled"),
            ([page, {"error": "conversion"}], "run_error"),
            ([page, {"result": [1], "truncated": True}], "truncated"),
            ([page, {"result": [True]}], "mismatch"),
            ([page, {"result": [1]}], "passed"),
        ):
            with self.subTest(status=status):
                explorer.reset_mock()
                explorer.request.side_effect = replies
                (row,) = benchmark["exercise"](explorer, [("demo", "example", {}, [1])])
                self.assertEqual(row["status"], status)
                self.assertEqual(row["passed"], status == "passed")
                self.assertEqual(explorer.request.call_count, len(replies))

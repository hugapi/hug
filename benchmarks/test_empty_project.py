"""Offline checks for the empty-project clock and the frozen review archive."""

import gzip
import json
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
# Discovery puts benchmarks/http.py ahead of the standard library.
with patch.object(
    sys, "path", [item for item in sys.path if Path(item).resolve() != HERE]
):
    quote = runpy.run_path(str(HERE / "empty_project.py"))["quote"]
FORM = (
    '<input name="_hug_csrf" value="ticket"><input name="weight">'
    '<input name="international"><button>Calculate Shipping</button>'
)


class FirstResultTests(unittest.TestCase):
    def test_missing_session_or_control_fails_before_submission(self):
        for response in [
            (200, None, FORM),
            (200, "id=one", FORM.replace("weight", "other")),
        ]:
            send = Mock(return_value=response)
            with (
                patch.dict(quote.__globals__, request=send),
                self.assertRaisesRegex(RuntimeError, "Incomplete"),
            ):
                quote("host")
            send.assert_called_once_with("host")

    def test_wrong_answer_is_never_retried(self):
        send = Mock(
            side_effect=[
                (200, "id=one; HttpOnly", FORM),
                (200, None, '<pre id="hug-result">12.5</pre>'),
            ]
        )
        with (
            patch.dict(quote.__globals__, request=send),
            self.assertRaisesRegex(RuntimeError, "Unexpected"),
        ):
            quote("host")
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args.args[1]["_hug_csrf"], "ticket")
        self.assertEqual(send.call_args.kwargs["Cookie"], "id=one")

    def test_frozen_trial_keeps_every_stage_and_launch(self):
        report = json.loads(
            gzip.decompress(
                (HERE / "results/linux-release-review-4aed4f11.json.gz").read_bytes()
            )
        )
        data = report["empty-project"]
        rows = data["samples_ns"]
        self.assertEqual(len(rows), 100)
        self.assertFalse(data["smoke"])
        self.assertEqual(
            data["sha256"], report["reload"]["environment"]["wheel_sha256"]
        )
        for row in rows:
            self.assertGreater(row["launch_result"], row["launch_form"])
            self.assertEqual(
                row["total"],
                row["venv"] + row["install"] + row["copy"] + row["launch_result"],
            )
        for stage in rows[0]:
            values = sorted(row[stage] for row in rows)
            self.assertEqual(
                data["percentiles_ms"][stage],
                {f"p{p}": values[p - 1] / 1e6 for p in (50, 95, 99)},
            )

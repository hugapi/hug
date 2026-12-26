"""Offline checks for the empty-project clock and the frozen review archive."""

import gzip
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
# Discovery puts benchmarks/http.py ahead of the standard library.
with patch.object(
    sys, "path", [item for item in sys.path if Path(item).resolve() != HERE]
):
    driver = runpy.run_path(str(HERE / "empty_project.py"))
    quote = driver["quote"]
FORM = (
    '<input name="_hug_csrf" value="ticket"><input name="weight">'
    '<input name="international"><button>Calculate Shipping</button>'
)


class FirstResultTests(unittest.TestCase):
    def test_pair_order_and_web_only_default_without_installing(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        wheel = root / "hug.whl"
        wheel.touch()
        qt = root / "qt"
        qt.mkdir()
        for name in ("pyside6_essentials", "shiboken6"):
            (qt / f"{name}-6.whl").touch()
        for args, order in [
            ([], [None, None]),
            (["--native-wheelhouse", str(qt)], [None, qt, qt, None]),
        ]:
            sample = Mock(return_value={"total": 1})
            with (
                patch.object(
                    sys, "argv", ["driver", str(wheel), "--samples", "2", *args]
                ),
                patch.dict(quote.__globals__, sample=sample),
                patch("builtins.print"),
            ):
                driver["main"]()
            self.assertEqual([call.args[2] for call in sample.call_args_list], order)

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

    def test_default_qt_probe_checks_result_before_accepting_timing(self):
        sample = driver["NATIVE"]["sample"]
        row = {
            "ready": 13,
            "submit": 14,
            "done": 15,
            "result": "45.0",
            "visible": True,
            "beats": [],
            "calls": [],
        }
        with patch("subprocess.run") as run:
            run.return_value.stdout = json.dumps(row)
            result = sample(".", {}, False, cli="hug", explicit=False, started=10)
            self.assertEqual(run.call_args.args[0], ["hug", "ui", "calculate_shipping"])
            self.assertEqual((result["ready"], result["done"]), (3, 5))
            for invalid in [{"done": 13}, {"visible": False}, {"result": "12.5"}]:
                run.return_value.stdout = json.dumps(row | invalid)
                with self.assertRaisesRegex(RuntimeError, "Invalid native interaction"):
                    sample(".", {}, False, cli="hug", explicit=False, started=10)

    def test_frozen_trial_keeps_every_stage_and_launch(self):
        report = json.loads(
            gzip.decompress(
                (HERE / "results/linux-release-review-4aed4f11.json.gz").read_bytes()
            )
        )
        data = report["empty-project"]
        self.assertFalse(data["smoke"])
        self.assertEqual(
            data["sha256"], report["reload"]["environment"]["wheel_sha256"]
        )
        self.check_samples(data)

    def test_clean_install_pairs_keep_independent_stage_clocks(self):
        path = HERE / "results/linux-empty-project-af06f3cd.json.gz"
        data = json.loads(gzip.decompress(path.read_bytes()))
        self.assertFalse(data["smoke"])
        self.assertEqual(
            data["sha256"],
            "5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727",
        )
        self.assertEqual(data["inputs_sha256"][data["wheel"]], data["sha256"])
        self.assertEqual(len(data["load_1m"]), 100)
        self.assertEqual(
            data["order"], "web first on odd pairs, native first on even pairs"
        )
        self.check_samples(data)
        self.check_samples(data["native"])

    def check_samples(self, data):
        rows = data["samples_ns"]
        self.assertEqual(len(rows), 100)
        for row in rows:
            self.assertGreater(min(row.values()), 0)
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

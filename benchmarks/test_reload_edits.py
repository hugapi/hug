"""Check irregular save evidence offline, including failures and stale replies."""

import gzip
import json
import random
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
with patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]):
    DRIVER = runpy.run_path(str(HERE / "reload_edits.py"))


class Edits(unittest.TestCase):
    def test_replay_same_irregular_cadence_and_first_answer(self):
        archive = HERE / "results/linux-reload-edits-desktop67.json.gz"
        data = json.loads(gzip.decompress(archive.read_bytes()))
        self.assertEqual(
            data["environment"]["wheel_sha256"],
            "d39a624f9d9b2dc0843668c43e86c2c4461c1d450ed9468ce0f21f1e64e9db17",
        )
        self.assertEqual(data["board"]["before_sha256"], data["board"]["after_sha256"])
        rng = random.Random(315)
        pauses = [rng.randint(20, 220) for _ in range(100)]
        for name in ("shipping", "board"):
            report = data[name]
            samples = report["samples"]
            self.assertEqual([row["pause_ms"] for row in samples], pauses)
            for index, row in enumerate(samples):
                self.assertEqual(row["expected"], index % 2 == 0)
                self.assertEqual(row["outcome"], "correct")
                observations = row["observations"]
                self.assertEqual(observations[-1][1], "correct")
                self.assertTrue(
                    all(
                        s in DRIVER["RELOAD"]["TRANSIENT"] for _, s in observations[:-1]
                    )
                )
                times = [t for t, _ in observations]
                self.assertGreater(times[0], 0)
                self.assertEqual(sorted(set(times)), times)
            self.assertEqual(DRIVER["summary"](samples, 100), report["summary"])

    def test_accept_only_complete_public_board(self):
        classify = DRIVER["classify"]
        page = '<h1>Post board</h1><input name="email"><input name="text"><input name="_hug_csrf">'
        page += "".join(f"<td>parcel-{i:02}</td>" for i in range(24, 4, -1))
        self.assertEqual(classify(page, False), "correct")
        self.assertEqual(classify(page, True), "previous")
        for bad in (
            page + "reader@example.org",
            page.replace("parcel-15", "parcel-14"),
            page.replace("email", "phone"),
            page + "<h1>Town board</h1>",
        ):
            self.assertNotIn(classify(bad, True), {"correct", "previous"})

    def simulate(self, responses):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = root / "app.py"
        target.write_bytes(b"old")
        stamp = target.stat().st_mtime_ns
        child = Mock()
        child.poll.return_value = None
        save = DRIVER["save"]
        with patch("time.sleep") as delay:
            result = save(
                target, b"new", child, 1, Mock(side_effect=responses), True, 80
            )
        self.assertEqual(delay.call_args_list[0].args, (0.08,))
        self.assertEqual(target.read_bytes(), b"new")
        self.assertEqual(target.stat().st_mtime_ns, stamp)
        return result

    def test_previous_503_and_transport_failures_are_distinct(self):
        replies = [
            "previous",
            "http_503",
            "http_503",
            "refused",
            "reset",
            "timeout",
            "correct",
        ]
        row = self.simulate(replies)
        self.assertEqual([kind for _, kind in row["observations"]], replies)
        stats = DRIVER["summary"]([row], 1)
        self.assertEqual(stats["completed"], 1)
        self.assertEqual(stats["edits_with_503"], 1)
        self.assertEqual(stats["probes"]["http_503"], 2)

    def test_unexpected_reply_cannot_be_retried_or_contribute_to_percentiles(self):
        row = self.simulate(["wrong_rows", "correct"])
        self.assertEqual(row["outcome"], "wrong_rows")
        self.assertEqual(len(row["observations"]), 1)
        complete = self.simulate(["correct"])
        self.assertEqual(
            DRIVER["summary"]([complete, complete, row], 3)["elapsed_ms"], {}
        )

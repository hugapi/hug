"""Check captured board equivalence and independently audit the archived trial."""

import gzip
import json
import math
import runpy
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORT = HERE / "results/linux-store-http-desktop70.json.gz"
fingerprint = runpy.run_path(str(HERE / "store_http.py"))["fingerprint"]


class BoardReads(unittest.TestCase):
    def test_only_matching_nonces_are_interchangeable(self):
        def page(style, script, text="board"):
            body = f'<style nonce="{style}"></style><script nonce="{script}"></script>{text}'
            policy = f"style-src 'nonce-{style}'; script-src 'nonce-{script}'"
            return [("/", False, body, True, policy)]

        a, b = "a" * 64, "b" * 64
        self.assertEqual(fingerprint(page(a, a)), fingerprint(page(b, b)))
        self.assertNotEqual(fingerprint(page(a, a)), fingerprint(page(a, a, "changed")))
        with self.assertRaises(ValueError):
            fingerprint(page(a, b))

    @unittest.skipUnless(REPORT.is_file(), "archived samples absent")
    def test_raw_trials(self):
        rows = json.loads(gzip.decompress(REPORT.read_bytes()))
        self.assertEqual(len(rows), 12)
        for key in ("database", "html", "python", "aiohttp", "psutil"):
            self.assertEqual(len({row[key] for row in rows}), 1)
        self.assertNotEqual(rows[0]["store"], rows[1]["store"])
        for index, row in enumerate(rows):
            self.assertEqual(row["pair"], 1 + index // 2)
            self.assertEqual(
                row["label"], ("before", "after", "after", "before")[index % 4]
            )
            self.assertEqual(
                row["store"], rows[0 if row["label"] == "before" else 1]["store"]
            )
            if index < 2:
                self.assertEqual(
                    row["access"],
                    {"pages": 11, "fragments": 11, "restart": True, "keyboard": False},
                )
            for phase, count in (("warm", 50), ("fixed", 250)):
                trial = row[phase]
                self.assertEqual(trial["outcomes"], {"ok": count})
                self.assertEqual(len(trial["samples"]), count)
                bodies = []
                for (delay, elapsed, status), (body, size) in zip(
                    trial["samples"], trial["body_samples"], strict=True
                ):
                    self.assertEqual(status, "ok")
                    self.assertGreater(size, 0)
                    self.assertLessEqual(delay, body)
                    self.assertLessEqual(body, delay + elapsed)
                    bodies.append(body)
                for p in (50, 95, 99) if count >= 100 else (50, 95):
                    self.assertEqual(
                        trial["body_total"][f"p{p}_ms"],
                        sorted(bodies)[math.ceil(p * count / 100) - 1] / 1e6,
                    )

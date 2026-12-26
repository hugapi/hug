"""Audit the shipping correction trial without a worker or client packages."""

import gzip
import hashlib
import json
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

HERE = Path(__file__).resolve().parent
with (
    patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]),
    patch.dict(sys.modules, aiohttp=SimpleNamespace(), psutil=SimpleNamespace()),
):
    DRIVER = runpy.run_path(str(HERE / "invalid_weight.py"))


class Rejection(unittest.IsolatedAsyncioTestCase):
    async def test_wrong_status_wrong_field_and_extra_data_fail(self):
        session = MagicMock()
        response = session.post.return_value.__aenter__.return_value
        response.content_type = "application/json"
        body = json.dumps(DRIVER["ERROR"])
        for status, text, expected in [
            (400, body, "ok"),
            (422, body, "wrong_rejection"),
            (400, body.replace("weight", "price"), "wrong_correction"),
            (400, body.replace("invalid_float", "required"), "wrong_correction"),
            (400, body.replace("number.", "number. 10"), "wrong_correction"),
            (400, "weight", "invalid_json"),
        ]:
            with self.subTest(status=status, text=text):
                response.status = status
                response.read = AsyncMock(return_value=text.encode())
                self.assertEqual(await DRIVER["reject"](session, "url"), expected)


class Evidence(unittest.TestCase):
    def test_a_correct_400_cannot_hide_a_handler_call_or_a_broken_counter(self):
        options = {"rate": 1, "warmup": 1, "seconds": 1}
        phase = {"calls": 0, "outcomes": {"ok": 1}}
        row = {
            "startup_calls": 1,
            "warm": phase,
            "fixed": phase,
            "recovery": "ok",
            "total_calls": 2,
        }
        check = DRIVER["correct"]
        self.assertTrue(check(row, options, True))
        self.assertFalse(check(row, options, False))
        for change in [
            {"fixed": phase | {"calls": 1}},
            {"warm": phase | {"outcomes": {"dropped": 1}}},
            {"startup_calls": 0},
            {"total_calls": 3},
            {"recovery": "wrong_value"},
        ]:
            self.assertFalse(check(row | change, options, True))

    def test_each_ticket_and_both_bracketing_probes(self):
        archive = HERE / "results/linux-invalid-weight-af06f3cd.json.gz"
        data = json.loads(gzip.decompress(archive.read_bytes()))
        env = data["environment"]
        self.assertEqual(
            env["wheel_sha256"],
            "5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727",
        )
        self.assertEqual(
            env["counted_sha256"],
            hashlib.sha256(DRIVER["instrument"]().encode()).hexdigest(),
        )
        verify = runpy.run_path(str(HERE / "test_warm_release.py"))["WarmRelease"]()
        for kind, total in (("invalid", 2), ("valid", 70_002)):
            run = data[kind]
            self.assertTrue(DRIVER["correct"](run, data["options"], kind == "invalid"))
            self.assertEqual(run["total_calls"], total)
            verify.check_phase(run["warm"], 10)
            verify.check_phase(run["fixed"], 60)

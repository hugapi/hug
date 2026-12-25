"""Verify the protected board driver, independently of either application's speed."""

import asyncio
import json
import os
import re
import runpy
import subprocess
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from test_html_oracle import PAGES, document, reader

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks/board_html.py"
DRIVER = runpy.run_path(str(SCRIPT))
REPLAY = runpy.run_path(str(SCRIPT.with_name("html_replay.py")))


class HTMLDriver(unittest.TestCase):
    def test_equal_totals_cannot_mask_different_pages_or_failed_verification(self):
        same = DRIVER["matched_ok"]
        live = {"all_verified": True, "body_samples": [[1, 100], [2, 80]]}
        self.assertTrue(same(live, dict(live, body_samples=[[9, 100], [8, 80]])))
        self.assertFalse(same(live, dict(live, body_samples=[[1, 80], [2, 100]])))
        self.assertFalse(same(live, dict(live, all_verified=False)))
        self.assertFalse(same(dict(live, all_verified=False), live))

    def test_same_rate_replay_rotates_within_each_candidate_order(self):
        for candidate in ("hug", "uvicorn"):
            for start in (0, 1):
                self.assertEqual(
                    DRIVER["read_order"](candidate, start),
                    DRIVER["read_order"](candidate, start + 2)[::-1],
                )
        for invalid in ("fragment", "write"):
            run = subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    SCRIPT,
                    "--measure",
                    invalid,
                    "--matched-replay",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("requires --measure full", run.stderr)

    def test_distinct_slot_cookies_and_masked_tokens_only(self):
        widths = [(48, 64, 50)] * 2
        slots = REPLAY["sessions"](widths)
        self.assertEqual(len({token for _, token in slots}), 2)
        self.assertEqual(len({h["Cookie"] for h, _ in slots}), 2)
        raw = document(reader(PAGES[0][1]))
        masked = raw.replace("test&amp;token", "0" * 64)
        fixtures = [("/", False, masked, True, "policy")]
        responses = REPLAY["responses"](fixtures, slots)
        self.assertEqual(len(responses), 2)
        self.assertNotIn(("/", False, None), responses)
        for headers, token in slots:
            sid = headers["Cookie"]
            self.assertEqual(
                (len(sid), len(token), len(headers["Authorization"])), widths[0]
            )
            body, reply = responses["/", False, sid]
            self.assertEqual(reply["Set-Cookie"].split(";")[0], sid)
            self.assertEqual(reply["Content-Security-Policy"], "policy")
            self.assertEqual(body, masked.encode().replace(b"0" * 64, token))
        with self.assertRaises(ValueError):
            REPLAY["responses"]([("/", False, raw, True, None)], slots)
        with self.assertRaises(ValueError):
            REPLAY["responses"](fixtures, REPLAY["sessions"]([(48, 32, 50)]))

    def test_wrong_sessions_and_unsent_tickets_cannot_count_as_success(self):
        page = PAGES[0][1]
        body = document(reader(page)).encode()
        cookie = "session=one"
        cases = iter([(cookie, body), ("session=other", body), (cookie, b"bad token")])

        def get(url, headers, allow_redirects):
            self.assertFalse(allow_redirects)
            self.assertEqual(headers["Cookie"], cookie)
            saved, payload = next(cases)
            return nullcontext(
                SimpleNamespace(
                    headers={"Set-Cookie": saved + "; HttpOnly"},
                    content_type="text/html",
                    status=200,
                    read=AsyncMock(return_value=payload),
                )
            )

        async def load(
            session, url, parent, connections, count, rate, *, timed_request
        ):
            samples = [
                (0, 1, await timed_request(session, url, i, 0))
                for i in range(count - 1)
            ]
            return {"samples": [*samples, None]}

        scheduler = {"load": load, "percentiles": list}
        with patch.object(runpy, "run_path", return_value=scheduler):
            report = asyncio.run(
                DRIVER["read_phase"](
                    SimpleNamespace(get=get),
                    "http://127.0.0.1:9001/",
                    None,
                    SimpleNamespace(measure="full", connections=1),
                    [("/", page)],
                    [({"Cookie": cookie}, b"test&amp;token")],
                    1,
                    4,
                )
            )
        self.assertFalse(report["all_verified"])
        self.assertEqual(
            [sample and sample[2] for sample in report["samples"]],
            ["ok", "wrong_session", "wrong_session", None],
        )
        self.assertEqual(report["successful_body_bytes"], len(body))
        self.assertIsNone(report["body_samples"][-1])
        self.assertEqual(report["body_total"], [report["body_samples"][0][0]])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_HTML_BENCHMARK") == "1",
        "requires the HTML benchmark environment and Chromium",
    )
    def test_one_pair_per_workload(self):
        self.smoke(("full", "fragment", "write"))

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_HTML_BENCHMARK") == "1",
        "requires the HTML benchmark environment and Chromium",
    )
    def test_matched_full_pair(self):
        self.smoke(("full",), matched=True)

    def smoke(self, kinds, *, matched=False):
        for kind in kinds:
            with self.subTest(kind=kind):
                run = subprocess.run(
                    [
                        sys.executable,
                        "-IB",
                        str(SCRIPT),
                        *(["--matched-replay"] if matched else []),
                        "--browser",
                        "--measure",
                        kind,
                        "--connections",
                        "2",
                        "--rate",
                        "12",
                        "--repeat",
                        "1",
                        "--warmup",
                        "1",
                        "--seconds",
                        "1",
                    ],
                    text=True,
                    capture_output=True,
                    timeout=120,
                    check=True,
                )
                # Include bare token_urlsafe(32) values and avoid printing a
                # rejected report in assertion output.
                if re.search(
                    r"(?i)bearer\s|hug_session_|_hug_csrf|mock=|f0{24,}|@example\.|<form |"
                    r"(?<![\w-])[\w-]{43}(?![\w-])",
                    run.stdout,
                ):
                    self.fail("Session or response data in benchmark report")
                report = json.loads(run.stdout)
                self.assertTrue(report["valid"])
                self.assertEqual(report["options"]["measure"], kind)
                self.assertEqual("matched_replay" in report["options"], matched)
                self.assertEqual(len(report["runs"]), 1)
                pair = report["runs"][0]
                self.assertEqual(set(pair), {"hug", "uvicorn"})
                self.assertEqual(
                    pair["hug"]["initial_database"], pair["uvicorn"]["initial_database"]
                )
                for name, result in pair.items():
                    self.assertEqual(
                        report["preflight"][name],
                        {
                            "pages": 11,
                            "fragments": 11,
                            "restart": True,
                            "keyboard": True,
                        },
                    )
                    self.assertTrue(result["valid"])
                    self.assertEqual("matched" in result, matched)
                    self.assertEqual("read_order" in result, matched)
                    phases = {"warmup": 12, "fixed": 12}
                    if kind != "write":
                        phases["replay"] = 24
                    for phase, count in phases.items():
                        sample = result[phase]
                        paired = matched and phase != "replay"
                        self.assertEqual("dispatch_to_body" in sample, paired)
                        if paired:
                            self.assertEqual(
                                result["read_order"], DRIVER["read_order"](name, 0)
                            )
                            self.assertTrue(result["matched"]["valid"])
                            twin = result["matched"][phase]
                            self.assertTrue(twin["all_verified"])
                            self.assertEqual(twin["outcomes"], {"ok": count})
                            self.assertEqual(
                                [b[1] for b in twin["body_samples"]],
                                [b[1] for b in sample["body_samples"]],
                            )
                            for data in (sample, twin):
                                times = sorted(
                                    body[0] - ticket[0]
                                    for body, ticket in zip(
                                        data["body_samples"],
                                        data["samples"],
                                        strict=True,
                                    )
                                )
                                self.assertEqual(
                                    data["dispatch_to_body"]["p50_ms"], times[5] / 1e6
                                )
                        self.assertEqual(sample["outcomes"], {"ok": count})
                        self.assertEqual(len(sample["samples"]), count)
                        self.assertEqual(len(sample["body_samples"]), count)
                        self.assertEqual(
                            sample["successful_body_bytes"],
                            sum(size for _, size in sample["body_samples"]),
                        )
                        if kind == "write":
                            self.assertTrue(sample["audit"]["clean"])
                            self.assertEqual(sample["audit"]["confirmed"], count)
                            self.assertEqual(sample["audit"]["committed"], count)
                        else:
                            self.assertTrue(sample["all_verified"])

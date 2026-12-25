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


class HTMLDriver(unittest.TestCase):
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
        for kind in ("full", "fragment", "write"):
            with self.subTest(kind=kind):
                run = subprocess.run(
                    [
                        sys.executable,
                        "-IB",
                        str(SCRIPT),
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
                    r"(?i)bearer\s|hug_session_|_hug_csrf|@example\.|<form |"
                    r"(?<![\w-])[\w-]{43}(?![\w-])",
                    run.stdout,
                ):
                    self.fail("Session or response data in benchmark report")
                report = json.loads(run.stdout)
                self.assertTrue(report["valid"])
                self.assertEqual(report["options"]["measure"], kind)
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
                    phases = {"warmup": 12, "fixed": 12}
                    if kind != "write":
                        phases["replay"] = 24
                    for phase, count in phases.items():
                        sample = result[phase]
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

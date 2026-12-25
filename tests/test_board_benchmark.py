"""Guard the SQLite read workload against counting bad responses as fast."""

import asyncio
import json
import os
import runpy
import subprocess
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "board.py"
DRIVER = runpy.run_path(str(SCRIPT))


class BoardBenchmark(unittest.TestCase):
    def test_uvicorn_owns_one_ephemeral_tcp_listener(self):
        command = DRIVER["COMMANDS"]["uvicorn"].split()
        self.assertNotIn("--fd", command)
        self.assertEqual(command[command.index("--host") + 1], "127.0.0.1")
        self.assertEqual(command[command.index("--port") + 1], "0")

        def origin(*addresses):
            def connections(*, kind):
                self.assertEqual(kind, "tcp4")
                yield SimpleNamespace(status="ESTABLISHED", laddr=None)
                for ip, port in addresses:
                    yield SimpleNamespace(
                        status="LISTEN", laddr=SimpleNamespace(ip=ip, port=port)
                    )

            process = SimpleNamespace(
                is_running=lambda: True, net_connections=connections
            )
            return asyncio.run(DRIVER["uvicorn_origin"](process))

        local = ("127.0.0.1", 49001)
        self.assertEqual(origin(local), "http://127.0.0.1:49001/")
        with self.assertRaises(RuntimeError):
            origin(("0.0.0.0", 49001))
        with self.assertRaises(RuntimeError):
            origin(local, ("127.0.0.1", 49002))

    def setUp(self):
        self.rows = DRIVER["records"]()
        self.cases = DRIVER["pages"](self.rows)

    def test_oracle_exhausts_consecutive_ids_without_gaps(self):
        self.assertEqual(len(self.cases), 11)
        self.assertEqual(self.cases[0][0], "")
        self.assertEqual(self.cases[0][1]["next_cursor"], "184")
        self.assertEqual(self.cases[1][0], "?cursor=184")
        self.assertEqual(self.cases[-1][0], "?cursor=4")
        self.assertIsNone(self.cases[-1][1]["next_cursor"])
        self.assertEqual(len(self.cases[-1][1]["items"]), 3)
        self.assertEqual(
            [item for _, page in self.cases for item in page["items"]],
            self.rows[::-1],
        )

    def test_rejection_requires_the_expected_query_error(self):
        rejected = DRIVER["rejected_limit"]
        mime = "application/json"
        for name, status, payload in (
            ("hug", 400, {"errors": [{"field": "limit", "code": "invalid_integer"}]}),
            (
                "uvicorn",
                422,
                {"detail": [{"loc": ["query", "limit"], "type": "int_parsing"}]},
            ),
        ):
            valid = json.dumps(payload).encode()
            self.assertTrue(rejected(name, status, mime, valid))
            self.assertFalse(rejected(name, 200, mime, valid))
            self.assertFalse(rejected(name, status, "text/plain", valid))
            for invalid in (
                b"limit",
                b'{"message":"limit"}',
                valid.replace(b"limit", b"cursor"),
                valid.replace(b"int", b"float"),
                json.dumps(payload | {"items": []}).encode(),
            ):
                self.assertFalse(rejected(name, status, mime, invalid))

    def test_only_complete_correct_public_pages_count(self):
        expected = self.cases[0][1]
        items = expected["items"]
        verify = DRIVER["verify"]
        mime = "application/json"
        good = json.dumps(expected).encode()
        self.assertEqual(verify(200, mime, good, expected), "ok")
        self.assertEqual(
            verify(200, mime, good.replace(b"+00:00", b"Z"), expected), "ok"
        )
        self.assertEqual(verify(200, mime, b"{", expected), "invalid_json")
        self.assertEqual(verify(503, mime, good, expected), "http_503")
        self.assertEqual(
            verify(200, "text/plain", good, expected), "wrong_content_type"
        )
        for changes, reason in [
            ({"next_cursor": None}, "wrong_cursor"),
            ({"items": items[:-1]}, "wrong_count"),
            ({"items": items[::-1]}, "wrong_row"),
            ({"items": [{"text": "same length"}] + items[1:]}, "wrong_fields"),
            ({"items": [items[0] | {"_email": "hidden"}] + items[1:]}, "wrong_fields"),
            (
                {"items": [items[0] | {"text": "person@example.invalid"}] + items[1:]},
                "email_exposed",
            ),
            ({"internal": True}, "wrong_shape"),
        ]:
            with self.subTest(reason=reason):
                body = json.dumps(expected | changes).encode()
                self.assertEqual(verify(200, mime, body, expected), reason)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_BOARD_BENCHMARK") == "1",
        "requires local HTTP comparison dependencies",
    )
    def test_tickets_align_with_body_samples_and_legacy_callback_still_works(self):
        http = runpy.run_path(str(SCRIPT.with_name("http.py")))
        parent = http["psutil"].Process()
        requests = []
        good = [json.dumps(page).encode() for _, page in self.cases[:2]]

        def get(url, allow_redirects):
            requests.append(url)
            if len(requests) == 4:
                raise TimeoutError
            body = good[len(requests) - 1] if len(requests) <= 2 else b"bad"
            return nullcontext(
                SimpleNamespace(
                    status=200,
                    content_type="application/json",
                    read=AsyncMock(return_value=body),
                )
            )

        settings = SimpleNamespace(rate=4, connections=1)
        report = asyncio.run(
            DRIVER["phase"](
                http,
                SimpleNamespace(get=get),
                "/posts",
                parent,
                settings,
                self.cases,
                1,
            )
        )
        self.assertEqual(requests, ["/posts" + query for query, _ in self.cases[:4]])
        self.assertEqual(
            report["outcomes"], {"ok": 2, "invalid_json": 1, "TimeoutError": 1}
        )
        self.assertEqual(report["successful_body_bytes"], sum(map(len, good)))
        first, second, third, fourth = report["body_samples"]
        self.assertEqual(first[1], len(good[0]))
        self.assertEqual(second[1], len(good[1]))
        self.assertEqual(third[1], 3)
        self.assertIsNone(fourth)
        self.assertEqual(
            report["body_total"], {"p50_ms": min(first[0], second[0]) / 1e6}
        )
        for (delay, elapsed, _), (received, _) in zip(
            report["samples"][:3], [first, second, third], strict=True
        ):
            self.assertLessEqual(delay, received)
            self.assertLessEqual(received, delay + elapsed)

        callback = AsyncMock(return_value="ok")
        legacy = asyncio.run(
            http["load"](None, "/posts", parent, 1, 2, request=callback)
        )
        self.assertEqual(legacy["outcomes"], {"ok": 2})
        callback.assert_awaited_with(None, "/posts")

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_BOARD_BENCHMARK") == "1",
        "requires local HTTP comparison dependencies",
    )
    def test_real_adapters_without_timings(self):
        run = subprocess.run(
            [sys.executable, "-IB", SCRIPT, "--check-only"],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["rows"], 203)
        self.assertEqual(report["page_size"], 20)
        self.assertEqual(len(report["database_sha256"]), 64)
        (pair,) = report["runs"]
        self.assertEqual(set(pair), {"hug", "uvicorn"})
        for result in pair.values():
            self.assertEqual(result["verified_pages"], 11)
            self.assertEqual(len(result["page_bytes"]), 11)
            self.assertGreater(result["page_bytes"][0], result["page_bytes"][-1])
            self.assertGreater(result["page_bytes"][-1], 0)
            self.assertNotIn("fixed", result)
        self.assertNotIn("@example.invalid", run.stdout)

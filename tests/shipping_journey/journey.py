"""Opt-in, installed-wheel checks. See docs/shipping-journey.md."""

import asyncio
import json
import os
import runpy
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HUG = Path(sys.executable).with_name("hug")
TARGET = "quote_shipping"
DOMESTIC = {"weight": 10}
ABROAD = {"weight": 10, "international": True}
EXPRESS = {"weight": 10, "service": "Express", "note": "Box"}
INVALID = {"weight": "heavy"}
CHOICE = {"weight": 10, "service": "Slow"}
NEGATIVE = {"weight": -1}
FAILURE = {"weight": 99}


def quote(cost, note=None):
    return {"cost": cost, "note": note}


class Shipping(unittest.TestCase):
    def setUp(self):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.project / "shipping.py"
        shutil.copyfile(Path(__file__).with_name("shipping.py"), self.app)

    def command(self, *args, status=0):
        p = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(p.returncode, status, p)
        return p.stdout, p.stderr

    def phases(self):
        # Keep the oracle independent of the implementation. Avoid stale .pyc
        # when two same-length revisions arrive in the same second.
        source = self.app.read_text()
        self.assertEqual(source.count("4.50"), 1)
        for phase, rate, observed in [
            ("baseline", "4.50", 45),
            ("regression", "5.00", 50),
            ("restored", "4.50", 45),
        ]:
            self.app.write_text(source.replace("4.50", rate))
            print(self._testMethodName, phase, flush=True)
            yield observed

    def test_examples(self):
        self.app.unlink()
        for path in (ROOT / "examples/quotes").glob("file.*"):
            shutil.copyfile(path, self.project / path.name)
        self.app = self.project / "file.py"
        for cost in self.phases():
            failed = int(cost != 45)
            out, _ = self.command("inspect", TARGET, "--examples")
            self.assertIn("Expected result 45", out)
            self.assertIn("Expected exception ValueError", out)
            out, err = self.command("test", TARGET, status=failed)
            self.assertIn(f"4 examples, {failed} failed", out + err)
            self.assertIn("Negative: passed", out + err)
            args = ("test", TARGET, "--example", "International", "--json")
            out, _ = self.command(*args, status=failed)
            self.assertEqual(json.loads(out)["observed"], {"kind": "withheld"})
            out, _ = self.command(*args, "--show-result", status=failed)
            self.assertEqual(
                json.loads(out)["observed"], {"kind": "returns", "value": cost}
            )
            out, err = self.command("test", TARGET, "--interfaces", status=failed)
            report = (out + err).splitlines()
            self.assertEqual(
                sum(line.endswith(": PASS") for line in report), 10 - 3 * failed
            )
            self.assertEqual(
                {line for line in report if line.endswith(": FAIL")},
                {f"case 2 {name}: FAIL" for name in ("python", "cli", "http")}
                if failed
                else set(),
            )

    def test_python(self):
        for cost in self.phases():
            call = runpy.run_path(str(self.app))[TARGET]
            self.assertEqual(call(**DOMESTIC), quote(12.5))
            self.assertEqual(call(**ABROAD), quote(cost))
            self.assertEqual(call(**EXPRESS), quote(17.5, "Box"))
            with self.assertRaises(TypeError):
                call(**INVALID)
            # A direct call does not enforce Literal.
            self.assertEqual(call(**CHOICE), quote(12.5))
            with self.assertRaises(ValueError):
                call(**NEGATIVE)
            with self.assertRaises(RuntimeError):
                call(**FAILURE)

    def test_cli(self):
        for cost in self.phases():
            for args, expected in [
                (["10"], quote(12.5)),
                (["10", "--international"], quote(cost)),
                (["10", "--service", "Express", "--note", "Box"], quote(17.5, "Box")),
            ]:
                out, _ = self.command("run", TARGET, *args)
                self.assertEqual(json.loads(out), expected)
            for args, status, message in [
                (["heavy"], 2, "weight / invalid_float"),
                (["10", "--service", "Slow"], 2, "service / invalid_choice"),
                (["-1"], 1, "ValueError: Weight cannot be negative."),
                (["99"], 1, "RuntimeError: Internal courier failure"),
            ]:
                _, err = self.command("run", TARGET, *args, status=status)
                self.assertIn(message, err)

    def test_http(self):
        import httpx

        for cost in self.phases():
            with subprocess.Popen(
                [HUG, "serve", TARGET],
                cwd=self.project,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            ) as server:
                try:
                    self.assertTrue(select.select([server.stdout], [], [], 10)[0])
                    url = server.stdout.readline().strip()
                    self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/$")
                    with httpx.Client(base_url=url, trust_env=False) as client:
                        for args, status, expected in [
                            (DOMESTIC, 200, quote(12.5)),
                            (ABROAD, 200, quote(cost)),
                            (INVALID, 400, "invalid_float"),
                            (CHOICE, 400, "invalid_choice"),
                            (NEGATIVE, 500, None),
                            (FAILURE, 500, None),
                            (EXPRESS, 200, quote(17.5, "Box")),
                        ]:
                            response = client.post("/quote-shipping", json=args)
                            self.assertEqual(response.status_code, status)
                            if status == 200:
                                self.assertEqual(response.json(), expected)
                            elif status == 400:
                                self.assertEqual(
                                    response.json()["errors"][0]["code"], expected
                                )
                            else:
                                self.assertEqual(response.content, b"")
                finally:
                    server.kill()

    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise(cost):
            server = StdioServerParameters(
                command=str(HUG), args=["mcp", TARGET], cwd=self.project
            )
            async with (
                asyncio.timeout(25),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(tool.name, TARGET)
                fields = tool.inputSchema["properties"]
                self.assertEqual(fields["service"]["enum"], ["Standard", "Express"])
                self.assertEqual(fields["note"]["type"], ["string", "null"])
                for args, message in [
                    (INVALID, "finite number"),
                    (CHOICE, "Standard, Express"),
                    (NEGATIVE, "Tool failed"),
                    (FAILURE, "Tool failed"),
                ]:
                    error = await client.call_tool(TARGET, args)
                    self.assertTrue(error.isError)
                    self.assertIn(message, error.content[0].text)
                    self.assertNotIn("Internal courier failure", str(error))
                for args, expected in [
                    (DOMESTIC, quote(12.5)),
                    (ABROAD, quote(cost)),
                    (EXPRESS, quote(17.5, "Box")),
                ]:
                    result = await client.call_tool(TARGET, args)
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent, {"result": expected})

        for cost in self.phases():
            asyncio.run(exercise(cost))


if __name__ == "__main__":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["HUG_PYTHON"] = sys.executable
    unittest.main(verbosity=2)

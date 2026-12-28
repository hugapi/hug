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

    def terminal(self, weight, keys, expected):
        import pexpect

        with pexpect.spawn(
            str(HUG),
            ["tui", TARGET],
            cwd=str(self.project),
            env={
                "HOME": str(self.project),
                "HUG_PYTHON": sys.executable,
                "TERM": "xterm-256color",
                "LC_ALL": "C.UTF-8",
            },
            dimensions=(30, 100),
            encoding="utf8",
            timeout=8,
        ) as tty:
            tty.expect_exact("Weight")
            tty.send("\t\r" + weight + "\r" + keys)
            if isinstance(expected, dict):
                if tty.expect_exact(['"cost": ', "note is required."]):
                    self.fail("TUI required optional note")
                tty.expect_exact(str(expected["cost"]) + ",")
                tty.expect_exact('"note": ' + json.dumps(expected["note"]))
            else:
                tty.expect_exact(expected)
            tty.send("q")
            tty.expect(pexpect.EOF)

    def test_tui(self):
        # After applying weight focus moves to International. Tab past
        # Service and Note to explicitly set null, then past Reset to submit.
        null = "\t\t\r\t\t\r"
        for cost in self.phases():
            self.terminal("10", "\t" + null, quote(12.5))
            self.terminal("10", "\r" + null, quote(float(cost)))
            self.terminal("10", "\t\r\t\r\t\t\rBox\r\r", quote(17.5, "Box"))
            self.terminal("heavy", "\t" + null, "weight must be a finite number.")
            for weight in ("-1", "99"):
                self.terminal(weight, "\t" + null, "Could not confirm the result.")

    def test_tui_omitted(self):
        self.terminal("10", "\t" * 4 + "\r", quote(12.5))

    def test_native(self):
        for cost in self.phases():
            subprocess.run(
                [
                    "/usr/bin/python3",
                    "-I",
                    Path(__file__).with_name("native.py"),
                    HUG,
                    str(cost),
                ],
                cwd=self.project,
                check=True,
                timeout=60,
            )

    def test_web(self):
        from playwright.sync_api import expect, sync_playwright

        sys.path.insert(0, str(ROOT / "flutter"))
        from test_browser import click, session, type_in

        def submit(expected):
            click(page, "Quote Shipping")
            if isinstance(expected, dict):
                expected = json.dumps(expected, indent=2)
            expect(page.get_by_text(expected, exact=True).first).to_be_attached()
            self.assertNotIn(
                "Internal courier failure", page.locator("body").aria_snapshot()
            )

        with (
            sync_playwright() as driver,
            driver.chromium.launch(executable_path=os.environ.get("CHROME")) as browser,
        ):
            for cost in self.phases():
                with session(browser, [HUG, "web"], self.project, TARGET, 1280) as (
                    page,
                    actions,
                ):
                    failure = "Could not confirm the result. Check the outcome before trying again."
                    click(page, "Load example")
                    click(page, "Negative")
                    expect(page.get_by_role("textbox", name="Weight")).to_have_value(
                        "-1"
                    )
                    self.assertNotIn("quote_shipping", actions)
                    submit(failure)
                    type_in(page, "Weight", "10")
                    submit(quote(12.5))
                    type_in(page, "Weight", "heavy")
                    submit("weight must be a finite number.")
                    type_in(page, "Weight", "99")
                    submit(failure)
                    type_in(page, "Weight", "10")
                    international = page.get_by_role("checkbox", name="International")
                    international.dispatch_event("click")
                    submit(quote(float(cost)))
                    international.dispatch_event("click")
                    click(page, "Service Standard")
                    page.get_by_role("menuitem", name="Express").dispatch_event("click")
                    page.get_by_role(
                        "checkbox", name="Use null for Note"
                    ).dispatch_event("click")
                    expect(page.get_by_role("textbox", name="Note")).to_be_enabled()
                    type_in(page, "Note", "Box")
                    submit(quote(17.5, "Box"))
                    self.assertEqual(actions, ["open"] + [TARGET] * 6)


if __name__ == "__main__":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["HUG_PYTHON"] = sys.executable
    unittest.main(verbosity=2)

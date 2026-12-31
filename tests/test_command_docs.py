"""Run the offline command reference against the installed wheel."""

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, request, server

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = (ROOT / "docs/commands.md").read_text(encoding="utf-8")


class CommandDocsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="hug command guide ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        shipping, rates, addition, timer, catalog = re.findall(
            r"```python\n(.*?)```", COMMANDS, re.DOTALL
        )
        self.addition = addition
        (self.root / "rates.py").write_text(rates, encoding="utf-8")
        (self.root / "catalog.py").write_text(catalog, encoding="utf-8")
        (self.root / "file.py").write_text(shipping, encoding="utf-8")
        (self.root / "timer.py").write_text(timer, encoding="utf-8")

    def test_plain_script_guide_matches_the_guarded_program(self):
        script = self.root / "greet.py"
        for definition, arguments, greeting, spelling in (
            ("def greet(name: str):\n    print(name)", ["Ada"], "Ada", "name"),
            (
                (
                    '@hug.option("/last-name")\n'
                    'def greet(name: str, last_name: str = ""):\n'
                    "    print(name, last_name)"
                ),
                ["Ada", "/last-name", "Lovelace"],
                "Ada Lovelace",
                "/last-name",
            ),
            (
                (
                    "@hug.cli()\n"
                    'def greet(name: Annotated[str, hug.Argument()] = "World"):\n'
                    "    print(name)"
                ),
                [],
                "World",
                "name",
            ),
        ):
            with self.subTest(definition=definition):
                source = f"""import hug
from typing import Annotated
from pathlib import Path
Path("imported").touch()
{definition}
if __name__ == "__main__":
    hug.run(greet)
"""
                script.write_text(source, encoding="utf-8")
                sentinel = self.root / "imported"
                sentinel.unlink(missing_ok=True)
                guide = self.cli("docs", script.name, "--commands")
                self.assertFalse(sentinel.exists())
                self.assertIn(spelling, guide)
                result = subprocess.run(
                    [sys.executable, "-I", script.name, *arguments],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=15,
                )
                self.assertEqual(result.stdout, greeting + "\n")
                self.assertTrue(sentinel.exists())

    def test_documented_second_function(self):
        with (self.root / "file.py").open("a", encoding="utf-8") as source:
            source.write("\n" + self.addition)
        self.assertEqual(self.cli("run", "file.py:sum", "12", "8").strip(), "20")
        self.assertEqual(
            self.cli("run", "file.py:calculate_shipping", "10").strip(), "12.5"
        )

    def test_documented_shipping_receipt(self):
        self.assertEqual(
            self.cli("run", "rates.py", "shipping", "10"), "Shipping costs $12.50\n"
        )
        rates = self.root / "rates.py"
        rates.write_text(rates.read_text().replace("output=receipt", "output=str"))
        self.assertEqual(self.cli("run", "rates.py", "shipping", "10"), "12.5\n")

    def cli(self, *args, status=0, root=None):
        result = subprocess.run(
            [HUG, *args],
            cwd=root or self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_reference_search_and_live_help_agree_after_rename(self):
        for directory, name in (("old", "insured"), ("new", "fully_insured")):
            (self.root / "file.py").write_text(
                f"def delivery(*, {name}: bool | None = True, limit: int | None = 5, "
                f"signature: bool): return [{name}, limit, signature]\n",
                encoding="utf-8",
            )
            self.cli("docs", ".", "--build", directory)
            site = self.root / directory
            page = site / "reference/file/delivery/index.html"
            search = json.loads((site / "_hug/index.json").read_bytes())
            entry = next(row for row in search if row["title"] == "delivery")
            flag = name.replace("_", "-")
            expected = {
                f"--{flag}",
                f"--no-{flag}",
                f"--null-{flag}",
                "--limit",
                "--null-limit",
                "--signature",
            }
            for source in (
                page.read_text(encoding="utf-8")
                .split("<tbody>")[1]
                .split("</tbody>")[0],
                entry["text"],
                self.cli("run", "delivery", "--help"),
            ):
                options = set(re.findall(r"--[a-z-]+", source)) - {"--help"}
                self.assertEqual(options, expected)
            completion = self.cli("completion", "--", "run", "delivery", "--")
            self.assertEqual(
                set(completion.splitlines()), expected | {"--help", "--aws", "--on"}
            )
            args = ("--null-limit", "--signature", "true")
            for prefix, value in (("no", False), ("null", None)):
                result = self.cli("run", "delivery", f"--{prefix}-{flag}", *args)
                self.assertEqual(json.loads(result), [value, None, True])

    def test_reference_covers_installed_commands_and_examples(self):
        menu = self.cli("--help").partition("Try this")[0]
        advertised = set(re.findall(r"^  ([a-z]+) ", menu, re.MULTILINE))
        headings = set(re.findall(r"^## hug ([a-z]+)$", COMMANDS, re.MULTILINE))
        self.assertTrue(advertised)
        self.assertEqual(headings, advertised)

        output = {}
        for block in re.findall(r"```sh\n(.*?)```", COMMANDS, re.DOTALL):
            for command in block.strip().splitlines():
                invocation, _, redirect = command.partition(" > ")
                program, *args = shlex.split(invocation)
                self.assertEqual(program, "hug")
                result = self.cli(*args)
                output[invocation] = result.strip()
                if redirect:
                    self.assertIn(redirect, ("before.json", "after.json"))
                    (self.root / redirect).write_text(result, encoding="utf-8")

        self.assertEqual(output["hug run calculate_shipping 10"], "12.5")
        self.assertEqual(
            output["hug run calculate_shipping 10 --international"], "45.0"
        )
        self.assertEqual(output["hug run timer.py seconds 2 --extra 5"], "125")
        self.assertIn("0 failed", output["hug test calculate_shipping"])
        diff = json.loads(output["hug diff --strict --json before.json after.json"])
        self.assertEqual(diff["changes"], [])
        evidence = json.loads(output["hug inspect --runtime timer.py seconds --json"])
        self.assertEqual(
            {b["name"] for b in evidence["bindings"]}, {"/timer", "/seconds", "seconds"}
        )
        schema = json.loads(output["hug inspect --runtime timer.py --openapi"])
        self.assertEqual(set(schema["paths"]), {"/seconds"})
        extra = schema["paths"]["/seconds"]["get"]["parameters"][1]
        self.assertEqual(extra["schema"]["default"], 0)
        timer = self.root / "timer.py"
        timer.write_text(timer.read_text().replace("extra: int = 0", "extra: int = 5"))
        edited = json.loads(self.cli("inspect", "--runtime", "timer.py", "--openapi"))
        self.assertEqual(
            edited["paths"]["/seconds"]["get"]["parameters"][1]["schema"]["default"], 5
        )
        self.assertTrue((self.root / "site/index.html").is_file())

    def test_live_examples(self):
        with server(self.root, "calculate_shipping") as host:
            self.assertIn("international", request(host)[2])
        with server(self.root, "calculate_shipping", api=True) as host:
            status, body = api_request(
                host, "/calculate-shipping", '{"weight":10,"international":true}'
            )
            self.assertEqual((status, json.loads(body)), (200, 45))
            self.assertIn(
                "/calculate-shipping",
                json.loads(api_request(host, "/openapi.json")[1])["paths"],
            )
        with server(self.root, "catalog.py", dev=True) as host:
            status, _, page = request(host, path="/?tag=books&tag=games&available=true")
            self.assertEqual(status, 200)
            self.assertIn("books, games", page)
            self.assertIn("Available", page)
        with server(self.root, "timer.py", dev=True) as host:
            self.assertEqual(request(host, path="/timer")[0], 200)
            self.assertEqual(api_request(host, "/seconds?minutes=2"), (200, b"120"))
            self.assertEqual(request(host)[0], 404)

    def test_diagnostics_and_recovery(self):
        (self.root / "copy.py").write_bytes((self.root / "file.py").read_bytes())
        self.assertIn(
            "Ambiguous function", self.cli("run", "calculate_shipping", "10", status=2)
        )
        self.assertIn(
            "Choose a function",
            self.cli("ui", "--no-open", "calculate_shipping", status=2),
        )
        self.assertEqual(
            self.cli("run", "file.py:calculate_shipping", "10").strip(), "12.5"
        )
        (self.root / "copy.py").write_text("def broken(")
        self.assertIn("Cannot establish a complete index", self.cli("list", status=2))
        self.assertIn(
            "calculate_shipping", self.cli("inspect", "file.py:calculate_shipping")
        )
        self.assertIn(
            "no runnable examples", self.cli("test", "timer.py:seconds", status=2)
        )
        (self.root / "copy.py").write_text("def repaired(): pass")
        (self.root / "site").mkdir()
        self.assertIn(
            "already exists", self.cli("docs", ".", "--build", "site", status=2)
        )

    def test_first_steps_public_choice_help(self):
        guide = (ROOT / "docs/1.-first-steps.md").read_text(encoding="utf-8")
        express = re.findall(r"```python\n(.*?)```", guide, re.DOTALL)[1]
        (self.root / "file.py").write_text(express, encoding="utf-8")
        help_text = self.cli("run", "calculate_shipping", "--help")
        line = '--speed {standard,express} (default "standard")'
        self.assertIn(line, help_text)
        self.assertIn(line, guide)
        self.assertIn(
            "standard, express",
            self.cli(
                "run", "calculate_shipping", "10", "--speed", "overnight", status=2
            ),
        )

    def test_free_text_and_sensitive_defaults_stay_out_of_help(self):
        (self.root / "settings.py").write_text(
            'def send(note: str = "fictional internal note", api_token: str = "fictional private token"):\n'
            '    raise AssertionError("Help called the handler")\n',
            encoding="utf-8",
        )
        result = self.cli("run", "send", "--help")
        self.assertIn("--note Text (default hidden)", result)
        self.assertIn("--api-token Text (default hidden)", result)
        self.assertNotIn("fictional", result)

    def test_both_guides_and_links_work_offline(self):
        destination = self.root / "manual"
        self.cli("docs", ".", "--build", destination, root=ROOT)
        for page in ("commands", "troubleshooting"):
            index = destination / "docs" / page / "index.html"
            html = index.read_text(encoding="utf-8")
            links = re.findall('href="([^"]+)"', html)
            self.assertTrue(links)
            for link in links:
                path = link.partition("#")[0]
                if path and "://" not in path:
                    self.assertTrue((index.parent / path).is_file(), link)

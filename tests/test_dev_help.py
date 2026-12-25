"""Build a small site from the installed CLI and Python help, offline."""

import io
import re
import subprocess
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import hug
from test_runtime import HUG, request, server


class DevHelpTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        result = subprocess.run(
            [HUG, "dev", "--help"],
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
            check=True,
        )
        self.assertIn("hug ui calculate_shipping", result.stdout)
        self.assertIn("hug dev app.py", result.stdout)
        start = result.stdout.index("\nimport hug\n") + 1
        end = result.stdout.index("\nFor the form alone")
        self.source = result.stdout[start:end]
        self.assertEqual(list(self.root.iterdir()), [])

    def test_shipping_site_and_shared_section_from_terminal_help(self):
        (self.root / "app.py").write_text(self.source, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            status, cookie, quote = request(host)
            self.assertEqual(status, 200)
            status, _, delivery = request(host, path="/delivery")
            self.assertEqual(status, 200)
            self.assertIn('href="/delivery"', quote)
            self.assertIn('href="/"', delivery)
            for body in [quote, delivery]:
                self.assertEqual(body.count("Weekend orders ship Monday."), 1)
            self.assertNotIn("<form", delivery)
            cookie = cookie.split(";")[0]
            for fields, price in [({}, "12.5"), ({"international": "true"}, "45.0")]:
                hidden = dict(
                    re.findall(
                        r'<input type="hidden" name="([^"]+)" value="([^"]*)"', quote
                    )
                )
                self.assertEqual(
                    request(host, hidden | {"weight": "10"} | fields, Cookie=cookie)[0],
                    303,
                )
                status, _, quote = request(host, Cookie=cookie)
                self.assertEqual(status, 200)
                self.assertIn(f"<pre>{price}</pre>", quote)

    def test_python_help_examples_fit_the_same_site(self):
        def guidance(function):
            out = io.StringIO()
            with redirect_stdout(out):
                help(function)
            return out.getvalue()

        site = guidance(hug.site)
        self.assertIn("Every visitor", site)
        self.assertIn("Enforce access", site)
        self.assertIn("dispatch_note()", guidance(hug.page))
        form = guidance(hug.form)
        self.assertIn("clear_on_success", form)
        self.assertIn("distinct keys", form)

        style = textwrap.dedent(re.search(r"(?ms)^ +hug\.site\(\n.*?^ +\)$", site)[0])
        button = re.search(
            r'hug\.form\(calculate_shipping, button="Get quote"\)', form
        )[0]
        source = re.sub(r"(?m)^hug\.site\(.*$", style, self.source)
        source = source.replace("hug.form(calculate_shipping)", button)
        (self.root / "app.py").write_text(source, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("Get quote", page)
            self.assertIn("#225e98", page)

"""Walk the reference applications from disposable copies of the examples."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from test_runtime import FIXTURE, HUG, request, server_process

EXAMPLES = FIXTURE.parents[1]


class ReferenceApps(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)

    def command(self, *args, code=0):
        result = subprocess.run(
            args,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=12,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout.strip()

    @contextmanager
    def web(self, *args):
        output, errors = self.root / "out", self.root / "err"
        with server_process(
            args, cwd=self.root, output=output, errors=errors, env=self.env
        ) as child:
            deadline = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < deadline:
                line = output.read_bytes()
                if line.endswith(b"\n"):
                    url = urlsplit(line.decode().strip())
                    self.assertEqual(url.hostname, "127.0.0.1")
                    yield url.netloc
                    return
                time.sleep(0.01)
            self.fail(errors.read_text(errors="replace"))

    def test_export_keeps_quoted_records_and_existing_examples(self):
        shutil.copytree(EXAMPLES / "csv_tool", self.root, dirs_exist_ok=True)
        self.command(HUG, "test", "convert_csv", "--example", "Roster")
        self.command(HUG, "test", "convert_csv", "--interfaces", "--plan")
        self.assertIn("2 examples, 0 failed", self.command(HUG, "test", "convert_csv"))
        value = self.command(
            HUG,
            "run",
            "prepare_export",
            "--sheet.text",
            '001;"Oak, Inc."\n002;"two\nlines"',
            "--sheet.source",
            "semicolon",
        )
        self.assertEqual(
            json.loads(value), {"rows": 2, "csv": '001,"Oak, Inc."\r\n002,"two\nlines"'}
        )
        for text, count in (("", 0), ("code", 0), ("code\n001\n\n", 2)):
            result = self.command(
                HUG, "run", "prepare_export", "--sheet.text", text, "--sheet.header"
            )
            self.assertEqual(json.loads(result)["rows"], count)
        self.assertIn(
            "sheet.source",
            self.command(
                HUG,
                "run",
                "prepare_export",
                "--sheet.text",
                "001",
                "--sheet.source",
                "pipe",
                code=2,
            ),
        )
        with self.web(HUG, "web", "--html", "--no-open", "convert_csv") as host:
            status, cookie, form = request(host)
            self.assertEqual(status, 200)
            fields = {
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', form)[1],
                "text": "001;Oak",
                "source": "semicolon",
                "target": "comma",
            }
            status, _, page = request(host, fields, Cookie=cookie.split(";")[0])
            self.assertEqual(status, 200)
            self.assertIn(">001,Oak<", page)

    def test_journal_reopen_filter_stale_edit_and_migration(self):
        script = self.root / "file.py"
        shutil.copy(EXAMPLES / "linked_journal/file.py", script)

        def python(expression):
            return self.command(
                sys.executable,
                "-IB",
                "-c",
                'import sys; sys.path.insert(0, "."); import file; ' + expression,
            )

        def run(*args, code=0):
            return self.command(HUG, "run", *args, code=code)

        self.assertIn("whitespace", run("create_person", "", code=2))
        activity = run("create_activity", "Glaze")
        person = run("create_person", "Ari")
        self.assertIn("available record", run("record", activity, "999", code=2))
        first = run("record", activity, person, "--note", "Kiln")
        second = run("record", activity, person)
        run("rename", activity, "1", "Blue")
        self.assertIn("Refresh", run("rename", activity, "1", "Red", code=2))
        with self.web(HUG, "web", "--html", "--no-open", "file.py") as host:
            page = request(host)[2]
            self.assertIn("No note", page)
            self.assertEqual(page.count("<td>Blue</td>"), 2)
            filtered = request(host, path="/?filter.recent.show=No%20note")[2]
            self.assertNotIn("<td>Kiln</td>", filtered)
            self.assertEqual(filtered.count("<td>Blue</td>"), 1)
        run("correct_note", second, "1", "--note", "Bisque")
        self.assertIn(
            "Refresh", run("correct_note", second, "1", "--note", "Lost", code=2)
        )
        self.assertIn("Updated", run("correct_note", second, "2", "--note", "Cooled"))
        before = python("print(file.recent().items)")
        self.assertIn("Cooled", before)
        self.assertIn("Kiln", before)
        self.assertNotIn("Lost", before)
        self.assertEqual(python('print(len(file.recent(show="No note").items))'), "0")
        self.assertIn(f"'event': {first},", before)
        self.assertIn(f"'event': {second},", before)
        script.write_text(
            script.read_text().replace(
                '    note: str = ""\n',
                '    note: str = ""\n    location: str = "Studio"\n',
            )
        )
        self.assertEqual(
            python("print(file.events.plan_migration())"),
            "Migration(fields=('location',), records=2)",
        )
        python('file.events.migrate(backup="before.db")')
        self.assertEqual(python("print(file.recent().items)"), before)
        self.assertEqual(
            python(f"print(file.events.get({first}).record.location)"), "Studio"
        )
        self.assertTrue((self.root / "before.db").is_file())

    @unittest.skipUnless(sys.platform == "linux", "Linux source bundle")
    @unittest.skipUnless(importlib.util.find_spec("babel"), "requires Babel")
    def test_market_labels_share_recover_and_extend(self):
        source = EXAMPLES / "price_labels"
        self.command(
            HUG,
            "build",
            source / "labels.py:price_label",
            "--include",
            "README.md",
            "--output",
            "tags.hug",
        )
        info = json.loads(self.command(HUG, "install", "tags.hug", "--inspect"))
        self.assertEqual(
            set(info["files"]),
            {
                "labels.py",
                "README.md",
                "labels.hug.toml",
                "labels.price_label.examples.json",
            },
        )
        self.command(HUG, "install", "tags.hug", "--to", "Tags")
        launch = self.root / "Tags/launch"
        for bad in ("1,23", "12.345", "-1", "NaN", "1e99"):
            self.assertIn("optional cents", self.command(launch, "run", bad, code=2))
        self.assertEqual(self.command(launch, "run", " 12.5 "), "$12.50")
        self.assertEqual(
            self.command(
                launch, "run", "1234.50", "--currency", "EUR", "--locale", "de_DE"
            ),
            "1.234,50\xa0€",
        )
        script = launch.with_name("labels.py")
        script.write_text(script.read_text().replace('"GBP"', '"GBP", "CAD"'))
        self.assertEqual(
            self.command(launch, "run", "12.50", "--currency", "CAD"), "CA$12.50"
        )
        for case in ("Stall", "Berlin"):
            self.command(HUG, "test", "Tags/labels.py:price_label", "--example", case)

    @unittest.skipUnless(sys.platform == "linux", "Linux source bundle")
    def test_install_shipping_recover_and_reopen(self):
        self.command(
            HUG,
            "build",
            FIXTURE.with_name("app.py"),
            "--include",
            "file.py",
            "--include",
            "README.md",
            "--output",
            "shipping.hug",
        )
        info = json.loads(self.command(HUG, "install", "shipping.hug", "--inspect"))
        self.assertEqual(set(info["files"]), {"app.py", "file.py", "README.md"})
        self.command(HUG, "install", "shipping.hug", "--to", "Shipping")
        launcher = self.root / "Shipping/launch"
        for international, total in [(False, "12.5"), (True, "45.0")]:
            with self.web(launcher, "web", "--no-open") as host:
                self.assertIn("Packing guide", request(host, path="/packing")[2])
                status, cookie, page = request(host)
                self.assertEqual(status, 200)
                for weight in ("bad", "10"):
                    fields = dict(
                        re.findall(
                            r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page
                        )
                    )
                    fields["weight"] = weight
                    if international:
                        fields["international"] = "true"
                    status, _, page = request(host, fields, Cookie=cookie.split(";")[0])
                    if weight == "bad":
                        self.assertEqual(status, 400)
                        self.assertIn('aria-invalid="true"', page)
                    else:
                        self.assertEqual(status, 303)
                        result = request(host, Cookie=cookie.split(";")[0])[2]
                        self.assertIn(f"<pre>{total}</pre>", result)

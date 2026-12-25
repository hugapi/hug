"""Reopen saved pages and execute the reviewed edits in the installed worker."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_generated_actor import AUTH
from test_page_cases import section
from test_runtime import FIXTURE, request, server

GENERATOR = os.environ.get("HUG_INSERT_FIXTURE")

PUBLIC = """@hug.page("/shipping")
def quotes():
    return hug.column(
        hug.heading("Shipping desk"),
        hug.text("Rates per kilogram"),
    )
"""

GUARD = """@hug.page("/", provide={"_actor": identify})
def home(*, _actor):"""

APP = f"""import hug
from auth import identify


{PUBLIC}

{GUARD}
    return hug.column(
        hug.heading("My tasks"),
        hug.text("Only your own tasks appear here"),
    )
"""

TASKS = """from pathlib import Path

tasks = {"Ada": Path("ada.txt"), "Lin": Path("lin.txt")}


def save(text: str, *, _actor: str):
    if _actor != "Ada":
        raise PermissionError
    tasks[_actor].write_text(text)


def mine(*, _actor: str):
    with Path("reads").open("a") as log:
        print(_actor, file=log)
    path = tasks[_actor]
    return [{"text": path.read_text() if path.exists() else "Empty list"}]
"""


@unittest.skipUnless(
    GENERATOR, "Set HUG_INSERT_FIXTURE to the insert_fixture executable"
)
class GeneratedInsertTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        for name, source in {
            "app.py": APP,
            "auth.py": AUTH,
            "tasks.py": TASKS,
            "shipping.py": FIXTURE.read_text(encoding="utf-8"),
        }.items():
            (self.root / name).write_text(source, encoding="utf-8", newline="")

    def propose(self, mode, *, reject=False):
        def snapshot():
            return {file.name: file.read_bytes() for file in self.root.glob("*.py")}

        original = snapshot()
        result = subprocess.run(
            [Path(GENERATOR).resolve(), mode],
            cwd=self.root,
            input=json.dumps({key: value.decode() for key, value in original.items()}),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(snapshot(), original)
        if reject:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertTrue(result.stderr.startswith("Error:"), result.stderr)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        self.assertIn(GUARD, proposal["app.py"])
        self.app.write_bytes(proposal["app.py"].encode())

    def form(self, host, path="/", *, key=None, **headers):
        status, cookie, page = request(host, path=path, **headers)
        self.assertEqual(status, 200, page)
        form = section(page, "form", key) if key else page
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form)
        )
        self.assertIn("_hug_csrf", fields)
        self.assertNotIn('name="_actor"', page)
        return fields, headers | {"Cookie": cookie.split(";")[0]}, page

    def test_insert_public_shipping_calculator_beside_guarded_page(self):
        self.propose("shipping")
        self.assertTrue(self.app.read_text().endswith(APP[APP.index(GUARD) :]))
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            path = "/shipping"
            fields, headers, page = self.form(host, path)
            self.assertLess(page.index("Shipping desk"), page.index("<form"))
            self.assertLess(page.index("<form"), page.index("Rates per kilogram"))
            fields.update(weight="10", international="true")
            self.assertEqual(request(host, fields, path=path, **headers)[0], 303)
            self.assertIn("<pre>45.0</pre>", request(host, path=path, **headers)[2])

    def test_reopen_and_link_account_scoped_table_without_rekeying_form(self):
        self.propose("save")
        self.assertIn(PUBLIC, self.app.read_text())
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            fields, _, page = self.form(host, Authorization="test a")
            key = fields["_hug_form"]
            self.assertNotIn("data-hug-table=", page)

        self.propose("repeat", reject=True)
        self.propose("mine")
        self.assertIn(PUBLIC, self.app.read_text())
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host, path="/shipping")[0], 200)
            self.assertEqual(request(host)[0], 403)
            self.assertFalse((self.root / "reads").exists())
            fields, ada, page = self.form(host, Authorization="test a")
            self.assertEqual(fields["_hug_form"], key)
            self.assertIn(f'data-refresh-on="{key}"', page)
            self.assertIn("Empty list", page)
            partial = ada | {"X-Hug-Form": key}
            self.assertEqual(
                request(host, fields | {"text": "Send notes"}, **partial)[0], 303
            )
            status, _, result = request(host, **partial)
            self.assertEqual(status, 200)
            self.assertIn("Send notes", result)
            other, lin, page = self.form(host, Authorization="test b")
            self.assertNotIn("Send notes", page)
            self.assertIn("Empty list", page)
            self.assertEqual(request(host, other | {"text": "Denied"}, **lin)[0], 403)
            self.assertFalse((self.root / "lin.txt").exists())
            self.assertEqual((self.root / "ada.txt").read_text(), "Send notes")
            self.assertEqual(
                (self.root / "reads").read_text().splitlines(), ["Ada", "Ada", "Lin"]
            )

    def test_disconnect_before_removing_writer_and_reject_stale_submissions(self):
        # Leave another control in place so a fresh session can submit the
        # removed key. A stale cookie alone only exercises CSRF protection.
        source = APP.replace("import hug\n", "import hug\nfrom tasks import preview\n")
        source = source.replace(GUARD, GUARD + "\n    viewer = hug.form(preview)")
        source = source.replace('hug.heading("My tasks"),', "viewer,")
        self.app.write_text(source, newline="")
        with (self.root / "tasks.py").open("a") as file:
            file.write("\ndef preview(text: str): return text\n")

        self.propose("save")
        self.propose("mine")
        self.assertIn("Disconnect", self.propose("remove", reject=True))
        self.propose("disconnect")
        with server(self.root, "app.py", dev=True) as host:
            fields, headers, page = self.form(host, key="save", Authorization="test a")
            self.assertNotIn('data-refresh-on="save"', page)
            self.assertEqual(
                request(host, fields | {"text": "Original"}, **headers)[0], 303
            )
            stale, previous, page = self.form(host, key="save", Authorization="test a")
            self.assertIn("Original", page)

        self.propose("remove")
        self.assertIn(PUBLIC, self.app.read_text())
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            current, ada, page = self.form(host, key="preview", Authorization="test a")
            self.assertIn("Original", page)
            self.assertNotIn('data-hug-form="save"', page)
            stale["text"] = "Stale"
            self.assertEqual(request(host, stale, **previous)[0], 403)
            current["text"] = "Preview only"
            removed = current | {"_hug_form": stale["_hug_form"]}
            self.assertEqual(request(host, removed, **ada)[0], 409)
            self.assertEqual(request(host, current, **ada)[0], 303)
            self.assertEqual((self.root / "ada.txt").read_text(), "Original")
            _, _, page = self.form(host, key="preview", Authorization="test b")
            self.assertIn("Empty list", page)
            self.assertNotIn("Original", page)

    def test_decline_changed_provider_and_missing_success_binding(self):
        self.propose("mine", reject=True)
        self.app.write_text(APP.replace("identify", "alternate"))
        (self.root / "auth.py").write_text(
            AUTH + "\ndef alternate(request) -> str: return 'Lin'\n"
        )
        self.propose("save", reject=True)

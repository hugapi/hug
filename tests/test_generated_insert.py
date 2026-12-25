"""Reopen saved pages and execute the reviewed insertions in the installed worker."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_generated_actor import AUTH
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

    def insert(self, mode, *, reject=False):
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
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        self.assertIn(GUARD, proposal["app.py"])
        self.app.write_bytes(proposal["app.py"].encode())

    def form(self, host, path="/", **headers):
        status, cookie, page = request(host, path=path, **headers)
        self.assertEqual(status, 200, page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertIn("_hug_csrf", fields)
        self.assertNotIn('name="_actor"', page)
        return fields, headers | {"Cookie": cookie.split(";")[0]}, page

    def test_insert_public_shipping_calculator_beside_guarded_page(self):
        self.insert("shipping")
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
        self.insert("save")
        self.assertIn(PUBLIC, self.app.read_text())
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            fields, _, page = self.form(host, Authorization="test a")
            key = fields["_hug_form"]
            self.assertNotIn("data-hug-table=", page)

        self.insert("repeat", reject=True)
        self.insert("mine")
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

    def test_decline_changed_provider_and_missing_success_binding(self):
        self.insert("mine", reject=True)
        self.app.write_text(APP.replace("identify", "alternate"))
        (self.root / "auth.py").write_text(
            AUTH + "\ndef alternate(request) -> str: return 'Lin'\n"
        )
        self.insert("save", reject=True)

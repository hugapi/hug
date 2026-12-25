"""Compare the display helper tutorial with real generated code and live routes."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

GENERATOR = os.environ.get("HUG_SECTION_FIXTURE")
GUIDE = Path(__file__).resolve().parents[1] / "docs/section-insertion.md"
NOTE = "Orders placed on weekends ship Monday."
AUTH = """from pathlib import Path

Path("imported").touch()

def identify(request) -> str:
    Path("checked").touch()
    if request.authorization != "test member":
        raise PermissionError
    return "member"

def orders(*, _actor: str):
    with Path("reads").open("a") as log:
        print(_actor, file=log)
    return [{"text": "Member order"}]
"""


@unittest.skipUnless(GENERATOR, "Set HUG_SECTION_FIXTURE to section_fixture")
class GeneratedSections(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tutorial = (
            GUIDE.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        )
        self.original = self.tutorial.replace(
            'hug.heading("Checkout"), shipping_note()', 'hug.heading("Checkout")'
        )
        self.assertNotEqual(self.original, self.tutorial)

    def plan(
        self, files, mode="public", *, revision=None, operation=None, reject=False
    ):
        command = [Path(GENERATOR).resolve(), mode]
        if revision is not None:
            command.append(revision)
        if operation:
            command.append(operation)
        result = subprocess.run(
            command,
            input=json.dumps(files),
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(list(self.root.iterdir()), [])
        if reject:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal["files"]), {"app.py"})
        self.assertEqual(set(proposal["previews"]), {"home", "checkout"})
        for html in proposal["previews"].values():
            self.assertEqual(html.count('data-hug-section="shipping_note"'), 1)
            for forbidden in (
                "<script",
                "<form",
                "href=",
                "Member order",
                "test member",
            ):
                self.assertNotIn(forbidden, html)
        return proposal

    def test_tutorial_second_call_and_both_pages(self):
        draft = self.plan({"app.py": self.original})
        self.assertEqual(draft["files"]["app.py"], self.tutorial)
        (self.root / "app.py").write_text(draft["files"]["app.py"], encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            for path, name, title in [
                ("/", "home", "Store"),
                ("/checkout", "checkout", "Checkout"),
            ]:
                status, _, page = request(host, path=path)
                self.assertEqual(status, 200)
                for html in (page, draft["previews"][name]):
                    self.assertEqual(html.count(NOTE), 1)
                    self.assertIn(title, html)
                    self.assertIn("Shipping", html)

    def test_site_preview_does_not_run_guard_or_read_orders(self):
        source = (
            self.original.replace(
                "import hug",
                "import hug\nfrom auth import identify, orders\n"
                'hug.site(navigation=[("Home", "/"), ("Checkout", "/checkout")], accent="#245c90")',
            )
            .replace(
                '@hug.page("/checkout")\ndef checkout():',
                '@hug.page("/checkout", provide={"_actor": identify})\ndef checkout(*, _actor):',
            )
            .replace(
                'hug.heading("Checkout")',
                'hug.heading("Checkout"), hug.table(orders, columns=["text"])',
            )
        )
        files = {"app.py": source, "auth.py": AUTH}
        self.plan(files, reject=True)
        revision = "Friday & <Saturday>"
        escaped = "Friday &amp; &lt;Saturday&gt;"
        draft = self.plan(files, "guarded", revision=revision)
        review = "\n".join(draft["review"])
        self.assertIn("no provider", review)
        self.assertIn("auth.py / identify", review)
        expected = source.replace(
            'hug.heading("Checkout")', 'hug.heading("Checkout"), shipping_note()'
        ).replace(NOTE, revision)
        self.assertEqual(draft["files"]["app.py"], expected)
        for html in draft["previews"].values():
            self.assertIn("#245c90", html)
            self.assertIn(escaped, html)
        shared = self.plan(
            files | draft["files"], "guarded", revision="day", operation="parameterize"
        )
        self.assertEqual(shared["previews"], draft["previews"])
        review = "\n".join(shared["review"])
        self.assertIn("no provider", review)
        self.assertIn("auth.py / identify", review)
        expected = (
            expected.replace("def shipping_note():", "def shipping_note(*, day: str):")
            .replace(f'hug.text("{revision}")', "hug.text(day)")
            .replace("shipping_note()", f'shipping_note(day="{revision}")')
        )
        self.assertEqual(shared["files"]["app.py"], expected)
        changed = self.plan(
            files | shared["files"], "guarded", revision="Sunday", operation="edit-day"
        )
        self.assertEqual(
            changed["files"]["app.py"],
            expected.replace(
                f'day="{revision}"), hug.table', 'day="Sunday"), hug.table'
            ),
        )
        self.assertEqual(changed["previews"]["home"], shared["previews"]["home"])
        self.assertIn("Sunday", changed["previews"]["checkout"])
        self.assertNotIn(escaped, changed["previews"]["checkout"])
        for stage, proposal, checkout_note in [
            ("original", draft, escaped),
            ("parameterized", shared, escaped),
            ("checkout-only", changed, "Sunday"),
        ]:
            with self.subTest(stage=stage):
                root = self.root / stage
                root.mkdir()
                for name, text in (files | proposal["files"]).items():
                    (root / name).write_text(text, encoding="utf-8")
                self.check_store(root, escaped, checkout_note)

    def check_store(self, root, public_note, checkout_note):
        with server(root, "app.py", dev=True) as host:
            self.assertTrue((root / "imported").exists())
            status, _, home = request(host)
            self.assertEqual(status, 200)
            self.assertIn('href="/checkout"', home)
            self.assertEqual(home.count(public_note), 1)
            if public_note != checkout_note:
                self.assertNotIn(checkout_note, home)
            self.assertFalse((root / "checked").exists())
            status, _, denied = request(host, path="/checkout")
            self.assertEqual(status, 403)
            self.assertNotIn(public_note, denied)
            self.assertNotIn(checkout_note, denied)
            self.assertNotIn("Member order", denied)
            self.assertTrue((root / "checked").exists())
            self.assertFalse((root / "reads").exists())
            status, _, page = request(
                host, path="/checkout", Authorization="test member"
            )
            self.assertEqual(status, 200)
            self.assertEqual(page.count(checkout_note), 1)
            if public_note != checkout_note:
                self.assertNotIn(public_note, page)
            self.assertIn("#245c90", page)
            self.assertIn("Member order", page)
            self.assertEqual((root / "reads").read_text().splitlines(), ["member"])

    def test_guarded_argument_edit_keeps_the_public_call_and_definition(self):
        source = '''import hug
from auth import identify, orders


def shipping_note(*, day: str):
    """Internal note for the designer."""
    return hug.column(hug.heading("Shipping", level=2), hug.text(day))


@hug.page("/")
def home():
    return hug.column(hug.heading("Store"), shipping_note(day="Mon & <Tue>"))


@hug.page("/checkout", provide={"_actor": identify})
def checkout(*, _actor):
    return hug.column(hug.heading("Checkout"), hug.table(orders, columns=["text"]))
'''
        files = {"app.py": source, "auth.py": AUTH}
        initial, revised = "Wed & <Thu>", "Fri & <Sat>"
        self.plan(files, revision=initial, operation="insert-day", reject=True)
        inserted = self.plan(files, "guarded", revision=initial, operation="insert-day")
        expected = source.replace(
            'hug.heading("Checkout")',
            'hug.heading("Checkout"), shipping_note(day="Wed & <Thu>")',
        )
        self.assertEqual(inserted["files"]["app.py"], expected)
        self.assertIn("Wed &amp; &lt;Thu&gt;", inserted["previews"]["checkout"])
        reopened = files | inserted["files"]
        self.plan(reopened, revision=revised, operation="edit-day", reject=True)
        self.plan(
            reopened,
            "guarded",
            revision=initial,
            operation="edit-day",
            reject=True,
        )
        draft = self.plan(reopened, "guarded", revision=revised, operation="edit-day")
        self.assertEqual(draft["files"]["app.py"], expected.replace(initial, revised))
        self.assertEqual(draft["previews"]["home"], inserted["previews"]["home"])
        public = "Mon &amp; &lt;Tue&gt;"
        private = "Fri &amp; &lt;Sat&gt;"
        for name, text in (files | draft["files"]).items():
            (self.root / name).write_text(text, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            status, _, home = request(host)
            self.assertEqual(status, 200)
            self.assertFalse((self.root / "checked").exists())
            status, _, denied = request(host, path="/checkout")
            self.assertEqual(status, 403)
            self.assertNotIn(private, denied)
            self.assertFalse((self.root / "reads").exists())
            status, _, checkout = request(
                host, path="/checkout", Authorization="test member"
            )
            self.assertEqual(status, 200)
            self.assertIn("Member order", checkout)
            self.assertEqual((self.root / "reads").read_text().splitlines(), ["member"])
            for name, live, shown, hidden in [
                ("home", home, public, private),
                ("checkout", checkout, private, public),
            ]:
                for html in [live, draft["previews"][name]]:
                    self.assertEqual(html.count(shown), 1)
                    for forbidden in [
                        hidden,
                        "Wed &amp; &lt;Thu&gt;",
                        "Internal note for the designer.",
                        revised,
                    ]:
                        self.assertNotIn(forbidden, html)

    def test_same_length_edit_uses_the_current_snapshot_for_both_pages(self):
        self.plan({"app.py": self.original})
        current = self.original.replace("Monday", "Friday")
        self.assertEqual(len(current), len(self.original))
        revised = self.plan({"app.py": current})
        for html in revised["previews"].values():
            self.assertIn("Friday", html)
            self.assertNotIn("Monday", html)

    def test_imported_helpers_cannot_be_inserted_as_local_sections(self):
        helper, pages = self.original.split('@hug.page("/")', 1)
        source = 'import hug\nfrom notes import shipping_note\n@hug.page("/")' + pages
        self.plan({"app.py": source, "notes.py": helper}, reject=True)

    def test_shared_edit_rejects_an_unreviewed_import_elsewhere(self):
        files = {"app.py": self.original, "other.py": "from app import shipping_note\n"}
        self.plan(files)
        self.plan(files, revision="Changed for both pages", reject=True)

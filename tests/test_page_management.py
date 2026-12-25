"""Exercise proposal output verbatim on a protected, persistent board."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_runtime import FIXTURE, request, server

MANAGE = os.environ.get("HUG_MANAGE_FIXTURE")
MEMBER = {"Authorization": "test member"}
APP = """import hug
from board import create_post, recent_posts


def member(request):
    if request.authorization != "test member":
        raise PermissionError
    return "member"


@hug.page("/", provide={"_actor": member})
def compose(*, _actor):
    editor = hug.form(create_post, button="Publish 📦")
    return hug.column(
        editor,
        hug.table(recent_posts, columns=["text"], refresh_on=editor.success),
    )
"""


@unittest.skipUnless(MANAGE, "Set HUG_MANAGE_FIXTURE to the manage_fixture executable")
class PageManagement(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.files = {
            "app.py": APP.replace("\n", "\r\n"),
            "board.py": (FIXTURE.parents[1] / "board/board.py").read_text(
                encoding="utf-8"
            ),
        }
        for name, text in self.files.items():
            (self.root / name).write_bytes(text.encode())

    def propose(self, operation, *, refuses=False):
        before = {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        result = subprocess.run(
            [Path(MANAGE).resolve(), operation],
            cwd=self.root,
            input=json.dumps(self.files),
            encoding="utf-8",
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(
            before, {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        )
        if refuses:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        if operation == "references":
            return output
        self.assertEqual(set(output), {"app.py"})
        self.files.update(output)
        self.app.write_bytes(output["app.py"].encode())
        return output["app.py"]

    def publish(self, host):
        status, cookie, page = request(host, path="/copy", **MEMBER)
        self.assertEqual(status, 200)
        form = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertEqual(form["_hug_form"], "create_post")
        form.update(email="member@example.org", text="Shared note")
        headers = {"Cookie": cookie.split(";")[0]}
        self.assertEqual(request(host, form, path="/copy", **headers)[0], 403)
        self.assertFalse((self.root / "board.sqlite3").exists())
        self.assertEqual(request(host, form, path="/copy", **headers, **MEMBER)[0], 303)

    def test_guard_and_data_survive_duplicate_rename_and_remove(self):
        self.propose("remove", refuses=True)
        copy = self.propose("copy")
        self.assertEqual(copy.count('provide={"_actor": member}'), 2)
        self.assertNotIn("\n", copy.replace("\r\n", ""))
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            self.assertEqual(request(host, path="/copy")[0], 403)
            self.publish(host)
            page = request(host, **MEMBER)[2]
            self.assertEqual(page.count("Shared note"), 1)
            self.assertNotIn("member@example.org", page)
        renamed = self.propose("rename")
        self.assertEqual(renamed, copy.replace("def second(", "def alternate("))
        self.propose("remove")
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host, **MEMBER)[0], 404)
            self.assertEqual(request(host, path="/copy")[0], 403)
            status, _, page = request(host, path="/copy", **MEMBER)
            self.assertEqual(status, 200)
            self.assertEqual(page.count("Shared note"), 1)
            self.assertNotIn("member@example.org", page)

    def test_open_reference_in_exact_buffer_and_refuse_unsafe_edits(self):
        self.propose("copy")
        client = "# 📦\r\nfrom app import ｓecond\r\n"
        self.files["client.py"] = client
        (ref,) = self.propose("references")
        self.assertEqual((ref["path"], ref["line"]), ("client.py", 2))
        span = ref["span"]
        self.assertEqual(
            client.encode()[span["start"] : span["end"]].decode(), "ｓecond"
        )
        self.assertIn("client.py:2", self.propose("rename", refuses=True))
        self.files["index.html"] = '<a href="/">Notes</a>'
        self.assertIn("index.html:1", self.propose("remove", refuses=True))

    def test_repeated_action_has_separate_feedback_and_refresh_links(self):
        # Independent, disposable public board.
        self.files["app.py"] = "import hug\n"
        self.app.write_text(self.files["app.py"], encoding="utf-8")
        generated = self.propose("repeated")
        self.assertEqual(generated.count("key="), 2)
        path = "/repeated"
        with server(self.root, "app.py", dev=True) as host:
            status, cookie, html = request(host, path=path)
            self.assertEqual(status, 200)
            self.assertEqual(
                re.findall(r'name="_hug_form" value="([^"]+)"', html),
                ["upper", "lower"],
            )
            csrf = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            headers = {"Cookie": cookie.split(";")[0]}
            for key in ("upper", "lower"):
                form = {
                    "_hug_form": key,
                    "_hug_csrf": csrf,
                    "email": f"{key}@example.org",
                    "text": f"Note from {key}",
                }
                self.assertEqual(
                    request(host, form, path=path, **headers, **{"X-Hug-Form": key})[0],
                    303,
                )
            for key, other in [("lower", "upper"), ("upper", "lower")]:
                status, _, reply = request(
                    host, path=path, **headers, **{"X-Hug-Form": key}
                )
                self.assertEqual(status, 200)
                self.assertIn(f'data-hug-form="{key}"', reply)
                self.assertNotIn(f'data-hug-form="{other}"', reply)
                self.assertIn("Saved.", reply)
                self.assertIn(f'value="{key}@example.org"', reply)
                self.assertNotIn(f"{other}@example.org", reply)
                self.assertEqual(
                    'data-hug-table="recent_posts"' in reply, key == "upper"
                )
            _, _, table = request(
                host, path=path, **headers, **{"X-Hug-Table": "recent_posts"}
            )
            for key in ("upper", "lower"):
                self.assertEqual(table.count(f"Note from {key}"), 1)
            self.assertNotIn("@example.org", table)

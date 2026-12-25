"""Exercise removal through the installed editor. Only launch exact trusted fixtures."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, IMPORTS, LINE, PAGE, PROVIDER, SCOPED
from test_runtime import EXAMPLES, HUG, RUNTIME, SUFFIX, api, request, server

WORKER = Path(RUNTIME).with_name("hug" + SUFFIX)
BOARD = (EXAMPLES / "board/board.py").read_bytes().replace(b"\r\n", b"\n")
DETACHED = BOARD.replace(b"            refresh_on=composer.success,\n", b"")
READ_ONLY = DETACHED.replace(
    DETACHED[
        DETACHED.index(b"    composer =") : DETACHED.index(b"    return hug.column(")
    ],
    b"",
).replace(b"        composer,\n", b"")
TITLE_ONLY = READ_ONLY.partition(b"        hug.table(")[0] + b"    )\n"
PROTECTED = (
    b"# The writer and reader live in a shared module.\nimport hug\n"
    + IMPORTS
    + PAGE.replace(b'columns=["count"]', b'columns=["text"]').replace(
        b"        last,\n", b'        hug.row(hug.text("Other actions"), last),\n'
    )
)
SINGLE = PROTECTED.replace(
    b'    last = hug.form(save, key="last", button="Save below")\n', b""
).replace(b", last)", b")")


def remove(*path):
    return {"kind": "remove_component", "path": list(path)}


class RemoveRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Remove control "))
        )
        self.app = self.root / "app.py"

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def draft(self, url, operation):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
        revision = api(url, "open", target=target)["revision"]
        return {"target": target, "revision": revision, "operation": operation}

    def refuse(self, url, operation):
        before = self.files()
        error = api(
            url, "manage", mode="review", status=409, **self.draft(url, operation)
        )
        self.assertEqual(self.files(), before)
        return error

    def change(self, url, operation, expected):
        before = self.files()
        draft = self.draft(url, operation)
        review = api(url, "manage", mode="review", **draft)
        if operation["kind"] == "remove_component":
            self.assertIn("does not revoke access", "\n".join(review["review"]))
            self.assertNotIn("canary", json.dumps(review))
        save = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", status=409, acknowledged=False, **save)
        self.assertEqual(self.files(), before)
        result = api(url, "manage", acknowledged=True, **save)
        self.assertEqual(self.files(), before | {"app.py": expected})
        self.assertEqual(result["target"], draft["target"])
        opened = api(url, "open", target=result["target"])
        self.assertEqual(opened["page"], review["page"])
        self.assertEqual(opened["html"], review["html"])
        return result

    def reverse(self, url, saved, expected):
        before = self.files()
        token = saved["reverse"]
        review = api(url, "reverse", token=token)
        self.assertEqual(review["redo"], saved["redo"])
        self.assertTrue(review["diff"])
        params = {"token": token, "digest": review["digest"]}
        api(url, "reverse", status=409, acknowledged=False, **params)
        self.assertEqual(self.files(), before)
        change = api(url, "reverse", acknowledged=True, **params)
        self.assertEqual(self.files(), before | {"app.py": expected})
        self.assertEqual(change["target"], saved["target"])
        self.assertNotEqual(change["redo"], saved["redo"])
        api(url, "reverse", status=409, **params, acknowledged=True)
        return change

    def submit(self, url, headers, values, status=303):
        page, cookie = request(url, headers=headers)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        headers = headers | {
            "Cookie": cookie.split(";")[0],
            "Content-Type": "application/x-www-form-urlencoded",
        }
        request(url, "/", urlencode(fields | values), headers, status)
        return fields["_hug_form"]

    def test_disconnect_board_remove_composer_and_table_without_touching_records(self):
        self.app.write_bytes(BOARD)
        self.assertEqual(self.files(), {"app.py": BOARD})
        with server(self.root, WORKER, "dev", "app.py", python=RUNTIME) as url:
            key = self.submit(
                url, {}, {"email": "reader@example.org", "text": "Doors at six"}
            )
            self.assertEqual(key, "create_post")
        db = self.root / "board.sqlite3"
        records = db.read_bytes()
        with self.editor() as url:
            for index in (1, 2):
                self.assertIn("Disconnect", self.refuse(url, remove(index)))
            self.change(
                url, {"kind": "connect", "path": [2], "binding": None}, DETACHED
            )
            removed = self.change(url, remove(1), READ_ONLY)
            restored = self.reverse(url, removed, DETACHED)
            self.reverse(url, restored, READ_ONLY)
        self.assertEqual(db.read_bytes(), records)
        self.assertEqual(self.app.read_bytes(), READ_ONLY)
        with server(self.root, WORKER, "dev", "app.py", python=RUNTIME) as url:
            html = request(url)[0]
            self.assertNotIn("<form", html)
            self.assertIn("Doors at six", html)
            self.assertNotIn("reader@example.org", html)
            self.assertIn('data-seconds="30"', html)
        with self.editor() as url:
            self.change(url, remove(1), TITLE_ONLY)
            self.refuse(url, remove(0))
        self.assertEqual(db.read_bytes(), records)

    def protected(self):
        self.app.write_bytes(PROTECTED)
        (self.root / "auth.py").write_bytes(AUTH)
        (self.root / "tasks.py").write_bytes(SCOPED)

    def test_nested_repeated_action_keeps_guard_and_first_event(self):
        self.protected()
        with self.editor() as url:
            for op in (remove(), remove(0), remove(1), remove(2), remove(2, 4)):
                self.refuse(url, op)
            removed = self.change(url, remove(2, 1), SINGLE)
            restored = self.reverse(url, removed, PROTECTED)
            final = self.reverse(url, restored, SINGLE)
            page = api(url, "open", target=final["target"])
            self.assertEqual(page["actor"], dict(PROVIDER, line=LINE))
            self.assertEqual(
                [c["target"] for c in page["controls"]], ["save", "summary"]
            )
            self.assertTrue(all(c["receives_actor"] for c in page["controls"]))
        self.assertEqual(
            self.files(), {"app.py": SINGLE, "auth.py": AUTH, "tasks.py": SCOPED}
        )
        with server(self.root, WORKER, "dev", "app.py", python=RUNTIME) as url:
            request(url, status=403)
            self.assertFalse((self.root / "read").exists())
            ada = {"Authorization": "test moderator"}
            # The remaining form gives us a valid token. An old key still cannot dispatch.
            self.submit(
                url, ada, {"_hug_form": "last", "text": "Old placement"}, status=409
            )
            self.assertFalse((self.root / "entries").exists())
            key = self.submit(url, ada, {"text": "Print cards"})
            self.assertEqual(key, "first")
            page = request(url, headers=ada)[0]
            self.assertIn('data-refresh-on="first"', page)
            self.assertNotIn("Save below", page)
            self.assertIn("Print cards", page)
            self.assertNotIn(
                "Print cards", request(url, headers={"Authorization": "test writer"})[0]
            )

    def test_refuse_attached_comments_keep_other_text_and_line_endings(self):
        source = b"""import hug

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Old title"),
        hug.text("Old dates"),
        hug.text("Contact the office"),  # Keep this instruction.
    )
""".replace(b"\n", b"\r\n")
        self.app.write_bytes(source)
        with self.editor() as url:
            self.assertIn("comments", self.refuse(url, remove(2)))
            first = source.replace(b'        hug.heading("Old title"),\r\n', b"")
            self.change(url, remove(0), first)
            final = first.replace(b'        hug.text("Old dates"),\r\n', b"")
            self.change(url, remove(0), final)
            self.refuse(url, remove(0))
        self.assertEqual(self.files(), {"app.py": final})

    def test_keep_the_form_if_the_table_invalidates_or_the_assignment_has_a_comment(
        self,
    ):
        invalidating = BOARD.replace(b"refresh_on=", b"invalidate_on=")
        annotated = DETACHED.replace(
            b"    composer =", b"    # Reopen after the holidays.\n    composer ="
        )
        self.app.write_bytes(invalidating)
        with self.editor() as url:
            for index in (1, 2):
                self.assertIn("Disconnect", self.refuse(url, remove(index)))
            self.app.write_bytes(annotated)
            self.assertIn("comments", self.refuse(url, remove(1)))
        self.assertEqual(self.files(), {"app.py": annotated})

    def test_recheck_changed_source_and_provider_before_removal(self):
        self.protected()
        with self.editor() as url:
            for path in (self.app, self.root / "auth.py"):
                draft = self.draft(url, remove(2, 1))
                review = api(url, "manage", mode="review", **draft)
                path.write_bytes(path.read_bytes() + b"\n# Work in progress.\n")
                before = self.files()
                api(
                    url,
                    "manage",
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                    status=409,
                    **draft,
                )
                self.assertEqual(self.files(), before)
            (self.root / "auth.py").write_bytes(
                AUTH.replace(b"identify(request)", b"identify(account)")
            )
            self.refuse(url, remove(2, 1))


if __name__ == "__main__":
    unittest.main()

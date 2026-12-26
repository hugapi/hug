"""Move a linked form and reader while preserving the saved access provider."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER, SCOPED
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

APP = b"""import hug
from auth import identify
from tasks import save, summary

hug.site(navigation=[("My notes", "/")], accent="#245c90")


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    # Only this placement triggers a table refresh.
    first = hug.form(save, key="first", button="Save and refresh")
    last = hug.form(save, key="last", button="Save only")
    feed = hug.table(summary, columns=["text"], page_size=5, refresh_on=first.success)
    return hug.column(
        hug.heading("My notebook"),
        hug.row(first, hug.text("Write a note for yourself.")),
        hug.column(hug.heading("Recent notes", level=2), feed, last),
    )
""".replace(b"\n", b"\r\n")
FORM_MOVED = APP.replace(b"row(first, ", b"row(").replace(
    b"feed, last)", b"feed, first, last)"
)
BOTH_MOVED = FORM_MOVED.replace(b", feed, first", b", first").replace(
    b'yourself."))', b'yourself."), feed)'
)
FORM = {"kind": "move_component", "path": [1, 0], "parent": [2], "index": 2}
TABLE = {"kind": "move_component", "path": [2, 1], "parent": [1], "index": 1}


class MoveRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Move reader "))
        )
        self.app = self.root / "app.py"
        self.app.write_bytes(APP)
        (self.root / "auth.py").write_bytes(AUTH)
        (self.root / "tasks.py").write_bytes(SCOPED)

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

    def move(self, url, operation, expected):
        before = self.files()
        draft = self.draft(url, operation)
        review = api(url, "manage", mode="review", **draft)
        self.assertNotIn("canary", json.dumps(review))
        self.assertNotIn("<form", review["html"])
        self.assertIn("keyboard", "\n".join(review["review"]))
        self.assertNotIn("@hug.page", review["diff"])
        save = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", **save, status=409, acknowledged=False)
        self.assertEqual(self.files(), before)
        saved = api(url, "manage", **save, acknowledged=True)
        api(url, "manage", **save, status=409, acknowledged=True)
        self.assertEqual(self.files(), before | {"app.py": expected})
        opened = api(url, "open", target=saved["target"])
        self.assertEqual(opened["page"], review["page"])
        self.assertEqual(opened["html"], review["html"])
        return saved, opened

    def reverse(self, url, saved, expected):
        token = saved["reverse"]
        review = api(url, "reverse", token=token)
        self.assertEqual(saved["redo"], review["redo"])
        params = {"token": token, "digest": review["digest"]}
        current = api(url, "reverse", **params, acknowledged=True)
        api(url, "reverse", **params, acknowledged=True, status=409)
        self.assertEqual(self.app.read_bytes(), expected)
        return current

    def test_move_both_ends_of_a_connection_keep_keys_refresh_and_account(self):
        with self.editor() as url:
            first, opened = self.move(url, FORM, FORM_MOVED)
            self.assertEqual(
                [c["node"] for c in opened["controls"]], [[2, 1], [2, 2], [2, 3]]
            )
            undone = self.reverse(url, first, APP)
            redone = self.reverse(url, undone, FORM_MOVED)
            _, opened = self.move(url, TABLE, BOTH_MOVED)
            api(url, "reverse", token=redone["reverse"], status=409)
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
            self.assertEqual(
                [c["node"] for c in opened["controls"]], [[1, 1], [2, 1], [2, 2]]
            )
            self.assertEqual(
                [c["target"] for c in opened["controls"]], ["summary", "save", "save"]
            )
            self.assertTrue(all(c["receives_actor"] for c in opened["controls"]))
            self.assertIn("#245c90", opened["html"])
            self.assertNotIn("<a ", opened["html"])
        self.assertEqual(
            self.files(), {"app.py": BOTH_MOVED, "auth.py": AUTH, "tasks.py": SCOPED}
        )
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            request(url, status=403)
            self.assertFalse((self.root / "read").exists())
            ada = {
                "Authorization": "test moderator",
                "Content-Type": "application/x-www-form-urlencoded",
            }
            html, cookie = request(url, headers=ada)
            self.assertIn('data-refresh-on="first"', html)
            self.assertLess(html.index("Recent notes"), html.index("Save and refresh"))
            self.assertEqual(
                re.findall(r'name="_hug_form" value="([^"]+)"', html), ["first", "last"]
            )
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            for key, note in (("last", "Left margin"), ("first", "Right margin")):
                headers = ada | {"Cookie": cookie.split(";")[0], "X-Hug-Form": key}
                body = urlencode({"_hug_csrf": token, "_hug_form": key, "text": note})
                request(url, "/", body, headers, 303)
                partial = request(url, headers=headers)[0]
                self.assertIn(f'data-hug-form="{key}"', partial)
                self.assertEqual('data-hug-table="summary"' in partial, key == "first")
            table = {"X-Hug-Table": "summary"}
            own = request(url, headers=table | ada)[0]
            other = request(url, headers=table | {"Authorization": "test writer"})[0]
            for note in ("Left margin", "Right margin"):
                self.assertIn(note, own)
                self.assertNotIn(note, other)
            (self.root / "revoked-Ada").touch()
            request(url, headers=table | ada, status=403)

    def test_changed_source_or_provider_blocks_both_move_and_pending_undo(self):
        with self.editor() as url:
            draft = self.draft(url, FORM)
            review = api(url, "manage", mode="review", **draft)
            auth = self.root / "auth.py"
            auth.write_bytes(AUTH.replace(b"test writer", b"test member"))
            before = self.files()
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                status=409,
                acknowledged=True,
                **draft,
            )
            self.assertEqual(self.files(), before)
            auth.write_bytes(AUTH)
            saved, _ = self.move(url, FORM, FORM_MOVED)
            token = saved["reverse"]
            for path in (self.app, auth, self.root / "tasks.py"):
                with self.subTest(module=path.name):
                    review = api(url, "reverse", token=token)
                    original = path.read_bytes()
                    path.write_bytes(original + b"\n# Edited elsewhere.\n")
                    before = self.files()
                    api(
                        url,
                        "reverse",
                        token=token,
                        digest=review["digest"],
                        acknowledged=True,
                        status=409,
                    )
                    api(url, "reverse", token=token, status=409)
                    self.assertEqual(self.files(), before)
                    path.write_bytes(original)

    def test_no_op_empty_group_ambiguous_comment_or_key_boundary_stops_the_move(self):
        with self.editor() as url:
            for operation in (
                dict(FORM, parent=[1], index=1),
                dict(FORM, path=[1], parent=[1]),
                dict(FORM, parent=[2], index=8),
                dict(FORM, path=[0], parent=[1, 0]),
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    **self.draft(url, operation),
                )
            for source in (
                APP.replace(b'first, hug.text("Write a note for yourself.")', b"first"),
                APP.replace(b'yourself."))', b'yourself."), key="left")'),
                APP.replace(b"row(first, ", b"row(first, # attached\r\n            "),
                APP.replace(b'hug.heading("My notebook")', b"custom_title()"),
                APP.replace(b"identify}", b"unknown}"),
            ):
                self.assertNotEqual(source, APP)
                self.app.write_bytes(source)
                before = self.files()
                api(url, "manage", mode="review", status=409, **self.draft(url, FORM))
                self.assertEqual(self.files(), before)

    def test_public_group_moves_as_a_unit_using_original_destination_indices(self):
        source = """import hug


@hug.page("/")
def home():
    return hug.column(
        hug.row(
            hug.text("Café"),  # Keep these words together.
            hug.text("10:00"),
        ),
        hug.column(
            hug.text("Saturday"),
        ),
    )
""".encode()
        self.app.write_bytes(source)
        group = source[
            source.index(b"        hug.row(") : source.index(b"        hug.column(")
        ]
        indented = b"".join(b"    " + line for line in group.splitlines(keepends=True))
        expected = source.replace(group, b"").replace(
            b"        ),\n", indented + b"        ),\n"
        )
        with self.editor() as url:
            saved, _ = self.move(
                url, dict(FORM, path=[0], parent=[1], index=1), expected
            )
            self.reverse(url, saved, source)


if __name__ == "__main__":
    unittest.main()

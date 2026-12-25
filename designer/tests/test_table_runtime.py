"""Review changes to one saved projection, then use the installed Hug-only worker."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER
from test_layout_runtime import BOARD
from test_repeat_runtime import APP, TASKS
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

# The guarded reader scopes its rows and returns a private value as well.
NOTES = TASKS.replace(b'{"text": text,', b'{"text": text, "length": len(text),')
GUARDED = (
    APP.replace(b'columns=["text"]', b'key="notes", columns=["text", "length"]')
    .replace(
        b"refresh_on=editor.success", b"refresh_on=editor.success, refresh_every=30"
    )
    .replace(b"\n", b"\r\n")
)
EDIT = {
    "kind": "set_table_options",
    "path": [1, 1],
    "columns": ["length", "text"],
    "page_size": 2,
    "refresh_every": 15,
}
CHANGED = (
    GUARDED.replace(b'["text", "length"]', b'["length", "text"]')
    .replace(b"page_size=1,", b"page_size=2,")
    .replace(b"refresh_every=30", b"refresh_every=15")
)
MANUAL = {
    "kind": "set_table_options",
    "path": [2],
    "columns": ["text", "created"],
    "page_size": 10,
    "refresh_every": None,
}


MANUAL_PAGE = (
    BOARD.replace(b'["created", "text"]', b'["text", "created"]')
    .replace(b"page_size=20,", b"page_size=10,")
    .replace(
        b"            refresh_every=30," + (b"\r\n" if b"\r\n" in BOARD else b"\n"), b""
    )
)


LIBRARY = b"""from typing import Literal
import hug

def books(*, category: Literal["all", "fiction", "history"] = "all"):
    rows = [{"title": "Frankenstein", "kind": "fiction"}, {"title": "Histories", "kind": "history"}]
    return [row for row in rows if category in ("all", row["kind"])]
"""
SHELVES = (
    LIBRARY
    + b"""
@hug.page("/")
def home():
    return hug.column(
        hug.table(books, key="left", columns=["title"]),
        hug.table(books, key="right", columns=["title"], filters=["category"]),
    )
"""
)
FILTER = {"kind": "set_table_filters", "path": [0], "filters": ["category"]}


class TableOptions(unittest.TestCase):
    def test_visitor_filter_review_independent_links_and_removal(self):
        with self.editor(SHELVES, False) as url:
            before = self.files()
            for bad in (["cursor"], ["_actor"], ["category", "category"], ["missing"]):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    **self.draft(url, FILTER | {"filters": bad}),
                )
            self.assertEqual(self.files(), before)
            _, opened, review = self.save(url, FILTER)
            self.assertIn("Visitors", str(review["review"]))
            self.assertEqual(
                opened["available_filters"]["0.0"],
                [
                    {
                        "name": "category",
                        "choices": ["all", "fiction", "history"],
                        "selected": 0,
                    }
                ],
            )
            self.assertEqual(self.app.read_bytes().count(b"filters="), 2)
            worker = Path(RUNTIME).with_name("hug" + SUFFIX)
            with server(self.root, worker, "dev", "app.py", python=RUNTIME) as live:
                body, _ = request(
                    live, "/?filter.left.category=fiction&filter.right.category=history"
                )
                self.assertEqual(body.count("Frankenstein"), 1)
                self.assertEqual(body.count("Histories"), 1)
                self.assertLess(body.index("Frankenstein"), body.index("Histories"))
            self.save(url, FILTER | {"filters": []})
            self.assertEqual(self.app.read_bytes(), SHELVES)

    def test_guarded_filters_bind_review_and_undo_to_provider(self):
        operation = FILTER | {"path": [1, 1]}
        tasks = b"from typing import Literal\n" + NOTES.replace(
            b"*, _actor: str):",
            b'*, _actor: str, category: Literal["all", "fiction"] = "all"):',
        )
        with self.editor() as url:
            (self.root / "tasks.py").write_bytes(tasks)
            draft = self.draft(url, operation)
            review = api(url, "manage", mode="review", **draft)
            self.assertIn("identify", str(review["review"]))
            auth = self.root / "auth.py"
            auth.write_bytes(AUTH + b"\n# new policy\n")
            api(
                url,
                "manage",
                mode="save",
                **draft,
                digest=review["digest"],
                acknowledged=True,
                status=409,
            )
            self.assertEqual(self.app.read_bytes(), GUARDED)
            auth.write_bytes(AUTH)
            saved, opened, _ = self.save(url, operation)
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
            updated = self.app.read_bytes()
            self.assertIn(b"refresh_on=editor.success", updated)
            self.assertIn(b"filters=", updated)
            for after in (GUARDED, updated):
                token = saved["reverse"]
                plan = api(url, "reverse", token=token)
                saved = api(
                    url,
                    "reverse",
                    token=token,
                    digest=plan["digest"],
                    acknowledged=True,
                )
                self.assertEqual(self.app.read_bytes(), after)
            auth.write_bytes(AUTH + b"\n# new policy\n")
            api(url, "reverse", token=saved["reverse"], status=409)
            self.assertEqual(self.app.read_bytes(), updated)
            self.assertFalse((self.root / "read").exists())

    def test_filtered_creation_and_attach_match_review(self):
        table = {
            "kind": "table",
            "target": {"path": "catalog.py", "name": "books"},
            "columns": ["title"],
            "page_size": 20,
            "refresh_on": None,
            "refresh_every": None,
        }
        intent = {
            "kind": "create_page",
            "path": "app.py",
            "name": "library",
            "route": "/books",
            "root": {
                "kind": "column",
                "children": [{"kind": "heading", "text": "Books", "level": 1}, table],
            },
        }
        (self.root / "catalog.py").write_bytes(LIBRARY)
        chosen = {"path": [1], "names": ["category"]}
        draft = {"intent": intent, "filters": [chosen]}
        with server(
            self.root, HUG, "design", ".", "--no-open", python=sys.executable
        ) as url:
            api(
                url,
                "create",
                mode="review",
                intent=intent,
                filters=[chosen, chosen],
                status=409,
            )
            review = api(url, "create", mode="review", **draft)
            self.assertFalse(self.app.exists())
            self.assertIn("filters=", review["diff"])
            self.assertIn("Visitors", str(review["review"]))
            api(
                url,
                "create",
                mode="save",
                intent=intent,
                digest=review["digest"],
                acknowledged=True,
                status=409,
            )
            api(
                url,
                "create",
                mode="save",
                **draft,
                digest=review["digest"],
                acknowledged=True,
            )
            self.assertIn(b"filters=", self.app.read_bytes())
        self.app.unlink()
        with self.editor(
            b'import hug\n@hug.page("/")\ndef home(): return hug.heading("Home")\n',
            False,
        ) as url:
            self.save(url, {"kind": "attach", **draft})
            self.assertIn(b"filters=", self.app.read_bytes())

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Table options "))
        )
        self.app = self.root / "app.py"

    def editor(self, source=GUARDED, guard=True):
        self.app.write_bytes(source)
        if guard:
            (self.root / "auth.py").write_bytes(AUTH)
            (self.root / "tasks.py").write_bytes(NOTES)
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def draft(self, url, operation=EDIT):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
        opened = api(url, "open", target=target)
        return {
            "target": target,
            "revision": opened["revision"],
            "operation": operation,
        }

    def save(self, url, operation):
        before = self.files()
        draft = self.draft(url, operation)
        review = api(url, "manage", mode="review", **draft)
        self.assertNotIn("<form", review["html"])
        self.assertNotIn("private-canary", json.dumps(review))
        save = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", **save, acknowledged=False, status=409)
        self.assertEqual(self.files(), before)
        result = api(url, "manage", **save, acknowledged=True)
        api(url, "manage", **save, acknowledged=True, status=409)
        opened = api(url, "open", target=result["target"])
        self.assertEqual(opened["page"], review["page"])
        self.assertEqual(opened["html"], review["html"])
        return result, opened, review

    def test_guarded_order_size_and_poll_preserve_authority_and_feedback(self):
        with self.editor() as url:
            saved, opened, review = self.save(url, EDIT)
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
            self.assertIn("identify", "\n".join(review["review"]))
            self.assertNotIn("@hug.page", review["diff"])
            expected = {"app.py": CHANGED, "auth.py": AUTH, "tasks.py": NOTES}
            self.assertEqual(self.files(), expected)
            for after in (GUARDED, CHANGED):
                token = saved["reverse"]
                plan = api(url, "reverse", token=token)
                saved = api(
                    url,
                    "reverse",
                    token=token,
                    digest=plan["digest"],
                    acknowledged=True,
                )
                self.assertEqual(self.files(), expected | {"app.py": after})
                api(url, "reverse", token=token, status=409)

        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            request(url, status=403)
            self.assertFalse((self.root / "read").exists())
            headers = {
                "Authorization": "test writer",
                "Content-Type": "application/x-www-form-urlencoded",
            }
            page, cookie = request(url, headers=headers)
            self.assertIn('data-seconds="15"', page)
            self.assertIn('data-hug-table="notes"', page)
            self.assertLess(page.index(">Length</th>"), page.index(">Text</th>"))
            self.assertIn("Lin note 1", page)
            self.assertNotIn("Lin note 2", page)
            self.assertNotIn("private-canary", page)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            headers["Cookie"] = cookie.split(";")[0]
            body = {"_hug_form": "save", "_hug_csrf": token, "text": "My new note"}
            request(url, "/", urlencode(body | {"_actor": "Ada"}), headers, 400)
            self.assertFalse((self.root / "written").exists())
            request(url, "/", urlencode(body), headers, 303)
            response = request(url, headers=headers | {"X-Hug-Form": "save"})[0]
            self.assertIn('data-refresh-on="save"', response)
            self.assertIn("My new note", response)
            read = headers | {"X-Hug-Table": "notes"}
            other = request(url, headers=read | {"Authorization": "test moderator"})[0]
            self.assertIn("Ada note 1", other)
            self.assertNotIn("My new note", other)
            self.assertNotIn("private-canary", other)
            (self.root / "revoked-Lin").touch()
            request(url, headers=read, status=403)

    def test_disable_polling_without_dropping_form_success_then_enable_again(self):
        with self.editor(BOARD, False) as url:
            _, opened, _ = self.save(url, MANUAL)
            table = opened["page"]["root"]["children"][2]
            self.assertEqual(table["fields"], ["text", "created"])
            self.assertEqual(table["properties"]["page_size"]["value"], "10")
            self.assertEqual(
                table["properties"]["refresh_on"]["value"], "composer.success"
            )
            self.assertNotIn("refresh_every", table["properties"])
            self.assertEqual(self.app.read_bytes(), MANUAL_PAGE)
            _, opened, _ = self.save(url, MANUAL | {"refresh_every": 15})
            updated = opened["page"]["root"]["children"][2]
            self.assertEqual(updated["properties"]["refresh_every"]["value"], "15")
            self.assertEqual(
                updated["properties"]["refresh_on"]["value"], "composer.success"
            )
            self.assertEqual(set(self.files()), {"app.py"})

    def test_comment_positions_and_neighboring_projection_survive(self):
        original = b"""import hug

def recent():
    return []

@hug.page("/")
def home():
    return hug.row(
        hug.table(
            recent,
            key="left",
            columns=(
                'created',  # first public field
                "text",
            ),
        ),
        hug.table(recent, key="right", columns=["created", "text"]),
    )
"""
        with self.editor(original, False) as url:
            self.save(url, MANUAL | {"path": [0], "page_size": 20})
        expected = original.replace(b"'created'", b'"text"', 1).replace(
            b'                "text",\n', b"                'created',\n"
        )
        self.assertEqual(self.files(), {"app.py": expected})

    def test_unverified_access_provider_blocks_review(self):
        with self.editor() as url:
            (self.root / "auth.py").write_bytes(
                AUTH.replace(b"identify(request)", b"identify(user)")
            )
            before = self.files()
            api(url, "manage", mode="review", status=409, **self.draft(url))
            self.assertEqual(self.files(), before)

    def test_decline_new_columns_private_fields_and_invalid_options(self):
        with self.editor() as url:
            before = self.files()
            for change in (
                {"columns": ["text", "length"], "page_size": 1, "refresh_every": 30},
                {"columns": []},
                {"columns": ["text"]},
                {"columns": ["text", "length", "score"]},
                {"columns": ["length", "length"]},
                {"columns": ["_owner", "text"]},
                {"path": [1, 0]},
                {"path": [999]},
                {"page_size": 0},
                {"page_size": 101},
                {"refresh_every": 0},
            ):
                with self.subTest(change=change):
                    api(
                        url,
                        "manage",
                        mode="review",
                        status=409,
                        **self.draft(url, EDIT | change),
                    )
            self.assertEqual(self.files(), before)

    def test_stale_provider_reader_and_reviewed_options_do_not_overwrite(self):
        with self.editor() as url:
            draft = self.draft(url)
            review = api(url, "manage", mode="review", **draft)
            save = dict(draft, mode="save", acknowledged=True, digest=review["digest"])
            api(
                url,
                "manage",
                **(save | {"operation": EDIT | {"page_size": 3}}),
                status=409,
            )
            for name in ("auth.py", "tasks.py", "app.py"):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n# updated in another editor\n")
                before = self.files()
                api(url, "manage", **save, status=409)
                self.assertEqual(self.files(), before)
                path.write_bytes(original)
            saved, _, _ = self.save(url, EDIT)
            (self.root / "auth.py").write_bytes(
                AUTH.replace(b"test writer", b"staff writer")
            )
            before = self.files()
            api(url, "reverse", token=saved["reverse"], status=409)
            self.assertEqual(self.files(), before)

    def test_keep_invalidation_separate_from_success_refresh(self):
        before = GUARDED.replace(b"refresh_on=", b"invalidate_on=")
        with self.editor(before) as url:
            self.save(url, EDIT)
        self.assertEqual(
            self.files(),
            {
                "app.py": CHANGED.replace(b"refresh_on=", b"invalidate_on="),
                "auth.py": AUTH,
                "tasks.py": NOTES,
            },
        )


if __name__ == "__main__":
    unittest.main()

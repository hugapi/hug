"""Direct API checks for a shared inventory table that needs an account."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH
from test_runtime import HUG, Project, api, server

STOCK = b"""from pathlib import Path
from typing import Literal

Path("imported-stock").touch()

def list_items(*, _actor, category: Literal["All", "Books"] = "All", cursor=None, limit=10):
    Path("read").touch()
    raise AssertionError("private-row-marker")
"""
APP = """import hug
from auth import identify
from stockroom import list_items


def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(list_items, key="stock", columns=["area, zone", "category"], filters=["category"]),
    )


@hug.page("/")
def home():
    return hug.column(hug.heading("Library"))


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.row(
        hug.column(hug.text("Café"), key="desk"),  # keep this comment
        hug.column(hug.table(list_items, key="stock", columns=["category"]), key="lobby"),
    )
""".replace("\n", "\r\n").encode()
PLACED = APP.replace(b', key="desk"', b', inventory(title="Returns"), key="desk"')
INSERT = {
    "kind": "insert_section",
    "section": "inventory",
    "parent": [0],
    "index": 1,
    "arguments": {"title": "Returns"},
}
EDIT = {
    "kind": "set_section_argument",
    "path": [0, 1],
    "parameter": "title",
    "value": "Repairs",
}


def save(url, selected, op, review, *, status=200):
    api(
        url,
        "manage",
        status=status,
        mode="save",
        operation=op,
        acknowledged=True,
        digest=review["digest"],
        **selected,
    )


class TableScope(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(APP)
        (self.project / "auth.py").write_bytes(AUTH)
        self.stock = self.project / "stockroom.py"
        self.stock.write_bytes(STOCK)

    def editor(self, scope="."):
        return server(
            self.project, HUG, "design", scope, "--no-open", python=sys.executable
        )

    def check(self, source, stock=STOCK):
        self.assertEqual(
            {
                p.name: p.read_bytes() if p.is_file() else None
                for p in self.project.iterdir()
            },
            {"file.py": source, "auth.py": AUTH, "stockroom.py": stock},
        )

    def select(self, url, name="desk"):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == name]
        page = api(url, "open", target=target)
        self.assertNotIn("canary", json.dumps(page))
        self.assertNotIn("private-row-marker", json.dumps(page))
        return page, {"target": target, "revision": page["revision"]}

    def test_public_page_cannot_activate_the_reader(self):
        with self.editor() as url:
            guarded, desk = self.select(url)
            [helper] = [s for s in guarded["sections"] if s["name"] == "inventory"]
            self.assertEqual(helper["reader"]["target"], "list_items")
            self.assertTrue(helper["reader"]["receives_actor"])
            reviewed = api(url, "manage", mode="review", operation=INSERT, **desk)
            public, home = self.select(url, "home")
            self.assertNotIn(
                "inventory", [s["name"] for s in public.get("sections", [])]
            )
            # Use an actual gap in the public page, so a bad path cannot mask a failure.
            op = dict(INSERT, parent=[])
            for mode in ("preview", "review"):
                api(url, "manage", status=409, mode=mode, operation=op, **home)
            save(url, home, op, reviewed, status=409)
            self.check(APP)

            # The same gap accepts a helper backed by an account-independent reader.
            shared = STOCK.replace(b"_actor, ", b"")
            self.stock.write_bytes(shared)
            _, home = self.select(url, "home")
            review = api(url, "manage", mode="review", operation=op, **home)
            self.assertIn("reader receives no account", " ".join(review["review"]))
            self.check(APP, shared)

    def test_page_only_launch_cannot_activate_or_retitle_a_hidden_helper(self):
        for source, op in ((APP, INSERT), (PLACED, EDIT)):
            self.source.write_bytes(source)
            with self.subTest(operation=op), self.editor("file.py") as full:
                _, desk = self.select(full)
                planned = api(full, "manage", mode="review", operation=op, **desk)
                with self.editor("file.py:desk") as narrow:
                    page, selected = self.select(narrow)
                    self.assertFalse(page.get("sections"))
                    api(
                        narrow,
                        "manage",
                        status=409,
                        mode="review",
                        operation=op,
                        **selected,
                    )
                    save(narrow, selected, op, planned, status=409)
                self.check(source)

    def test_named_group_scopes_keys_and_title_changes_only_the_call(self):
        with self.editor() as url:
            # lobby.stock already exists. desk.stock is a distinct key.
            collision = dict(INSERT, parent=[1])
            _, desk = self.select(url)
            api(url, "manage", status=409, mode="review", operation=collision, **desk)
            self.check(APP)
            # Renaming only the existing key makes that exact gap available.
            other = APP.replace(
                b'key="stock", columns=["category"]',
                b'key="books", columns=["category"]',
            )
            self.source.write_bytes(other)
            _, desk = self.select(url)
            planned = api(url, "manage", mode="review", operation=collision, **desk)
            self.assertIn("lobby.stock", " ".join(planned["review"]))
            self.check(other)
            self.source.write_bytes(APP)
            for op, expected in (
                (INSERT, PLACED),
                (EDIT, PLACED.replace(b'"Returns"', b'"Repairs"')),
            ):
                _, selected = self.select(url)
                reviewed = api(url, "manage", mode="review", operation=op, **selected)
                facts = " ".join(reviewed["review"])
                for field in (
                    "desk.stock",
                    "auth.py",
                    "identify",
                    "_actor",
                    "stockroom.py",
                    "list_items",
                    '["area, zone","category"]',
                    'category = "All"',
                ):
                    self.assertIn(field, facts)
                self.assertNotIn("lobby.stock", facts)
                self.assertNotIn("private-row-marker", json.dumps(reviewed))
                self.assertEqual(reviewed["html"].count("No live rows."), 2)
                save(url, selected, op, reviewed)
                self.check(expected)

    def test_wrong_operation_argument_and_path_cannot_modify_the_definition(self):
        self.source.write_bytes(PLACED)
        with self.editor() as url:
            _, selected = self.select(url)
            for op in (
                dict(EDIT, path=[0, 0]),  # unrelated sibling
                dict(EDIT, path=[0, 1, 1]),  # reader inside the definition
                dict(EDIT, parameter="category"),
                dict(EDIT, value=" "),
                dict(INSERT, parent=[], index=2),  # duplicate helper
                {
                    "kind": "set_section_text",
                    "section": "inventory",
                    "path": [0],
                    "value": "Other",
                },
                {"kind": "set_table_filters", "path": [0, 1, 1], "filters": []},
                {"kind": "copy_component", "path": [0], "parent": [], "index": 2},
            ):
                with self.subTest(op=op):
                    api(
                        url,
                        "manage",
                        status=409,
                        mode="review",
                        operation=op,
                        **selected,
                    )
                    self.check(PLACED)
            reviewed = api(url, "manage", mode="review", operation=EDIT, **selected)
            changed = STOCK.replace(b"_actor,", b"_actor, district,")
            self.stock.write_bytes(changed)
            save(url, selected, EDIT, reviewed, status=409)
            self.check(PLACED, changed)


if __name__ == "__main__":
    unittest.main()

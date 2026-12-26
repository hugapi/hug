"""From selected library functions to independent forms and an explicit table."""

import json
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import EXAMPLES, HUG, RUNTIME, SUFFIX, api, request, server

EXAMPLE = Path(__file__).resolve().parents[1] / "research/acceptance/library.py"
LIBRARY = EXAMPLE.read_bytes().partition(b"@hug.page(")[0].rstrip() + b"\n"
SHELF = {"path": "library.py", "name": "shelf"}
TABLE = {
    "kind": "table",
    "target": SHELF,
    "columns": ["tool", "status"],
    "page_size": 3,
    "refresh_on": "lend_form",
}
DESK = b"""import hug
from library import lend, receive, shelf


@hug.page("/")
def desk():
    lend_form = hug.form(lend)
    receive_form = hug.form(receive)
    return hug.column(
        hug.heading("Desk"),
        hug.heading("Lend", level=2),
        lend_form,
        hug.heading("Receive", level=2),
        receive_form,
        hug.table(
            shelf,
            columns=["tool", "status"],
            page_size=3,
            refresh_on=lend_form.success,
        ),
    )
"""


class SuggestRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Tool desk "))
        )
        self.source = self.root / "library.py"
        self.source.write_bytes(LIBRARY)

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def suggest(self, url, *names, file="library.py", status=200):
        functions = api(url, "project")["targets"]
        catalog = {t["name"]: i for i, t in enumerate(functions) if t["file"] == file}
        self.assertNotIn("_ledger", catalog)
        ids = [catalog[name] for name in names]
        return api(
            url,
            "suggest",
            path="app.py",
            name="desk",
            route="/",
            targets=ids,
            status=status,
        )

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def test_selection_order_explanations_and_private_values(self):
        guarded = b'open("imported","w").close()\n' + LIBRARY
        self.source.write_bytes(guarded)
        with self.editor() as url:
            only = self.suggest(url, "shelf")
            self.assertIsNone(only["intent"])
            self.assertEqual(only["deferred"], [SHELF])
            names = ("receive", "shelf", "lend")
            batch = self.suggest(url, *names)
            self.assertEqual(batch, self.suggest(url, *names))
            self.assertEqual(batch["deferred"], [SHELF])
            candidates = {c["name"]: c for c in batch["suggestions"]["candidates"]}
            self.assertEqual(set(candidates), set(names))
            self.assertEqual(candidates["shelf"]["kind"], "review")
            for name in ("lend", "receive"):
                candidate = candidates[name]
                self.assertEqual(candidate["kind"], "form")
                controls = candidate["controls"]
                self.assertEqual(
                    [(c["name"], c["control"]) for c in controls],
                    [("tool", "select"), ("slip", "number")],
                )
                self.assertTrue(all(c["required"] and c["reason"] for c in controls))
            self.assertIn("No access provider", "\n".join(batch["review"]))
            for value in (
                "Bike pump",
                "loans.sqlite3",
                "INSERT INTO",
                "_ledger",
                "refresh_on",
            ):
                self.assertNotIn(value, json.dumps(batch))
            draft = batch["intent"]
            children = draft["root"]["children"]
            self.assertEqual(
                [c["binding"] for c in children if c["kind"] == "form"],
                ["receive_form", "lend_form"],
            )
            review = api(url, "create", mode="review", intent=draft)
            self.assertNotIn("shelf", review["diff"])
            self.assertNotIn("hug.table", review["diff"])
            self.assertNotIn("<form", review["html"])
        self.assertEqual(self.files(), {"library.py": guarded})

    def test_relationship_suggestion_never_adds_a_reader_or_event(self):
        board = (EXAMPLES / "board/board.py").read_bytes()
        (self.root / "board.py").write_bytes(board)
        with self.editor() as url:
            batch = self.suggest(
                url, "create_post", "recent_posts", "home", file="board.py"
            )
            [hint] = batch["suggestions"]["relationships"]
            self.assertCountEqual(hint["members"], ["create_post", "recent_posts"])
            self.assertTrue(hint["reason"])
            self.assertEqual(
                [t["name"] for t in batch["deferred"]], ["recent_posts", "home"]
            )
            intent = batch["intent"]
            self.assertNotIn("recent_posts", json.dumps(intent))
            self.assertNotIn("refresh_on", json.dumps(intent))
            self.assertNotIn("lend", json.dumps(batch))
        self.assertEqual(self.files(), {"board.py": board, "library.py": LIBRARY})

    def test_no_silent_reselection_and_no_save_on_stale_review(self):
        original = (
            LIBRARY
            + b'\ndef close(tool: str, *, _actor: str): raise ValueError("private-canary")\n'
        )
        self.source.write_bytes(original)
        with self.editor() as url:
            for names in ((), ("lend", "lend"), ("close",)):
                error = self.suggest(url, *names, status=409)
                self.assertNotIn("canary", error)
            draft = self.suggest(url, "lend", "receive")["intent"]
            review = api(url, "create", mode="review", intent=draft)
            changed = original + b"\n# New library rule\n"
            self.source.write_bytes(changed)
            api(
                url,
                "create",
                mode="save",
                intent=draft,
                digest=review["digest"],
                acknowledged=True,
                status=409,
            )
            self.assertEqual(self.files(), {"library.py": changed})
            renamed = changed.replace(b"def receive(", b"def return_tool(")
            self.source.write_bytes(renamed)
            self.suggest(url, "lend", "receive", status=409)
        self.assertEqual(self.files(), {"library.py": renamed})

    def test_add_table_by_choice_then_lend_and_return_in_separate_sessions(self):
        with self.editor() as url:
            batch = self.suggest(url, "lend", "receive", "shelf")
            self.assertEqual(batch["deferred"], [SHELF])
            intent = deepcopy(batch["intent"])
            intent["root"]["children"].append(TABLE)
            review = api(url, "create", mode="review", intent=intent)
            notes = "\n".join(review["review"])
            self.assertIn("Refresh shelf when lend_form succeeds", notes)
            self.assertIn('["tool", "status"]', notes)
            self.assertEqual(self.files(), {"library.py": LIBRARY})
            save = {"mode": "save", "digest": review["digest"], "acknowledged": True}
            api(url, "create", intent=batch["intent"], status=409, **save)
            saved = api(url, "create", intent=intent, **save)
            opened = api(url, "open", target=saved["target"])
            self.assertEqual(opened["page"], review["page"])
            self.assertEqual(
                opened["page"]["root"]["children"][-1]["fields"], ["tool", "status"]
            )
        self.assertEqual(self.files(), {"library.py": LIBRARY, "app.py": DESK})
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            lend = self.desk(url, "lend")
            receive = self.desk(url, "receive")
            lend("bad", 400)
            lent = lend(101)
            self.assertIn('data-hug-table="shelf"', lent)
            self.assertIn("On loan", lent)
            receive(102, 403)
            self.assertEqual(self.records(), [(101, "Bike pump", 0)])
            table = request(url, headers={"X-Hug-Table": "shelf"})[0]
            self.assertEqual(table.count("On loan"), 1)
            self.assertNotIn("101", table)
            returned = receive(101)
            self.assertNotIn('data-hug-table="shelf"', returned)
            self.assertEqual(self.records(), [(101, "Bike pump", 1)])
            self.assertEqual(request(url)[0].count("Available"), 3)

    def records(self):
        with closing(sqlite3.connect(self.root / "loans.sqlite3")) as db:
            return db.execute("SELECT slip, tool, returned FROM loans").fetchall()

    def desk(self, url, key):
        html, cookie = request(url)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        self.assertEqual(
            re.findall(r'name="_hug_form" value="([^"]+)"', html), ["lend", "receive"]
        )
        self.assertEqual(html.count('value="Bike pump"'), 2)
        self.assertIn('data-refresh-on="lend"', html)
        headers = {
            "Cookie": cookie.split(";")[0],
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Hug-Form": key,
        }

        def submit(slip, status=303):
            data = {
                "_hug_csrf": token,
                "_hug_form": key,
                "tool": "Bike pump",
                "slip": slip,
            }
            request(url, "/", urlencode(data), headers, status)
            if status == 303:
                return request(url, headers=headers)[0]

        return submit


if __name__ == "__main__":
    unittest.main()

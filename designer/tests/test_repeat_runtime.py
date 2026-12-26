"""Repeat, rename and move a linked row, then exercise it with Hug alone."""

import json
import re
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

TASKS = b"""from pathlib import Path

import hug


_notes = {owner: [f"{owner} note {i}" for i in range(4)] for owner in ("Ada", "Lin")}


def save(text: str, *, _actor: str) -> str:
    if text == "publish" and _actor != "Ada":
        raise PermissionError
    Path("written").touch()
    _notes[_actor].insert(0, text)
    return f"Saved for {_actor}"


def recent(cursor: str | None = None, limit: int = 1, *, _actor: str):
    offset = int(cursor or 0)
    Path("read").write_text(_actor, encoding="utf-8")
    notes = _notes[_actor]
    end = offset + limit
    rows = [{"text": text, "_owner": "private-canary"} for text in notes[offset:end]]
    return hug.Page(rows, next_cursor=str(end) if end < len(notes) else None)
"""
ROW = b"""        hug.row(
            editor,
            hug.table(recent, columns=["text"], page_size=1, refresh_on=editor.success),
        ),
"""
APP = (
    b"""import hug
from auth import identify
from tasks import save, recent


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save)  # Keep this name for the original event.
    return hug.column(
        hug.heading("My notes"),
"""
    + ROW
    + b"    )\n"
)
ORIGINAL = ROW.replace(b"editor.success)", b'editor.success, key="recent")')
COPY = b"""        hug.row(
            quick,
            hug.table(
                recent,
                key="recent_1",
                columns=["text"],
                page_size=1,
                refresh_on=quick.success,
            ),
        ),
"""
PINNED = APP.replace(b"hug.form(save)", b'hug.form(save, key="save")').replace(
    ROW, ORIGINAL
)
REPEATED = PINNED.replace(
    b"    return hug.column(",
    b'    quick = hug.form(save, key="quick")\n    return hug.column(',
).replace(ORIGINAL, COPY + ORIGINAL)
RENAMED = REPEATED.replace(b'key="quick"', b'key="bottom"').replace(
    b'key="recent_1"', b'key="history"'
)
MOVED = RENAMED.replace(
    COPY.replace(b"recent_1", b"history") + ORIGINAL,
    ORIGINAL + COPY.replace(b"recent_1", b"history"),
)
WITH_QUICK = (
    APP.replace(b"hug.form(save)", b'hug.form(save, key="save")')
    .replace(
        b"    return hug.column(",
        b'    quick = hug.form(save, key="quick", button="Quick save")\n    return hug.column(',
    )
    .replace(ROW, b"        quick,\n" + ROW)
)
TWO_TABLES = WITH_QUICK.replace(
    ROW,
    b"""        hug.table(
            recent,
            key="recent_1",
            columns=["text"],
            page_size=1,
            refresh_on=quick.success,
        ),
"""
    + ORIGINAL,
)
REPEAT = {
    "kind": "insert",
    "repeat": True,
    "parent": [],
    "index": 1,
    "component": {
        "kind": "row",
        "children": [
            {
                "kind": "form",
                "target": {"path": "tasks.py", "name": "save"},
                "binding": "quick",
                "clear_on_success": [],
            },
            {
                "kind": "table",
                "target": {"path": "tasks.py", "name": "recent"},
                "columns": ["text"],
                "page_size": 1,
                "refresh_on": "quick",
            },
        ],
    },
}


def identity(path, key):
    return {"kind": "set_component_key", "path": path, "key": key}


class RepeatRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Repeat row "))
        )
        for name, source in {"auth.py": AUTH, "tasks.py": TASKS, "app.py": APP}.items():
            (self.root / name).write_bytes(source)

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def draft(self, url, operation):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
        revision = api(url, "open", target=target)["revision"]
        return {"target": target, "revision": revision, "operation": operation}

    def change(self, url, operation, expected, *warnings):
        original = self.files()
        draft = self.draft(url, operation)
        review = api(url, "manage", mode="review", **draft)
        for warning in warnings:
            self.assertIn(warning, "\n".join(review["review"]))
        self.assertNotIn("canary", json.dumps(review))
        self.assertNotIn("<form", review["html"])
        self.assertEqual(review["actor"], dict(PROVIDER, line=LINE))
        save = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", status=409, acknowledged=False, **save)
        self.assertEqual(self.files(), original)
        saved = api(url, "manage", acknowledged=True, **save)
        self.assertEqual(self.files(), original | {"app.py": expected})
        page = api(url, "open", target=saved["target"])
        self.assertEqual(page["page"], review["page"])
        self.assertEqual(page["actor"], review["actor"])
        return saved

    def verify_copy(self, url):
        return self.change(
            url,
            REPEAT,
            REPEATED,
            "existing form identity save",
            "existing table identity recent",
            "auth.identify",
            "PermissionError",
            "Pass the verified account to tasks.save",
            "public inputs [text]",
            "Pass the verified account to tasks.recent",
            'columns ["text"]',
            "independently",
            "when quick succeeds",
        )

    def test_add_one_form_and_table_at_a_time_then_change_the_reader_key(self):
        form, table = REPEAT["component"]["children"]
        with self.editor() as url:
            self.change(
                url,
                dict(REPEAT, component=dict(form, button="Quick save")),
                WITH_QUICK,
                "existing form identity save",
                "public inputs [text]",
            )
            self.change(
                url,
                dict(REPEAT, index=2, component=table),
                TWO_TABLES,
                "existing table identity recent",
                "when quick succeeds",
            )
            expected = TWO_TABLES.replace(b'key="recent_1"', b'key="history"')
            self.change(
                url,
                identity([2], "history"),
                expected,
                "cursor.recent_1",
                "cursor.history",
            )

    def test_repeat_rename_then_move_a_whole_group(self):
        with self.editor() as url:
            saved = self.verify_copy(url)
            for expected in (APP, REPEATED):
                token = saved["reverse"]
                review = api(url, "reverse", token=token)
                saved = api(
                    url,
                    "reverse",
                    token=token,
                    digest=review["digest"],
                    acknowledged=True,
                )
                self.assertEqual((self.root / "app.py").read_bytes(), expected)
        with self.editor() as url:
            self.change(
                url,
                identity([1, 0], "bottom"),
                REPEATED.replace(b'key="quick"', b'key="bottom"'),
                "quick to bottom",
                "Reload open forms",
                "access rules",
            )
            self.change(
                url,
                identity([1, 1], "history"),
                RENAMED,
                "cursor.recent_1",
                "cursor.history",
            )
            saved = self.change(
                url,
                {"kind": "move_component", "path": [1], "parent": [], "index": 3},
                MOVED,
                "keyboard",
            )
            page = api(url, "open", target=saved["target"])
            self.assertTrue(all(c["receives_actor"] for c in page["controls"]))
            _, top, bottom = page["page"]["root"]["children"]
            for group, keys, event in (
                (top, ["save", "recent"], "editor.success"),
                (bottom, ["bottom", "history"], "quick.success"),
            ):
                properties = [child["properties"] for child in group["children"]]
                self.assertEqual([p["key"]["value"] for p in properties], keys)
                self.assertEqual(properties[1]["refresh_on"]["value"], event)
        self.assertEqual(
            self.files(), {"app.py": MOVED, "tasks.py": TASKS, "auth.py": AUTH}
        )
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            self.submissions(url)

    def submissions(self, url):
        request(url, status=403)
        self.assertFalse((self.root / "read").exists())
        headers = {
            "Authorization": "test writer",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        page, cookie = request(url, headers=headers)
        self.assertNotIn("private-canary", page)
        self.assertNotIn('name="_actor"', page)
        self.assertEqual(
            re.findall(r'name="_hug_form" value="([^"]+)"', page), ["save", "bottom"]
        )
        headers["Cookie"] = cookie.split(";")[0]
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]

        def submit(key, text, status):
            post = urlencode({"_hug_csrf": token, "_hug_form": key, "text": text})
            request(url, "/", post, headers, status)

        request(url, "/?cursor.recent_1=1", headers=headers, status=400)
        request(url, headers=headers | {"X-Hug-Table": "recent_1"}, status=404)
        submit("quick", "Old form", 409)
        submit("bottom", "publish", 403)
        self.assertFalse((self.root / "written").exists())
        for form, reader in (("save", "recent"), ("bottom", "history")):
            submit(form, "From " + form, 303)
            fragment = request(url, headers=headers | {"X-Hug-Form": form})[0]
            self.assertIn("Saved for Lin", fragment)
            self.assertIn("From " + form, fragment)
            self.assertEqual(
                re.findall(r'data-hug-table="([^"]+)"', fragment), [reader]
            )
            self.assertIn(f'data-refresh-on="{form}"', fragment)
        # Each reader has its own URL cursor but both read the same account's records.
        for reader, expected in (("recent", "From save"), ("history", "From bottom")):
            table = headers | {"X-Hug-Table": reader}
            rows = request(url, "/?cursor.recent=1", headers=table)[0]
            self.assertIn(expected, rows)
            self.assertNotIn("private-canary", rows)
            other = request(url, headers=table | {"Authorization": "test moderator"})[0]
            self.assertIn("Ada note 0", other)
            self.assertNotIn("From ", other)
        (self.root / "revoked-Lin").touch()
        request(url, headers=headers | {"X-Hug-Table": "history"}, status=403)

    def test_repetition_is_explicit_and_cannot_change_the_action_or_public_columns(
        self,
    ):
        with self.editor() as url:
            original = self.files()
            api(
                url,
                "manage",
                mode="review",
                status=409,
                **self.draft(url, dict(REPEAT, repeat=False)),
            )
            for index, override in (
                (0, {"binding": "editor"}),
                (1, {"columns": ["_owner"]}),
                (1, {"refresh_on": "missing"}),
                (0, {"target": {"path": "auth.py", "name": "save"}}),
            ):
                bad = deepcopy(REPEAT)
                bad["component"]["children"][index].update(override)
                api(url, "manage", mode="review", status=409, **self.draft(url, bad))
            self.assertEqual(self.files(), original)
            self.verify_copy(url)
            before = self.files()
            for key in ("", "quick", "save", "recent_1", "bad.key", "two words"):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    **self.draft(url, identity([1, 0], key)),
                )
            self.assertEqual(self.files(), before)

    def test_explicit_default_keys_keep_the_original_handler_and_success_event(self):
        with self.editor() as url:
            self.change(
                url,
                identity([1, 0], "save"),
                APP.replace(b"hug.form(save)", b'hug.form(save, key="save")'),
                "Pin the current form identity save",
            )
            self.change(
                url,
                identity([1, 1], "recent"),
                PINNED,
                "Pin the current table identity recent",
            )
            self.change(url, dict(REPEAT, repeat=False), REPEATED, "independently")

    def test_recheck_the_provider_before_copy_rename_and_undo(self):
        with self.editor() as url:
            for operation in (REPEAT, identity([1, 0], "new")):
                draft = self.draft(url, operation)
                review = api(url, "manage", mode="review", **draft)
                path = self.root / "auth.py"
                path.write_bytes(AUTH.replace(b"test writer", b"test editor"))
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
                path.write_bytes(AUTH)
            result = self.verify_copy(url)
            token = result["reverse"]
            review = api(url, "reverse", token=token)
            (self.root / "tasks.py").write_bytes(TASKS + b"\n# External change\n")
            before = self.files()
            api(
                url,
                "reverse",
                token=token,
                digest=review["digest"],
                acknowledged=True,
                status=409,
            )
            self.assertEqual(before, self.files())


if __name__ == "__main__":
    unittest.main()

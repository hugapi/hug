"""Guarded display editing on the installed pair and independent Hug-only requests."""

import difflib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, IMPORTS, LINE, PAGE, PROVIDER, SCOPED
from test_layout_runtime import changed_lines
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

# Two placements use the same writer. Only the upper form refreshes the table.
APP = (
    (b"import hug\n" + IMPORTS + PAGE)
    .replace(b'columns=["count"]', b'columns=["text"]')
    .replace(
        b"        first,\n",
        b"""        hug.heading("Tasks", level=2),  # Page title
        hug.row(hug.text("Notes"), first),
""",
    )
    .replace(b"\n", b"\r\n")
)
EDITS = [
    {"op": "text", "path": [0], "value": "My tasks"},
    {"op": "level", "path": [0], "value": 1},
    {"op": "text", "path": [1, 0], "value": "Only your notes appear here."},
    {"op": "button", "path": [3], "value": "Save another"},
]
SAVED = (
    APP.replace(b'"Tasks", level=2', b'"My tasks", level=1')
    .replace(b'"Notes"', b'"Only your notes appear here."')
    .replace(b'"Save below"', b'"Save another"')
)


class GuardedDisplayRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Guarded display "))
        )
        self.original = {"app.py": APP, "auth.py": AUTH, "tasks.py": SCOPED}
        for name, content in self.original.items():
            (self.root / name).write_bytes(content)

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def check_files(self, changed=None):
        # Includes import, read and write markers. None may exist before a trusted run.
        actual = {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }
        self.assertEqual(actual, self.original | (changed or {}))

    def open(self, url):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
        opened = api(url, "open", target=target)
        draft = {"target": target, "revision": opened["revision"], "edits": EDITS}
        if opened.get("actor"):
            draft["actor"] = {k: opened["actor"][k] for k in ("path", "name")}
        return opened, draft

    def test_review_exact_display_changes_then_run_the_protected_page(self):
        with self.editor() as url:
            opened, draft = self.open(url)
            self.assertTrue(opened["readonly"])
            self.assertIs(opened["edit_display"], True)
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
            controls = opened["controls"]
            self.assertEqual([c["node"] for c in controls], [[1, 1], [2], [3]])
            self.assertTrue(all(c["receives_actor"] for c in controls))
            preview = api(url, "layout", mode="preview", **draft)
            review = api(url, "layout", mode="review", **draft)
            self.assertEqual(preview["html"], review["html"])
            self.assertEqual(preview["page"], review["page"])
            for phrase in (
                "My tasks",
                "Only your notes appear here.",
                "Save above",
                "Save another",
            ):
                self.assertIn(phrase, preview["html"])
            for absent in ("canary", "<form", "<script"):
                self.assertNotIn(absent, json.dumps(review))
            expected = "\n".join(
                difflib.unified_diff(
                    APP.decode().splitlines(), SAVED.decode().splitlines(), n=0
                )
            )
            self.assertEqual(changed_lines(review["diff"]), changed_lines(expected))
            self.check_files()
            saved = api(url, "layout", mode="save", digest=review["digest"], **draft)
            self.assertNotEqual(saved["revision"], opened["revision"])
            self.assertEqual(saved["page"], review["page"])
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
        with self.editor() as url:
            reopened, _ = self.open(url)
            for key in ("page", "revision", "html"):
                self.assertEqual(reopened[key], saved[key])
            for key in ("actor", "controls", "edit_display", "readonly"):
                self.assertEqual(reopened[key], opened[key])
        self.check_files({"app.py": SAVED})

        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            request(url, status=403)
            self.assertFalse((self.root / "read").exists())
            headers = {
                "Authorization": "test writer",
                "Content-Type": "application/x-www-form-urlencoded",
            }
            page, cookie = request(url, headers=headers)
            self.assertIn("<h1>My tasks</h1>", page)
            self.assertIn("Only your notes appear here.", page)
            self.assertIn(">Save another</button>", page)
            self.assertIn('data-refresh-on="first"', page)
            self.assertNotIn('name="_actor"', page)
            headers["Cookie"] = cookie.split(";")[0]
            fields = {
                "_hug_form": "last",
                "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            }
            request(url, "/", urlencode(fields | {"text": "publish"}), headers, 403)
            self.assertFalse((self.root / "entries").exists())
            request(url, "/", urlencode(fields | {"text": "New signs"}), headers, 303)
            self.assertIn("New signs", request(url, headers=headers)[0])
            self.assertNotIn(
                "New signs",
                request(url, headers={"Authorization": "test moderator"})[0],
            )
            (self.root / "revoked-Lin").touch()
            request(url, headers=headers, status=403)

    def test_review_tracks_provider_and_controls_even_with_an_identical_page_diff(self):
        with self.editor() as url:
            for name, old, new in (
                ("auth.py", b"test writer", b"test member"),
                ("tasks.py", b"publish", b"publish now"),
                ("tasks.py", b"text in rows if owner", b"text in list(rows) if owner"),
            ):
                with self.subTest(module=name, token=old):
                    _, draft = self.open(url)
                    review = api(url, "layout", mode="review", **draft)
                    content = self.original[name].replace(old, new)
                    self.assertNotEqual(content, self.original[name])
                    (self.root / name).write_bytes(content)
                    _, current = self.open(url)
                    self.assertNotEqual(current["revision"], draft["revision"])
                    updated = api(url, "layout", mode="review", **current)
                    self.assertEqual(updated["diff"], review["diff"])
                    self.assertNotEqual(updated["digest"], review["digest"])
                    for replay in (draft, current):
                        api(
                            url,
                            "layout",
                            mode="save",
                            digest=review["digest"],
                            status=409,
                            **replay,
                        )
                    self.check_files({name: content})
                    (self.root / name).write_bytes(self.original[name])

    def test_reopen_exposes_changed_authority_even_when_the_reader_looks_identical(
        self,
    ):
        # A concurrent change makes every row visible to every admitted user.
        shared = (
            SCOPED.replace(b"def summary(*, _actor: str):", b"def summary():")
            .replace(b"write_text(_actor,", b'write_text("shared",')
            .replace(b" if owner == _actor", b"")
        )
        with self.editor() as url:
            before, draft = self.open(url)
            review = api(url, "layout", mode="review", **draft)
            (self.root / "tasks.py").write_bytes(shared)
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
            after, _ = self.open(url)
            self.assertEqual(before["html"], after["html"])
            self.assertEqual(
                [c["receives_actor"] for c in after["controls"]], [True, False, True]
            )
            self.check_files({"tasks.py": shared})

    def test_refuse_wrong_actor_structural_edits_and_unreviewed_captions(self):
        with self.editor() as url:
            _, draft = self.open(url)
            approved = api(url, "layout", mode="review", **draft)["digest"]
            for actor in (
                None,
                dict(PROVIDER, path="tasks.py"),
                dict(PROVIDER, name="untyped"),
            ):
                with self.subTest(actor=actor):
                    wrong = draft | {"actor": actor}
                    api(url, "layout", mode="review", status=409, **wrong)
                    api(
                        url, "layout", mode="save", digest=approved, status=409, **wrong
                    )
            for edit in (
                {"op": "move", "path": [0], "to": 1},
                {"op": "insert", "path": [], "at": 0, "kind": "text", "value": "Intro"},
                {"op": "remove", "path": [0]},
                {"op": "wrap", "path": [0], "kind": "column"},
                {"op": "duplicate", "path": [0]},
                {"op": "button", "path": [2], "value": "Table"},
            ):
                with self.subTest(edit=edit):
                    wrong = draft | {"edits": EDITS + [edit]}
                    api(url, "layout", mode="preview", status=409, **wrong)
                    api(url, "layout", mode="review", status=409, **wrong)
            changed = draft | {"edits": [*EDITS[:-1], dict(EDITS[-1], path=[1, 1])]}
            api(url, "layout", mode="save", digest=approved, status=409, **changed)
            self.check_files()

    def test_unresolved_control_provider_or_dynamic_body_blocks_display_editing(self):
        for file, content in (
            (
                "auth.py",
                AUTH
                + b"\ndef identify(request) -> str:\n    return 'ambiguous-canary'\n",
            ),
            (
                "tasks.py",
                SCOPED.replace(
                    b"def summary(*, _actor: str)", b"def summary(*, _actor: int)"
                ),
            ),
            (
                "app.py",
                APP.replace(
                    b"    first =",
                    b'    if _actor:\r\n        return hug.text("private-canary")\r\n    first =',
                ),
            ),
        ):
            with self.subTest(module=file), self.editor() as url:
                # An ambiguous provider can also prevent initial project discovery.
                (self.root / file).write_bytes(content)
                opened, draft = self.open(url)
                self.assertEqual(opened["page"]["root"]["kind"], "opaque")
                self.assertFalse(opened.get("edit_display"))
                self.assertFalse(opened.get("actor"))
                self.assertNotIn("canary", json.dumps(opened))
                api(url, "layout", mode="review", status=409, actor=PROVIDER, **draft)
                self.check_files({file: content})
            (self.root / file).write_bytes(self.original[file])


if __name__ == "__main__":
    unittest.main()

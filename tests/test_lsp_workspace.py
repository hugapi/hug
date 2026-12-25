"""Cross-buffer diagnostics and navigation use only selected open siblings."""

import json
import os
import unittest

import test_lsp

FORM = 'label = "📦"; hug.form(save, focus_on_success="text")'
PAGE = "import hug\r\nfrom actions import post as save\r\n" + FORM
SIGNATURE = 'def post(title: str = "📦", *, text: str, _token="hidden-value"): pass'
ACTIONS = (
    'open("imported", "w").close()\r\ndef unrelated(other: str): pass\r\n' + SIGNATURE
)
RENAMED = ACTIONS.replace("text: str", "message: str")
UNRESOLVED = "HUG-FORM-002"


def opened(uri, version, text):
    return {
        "method": "textDocument/didOpen",
        "params": {
            "textDocument": {
                "uri": uri,
                "version": version,
                "languageId": "python",
                "text": text,
            }
        },
    }


def changed(uri, version, text):
    return {
        "method": "textDocument/didChange",
        "params": {
            "textDocument": {"uri": uri, "version": version},
            "contentChanges": [{"text": text}],
        },
    }


def closed(uri):
    return {"method": "textDocument/didClose", "params": {"textDocument": {"uri": uri}}}


def query(uri, request_id, method="definition"):
    return {
        "method": "textDocument/" + method,
        "id": request_id,
        "params": {
            "textDocument": {"uri": uri},
            "position": {"line": 2, "character": FORM.index("text") + 2},
        },
    }


@unittest.skipUnless(
    os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
)
class WorkspaceTests(unittest.TestCase):
    cli = test_lsp.EditorTests.cli

    def setUp(self):
        test_lsp.EditorTests.setUp(self)
        self.app = (self.root / "app.py").as_uri()
        self.action = (self.root / "actions.py").as_uri()

    def session(self, *events, enabled=True, expect_overflow=False):
        params = {"rootUri": self.root.as_uri(), "capabilities": {}}
        if enabled is not None:
            params["initializationOptions"] = {"hug": {"openSiblings": enabled}}
        requests = [
            {"method": "initialize", "id": "init", "params": params},
            {"method": "initialized", "params": {}},
            *events,
            {"method": "shutdown", "id": "end"},
            {"method": "exit"},
        ]
        result = self.cli("lsp", data=b"".join(map(test_lsp.frame, requests)))
        self.assertNotIn(b"_token", result.stdout)
        messages = list(test_lsp.unpack(result.stdout))
        self.assertEqual(messages[0]["id"], "init")
        self.assertEqual(messages[-1]["id"], "end")
        self.answers = {}
        self.publications = []
        warnings = []
        for reply in messages[1:-1]:
            if "id" in reply:
                self.answers[reply["id"]] = reply["result"]
            elif reply["method"] == "window/showMessage":
                warnings.append(reply["params"])
            else:
                self.assertEqual(reply["method"], "textDocument/publishDiagnostics")
                self.publications.append(reply["params"])
        self.assertEqual(len(warnings), int(expect_overflow))
        if warnings:
            self.assertEqual(warnings[0]["type"], 2)
            self.assertIn("64", warnings[0]["message"])
        return [
            (p["uri"], p.get("version"), [d["code"] for d in p["diagnostics"]])
            for p in self.publications
        ]

    def test_alias_rename_and_utf16_across_two_unsaved_versions(self):
        app, action = self.app, self.action
        seen = self.session(
            opened(app, 9, PAGE),
            opened(action, 1, ACTIONS),
            query(app, "valid"),
            changed(action, 3, RENAMED),
            changed(action, 2, ACTIONS),
            query(app, "stale"),
            query(app, "suggest", "completion"),
            changed(app, 10, PAGE.replace("text", "message")),
            query(app, "fixed"),
        )
        self.assertEqual(
            seen,
            [
                (app, 9, [UNRESOLVED]),
                (action, 1, []),
                (app, 9, []),
                (action, 3, []),
                (app, 9, ["HUG-FORM-001"]),
                (app, 10, []),
            ],
        )
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertIsNone(self.answers["stale"])
        # Each line has one non-BMP character before the selected token.
        for key, name in [("valid", "text"), ("fixed", "message")]:
            start = SIGNATURE.index("text") + 1
            self.assertEqual(
                self.answers[key],
                {
                    "uri": action,
                    "range": {
                        "start": {"line": 2, "character": start},
                        "end": {"line": 2, "character": start + len(name)},
                    },
                },
            )
        items = self.answers["suggest"]
        self.assertEqual([item["label"] for item in items], ["title", "message"])
        edit = items[1]["textEdit"]
        self.assertEqual(edit["newText"], "message")
        self.assertEqual(
            edit["range"]["start"], {"line": 2, "character": FORM.index("text") + 1}
        )

        (self.root / "app.py").write_bytes(PAGE.encode())
        (self.root / "actions.py").write_bytes(RENAMED.encode())
        result = self.cli("check", "--strict", "--json", "app.py", status=1)
        (cli,) = json.loads(result.stdout)["diagnostics"]
        (diag,) = self.publications[4]["diagnostics"]
        self.assertEqual(diag["code"], cli["code"])
        self.assertEqual(diag["data"]["correction"], cli["correction"])
        self.assertIn(cli["reason"], diag["message"])
        self.assertEqual(
            diag["range"]["start"],
            {"line": cli["line"] - 1, "character": cli["column"]},
        )

    def test_broken_and_closed_buffers_never_fall_back_to_disk(self):
        disk = self.root / "actions.py"
        disk.write_bytes(ACTIONS.encode())
        app, action = self.app, self.action
        seen = self.session(
            opened(app, 5, PAGE),
            query(app, "disk"),
            opened(action, 20, ACTIONS),
            changed(action, 21, "def post("),
            query(app, "broken"),
            changed(action, 22, ACTIONS),
            closed(action),
            query(app, "closed"),
        )
        self.assertEqual(
            seen,
            [
                (app, 5, [UNRESOLVED]),
                (action, 20, []),
                (app, 5, []),
                (action, 21, ["HUG-SOURCE-001"]),
                (app, 5, [UNRESOLVED]),
                (action, 22, []),
                (app, 5, []),
                (action, None, []),
                (app, 5, [UNRESOLVED]),
            ],
        )
        self.assertEqual(self.answers, {"disk": None, "broken": None, "closed": None})
        self.assertEqual(disk.read_bytes(), ACTIONS.encode())

    def test_moved_field_rebinds_without_a_diagnostic_change(self):
        # The signature remains valid, but both the target's line and its
        # offset among the sibling's public fields have changed.
        app, action = self.app, self.action
        moved = "def before(first: int, second: int): pass\r\n" + ACTIONS
        self.session(
            opened(action, 1, ACTIONS),
            opened(app, 4, PAGE),
            changed(action, 2, moved),
            query(app, "moved"),
            changed(action, 3, "__all__ = []\r\n" + moved),
            query(app, "hidden"),
            query(app, "hidden-fields", "completion"),
        )
        self.assertEqual(self.answers["moved"]["range"]["start"]["line"], 3)
        self.assertIsNone(self.answers["hidden"])
        self.assertIsNone(self.answers["hidden-fields"])

    def test_resolution_requires_opt_in_and_direct_root_siblings(self):
        app = self.app
        for enabled, path in [
            (None, "actions.py"),
            (False, "actions.py"),
            (True, "nested/actions.py"),
            (True, "actions.pyi"),
        ]:
            with self.subTest(enabled=enabled, path=path):
                seen = self.session(
                    opened((self.root / path).as_uri(), 1, ACTIONS),
                    opened(app, 2, PAGE),
                    query(app, "definition"),
                    query(app, "completion", "completion"),
                    enabled=enabled,
                )
                self.assertEqual(seen[-1], (app, 2, [UNRESOLVED]))
                self.assertEqual(self.answers, {"definition": None, "completion": None})

    def test_ambiguous_open_module_invalidates_links_until_closed(self):
        app, action = self.app, self.action
        for shadow in [
            (self.root / "__init__.py").as_uri(),
            (self.root / "actions/__init__.py").as_uri(),
            action.removesuffix("actions.py") + "%61ctions.py",
        ]:
            with self.subTest(shadow=shadow):
                seen = self.session(
                    opened(action, 1, ACTIONS),
                    opened(app, 7, PAGE),
                    opened(shadow, 3, ""),
                    query(app, "ambiguous"),
                    closed(shadow),
                    query(app, "resolved"),
                )
                self.assertEqual(
                    [item for item in seen if item[0] == app],
                    [(app, 7, []), (app, 7, [UNRESOLVED]), (app, 7, [])],
                )
                self.assertIsNone(self.answers["ambiguous"])
                self.assertEqual(self.answers["resolved"]["uri"], action)

    def test_workspace_refresh_never_replaces_an_unrelated_same_named_buffer(self):
        other = (self.root / "nested/app.py").as_uri()
        local = "import hug\ndef save(text: str): pass\n" + FORM
        self.session(
            opened(self.action, 1, ACTIONS),
            opened(self.app, 2, PAGE),
            opened(other, 5, local),
            opened((self.root / "__init__.py").as_uri(), 1, ""),
            query(other, "local"),
        )
        self.assertEqual(self.answers["local"]["uri"], other)
        self.assertEqual(self.answers["local"]["range"]["start"]["line"], 1)

    def test_65th_module_disables_cross_buffer_links_for_the_session(self):
        nested = (self.root / "nested/app.py").as_uri()
        local = "import hug\ndef save(text: str): pass\n" + FORM
        overflow = (self.root / "extra.py").as_uri()
        seen = self.session(
            opened(self.action, 1, ACTIONS),
            opened(self.app, 6, PAGE),
            opened(nested, 9, local),
            *(opened((self.root / f"m{i}.py").as_uri(), 1, "") for i in range(62)),
            query(self.app, "at_limit"),
            opened(overflow, 1, ""),
            query(self.app, "disabled"),
            query(self.app, "fields", "completion"),
            query(nested, "unaffected"),
            closed(overflow),
            query(self.app, "still_disabled"),
            expect_overflow=True,
        )
        self.assertEqual(self.answers["at_limit"]["uri"], self.action)
        for key in ("disabled", "fields", "still_disabled"):
            self.assertIsNone(self.answers[key])
        self.assertEqual(self.answers["unaffected"]["uri"], nested)
        self.assertEqual([p for p in seen if p[0] == nested], [(nested, 9, [])])
        self.assertEqual(
            [p for p in seen if p[0] == self.app],
            [(self.app, 6, []), (self.app, 6, [UNRESOLVED])],
        )

    def test_imported_table_tracks_unsaved_public_row_changes(self):
        page = """import hug
from actions import read as feed
@hug.page("/")
def home():
    return hug.table(feed, columns=["text"])
"""
        reader = """from dataclasses import dataclass
@dataclass
class Post:
    text: str
    _token: str

def read() -> list[Post]:
    return []
"""
        renamed = reader.replace("text:", "message:")
        self.session(
            opened(self.app, 1, page),
            opened(self.action, 1, reader),
            changed(self.action, 2, renamed),
            changed(self.action, 3, reader),
        )
        edits = [p["diagnostics"] for p in self.publications if p["uri"] == self.app]
        self.assertEqual([len(e) for e in edits], [0, 0, 1, 0])
        self.assertEqual(edits[2][0]["code"], "HUG-TABLE-001")
        self.assertIn("read in actions.py:7", edits[2][0]["message"])
        self.assertEqual(
            edits[2][0]["relatedInformation"][0]["location"]["range"]["start"]["line"],
            1,
        )

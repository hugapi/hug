"""Exercise the native pipe without Qt for a whole guarded board in one review."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER, PUBLIC
from test_runtime import HUG, SCRIPTS, SUFFIX, protocol_args

ACTIONS = b"""from pathlib import Path
from typing import Literal

Path(__file__).with_name("imported").touch()

def post(subject: str, text: str, *, _actor: str):
    raise AssertionError("The editor called the writer")

def messages(*, _actor: str, topic: Literal["all", "events"] = "all",
             status: Literal["open", "closed"] = "open"):
    raise AssertionError("The editor called the reader")
"""
FORM = {
    "kind": "form",
    "target": {"path": "actions.py", "name": "post"},
    "binding": "post_form",
    "clear_on_success": ["subject", "text"],
    "focus_on_success": "text",
}
TABLE = {
    "kind": "table",
    "target": {"path": "actions.py", "name": "messages"},
    "columns": ["subject", "text"],
    "page_size": 8,
    "refresh_on": "post_form",
    "refresh_every": 30,
}
BOARD = {
    "actor": PROVIDER,
    "intent": {
        "kind": "create_page",
        "name": "board",
        "path": "app.py",
        "route": "/board",
        "root": {
            "kind": "column",
            "children": [
                {"kind": "heading", "text": "Messages", "level": 1},
                {"kind": "text", "text": "For members"},
                FORM,
                TABLE,
            ],
        },
    },
    "filters": [{"path": [3], "names": ["status", "topic"]}],
}


class BoardCreation(unittest.TestCase):
    def exercise(self, *, attach):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        files = {
            "auth.py": AUTH.replace(
                b'Path("imported")', b'Path(__file__).with_name("imported")'
            ),
            "actions.py": ACTIONS,
        }
        if attach:
            files["app.py"] = PUBLIC
        for name, data in files.items():
            (root / name).write_bytes(data)
        args = ["--project", str(root), "--hug", str(HUG), *protocol_args()]
        session = self.enterContext(
            Session(SCRIPTS / f"hug-studio{SUFFIX}", args, native=True)
        )
        targets = session.request("actors")["targets"]
        choices = {t["name"]: t for t in targets}
        self.assertEqual(choices["post"]["success_inputs"], ["subject", "text"])
        self.assertEqual(choices["messages"]["filters"], ["topic", "status"])
        if attach:
            target = targets.index(choices["about"])
            revision = session.request("open", target=target)["revision"]

        def submit(mode, draft=BOARD, **options):
            if not attach:
                return session.request("create", mode=mode, **draft, **options)
            return session.request(
                "manage",
                mode=mode,
                target=target,
                revision=revision,
                operation={"kind": "attach", **draft},
                **options,
            )

        def check_files(expected):
            self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, expected)

        # Paths address the final placement, including the optional text layer.
        shifted = deepcopy(BOARD)
        shifted["intent"]["root"]["children"].pop(1)
        with self.assertRaises(StudioError):
            submit("review", shifted)
        for key, value in (
            ("clear_on_success", ["_actor"]),
            ("focus_on_success", "_actor"),
        ):
            private = deepcopy(BOARD)
            private["intent"]["root"]["children"][2][key] = value
            with self.subTest(key=key), self.assertRaises(StudioError):
                submit("review", private)

        preview = submit("preview")
        review = submit("review")
        self.assertEqual(preview["page"], review["page"])
        form, table = review["page"]["root"]["children"][2:]
        self.assertEqual(
            form["properties"]["clear_on_success"]["value"], "subject, text"
        )
        self.assertEqual(form["properties"]["focus_on_success"]["value"], "text")
        self.assertEqual(
            {k: p["value"] for k, p in table["properties"].items()},
            {
                "page_size": "8",
                "filters": "status, topic",
                "refresh_on": "post_form.success",
                "refresh_every": "30",
            },
        )
        self.assertEqual(
            [(item["name"], item["default"]) for item in table["preview_filters"]],
            [("status", "open"), ("topic", "all")],
        )
        for detail in ("auth.identify", "post_form", "30 seconds", "URL"):
            self.assertIn(detail, " ".join(review["review"]))
        approval = {"digest": review["digest"], "acknowledged": True}
        changed = deepcopy(BOARD)
        changed["filters"][0]["names"].reverse()
        with self.assertRaises(StudioError):
            submit("save", changed, **approval)
        check_files(files)

        # The emitted page is unchanged. Its previewed filter default is stale.
        files["actions.py"] = ACTIONS.replace(b'= "open"', b'= "closed"')
        (root / "actions.py").write_bytes(files["actions.py"])
        with self.assertRaises(StudioError):
            submit("save", **approval)
        check_files(files)

        if attach:
            revision = session.request("open", target=target)["revision"]
        fresh = submit("review")
        self.assertEqual(fresh["diff"], review["diff"])
        self.assertNotEqual(fresh["digest"], review["digest"])
        filters = fresh["page"]["root"]["children"][3]["preview_filters"]
        self.assertEqual(filters[0]["default"], "closed")
        saved = submit("save", digest=fresh["digest"], acknowledged=True)
        opened = session.request("open", target=saved["target"])
        self.assertEqual(opened["page"], fresh["page"])
        self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
        source = (root / "app.py").read_bytes()
        for option in (
            'clear_on_success=["subject", "text"]',
            'focus_on_success="text"',
            'filters=["status", "topic"]',
            "refresh_on=post_form.success",
            "refresh_every=30",
            "page_size=8",
        ):
            self.assertIn(option, review["diff"])
            self.assertIn(option.encode(), source)
        if attach:
            self.assertIn(b'@hug.page("/about")', source)
        check_files(files | {"app.py": source})

    def test_new_guarded_board(self):
        self.exercise(attach=False)

    def test_guarded_board_beside_public_help(self):
        self.exercise(attach=True)


if __name__ == "__main__":
    unittest.main()

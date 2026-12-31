import json
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import hug
from hug import ui
from test_ui_components import event


def save(title: str, count: int = 1):
    if count < 1:
        raise hug.InputError("count", "Choose at least one.")
    _write(title, count)
    return "private receipt"


def _write(title, count):
    raise AssertionError


def screen(model):
    return ui.column(hug.form(save), ui.display("List"))


class Forms(unittest.TestCase):
    def test_native_conversion_correction_and_replay(self):
        with patch(__name__ + "._write") as write:
            one, two = (ui.session(screen, state=dict) for _ in range(2))
            self.assertEqual(one.root["version"], 2)
            for values in (
                {"title": False},
                {"title": "Cat", "_actor": "x"},
                {"count": 1},
            ):
                self.assertEqual(
                    one.respond(event(one.root, "save", **values)), {"denied": True}
                )
            for count in ("x", "0"):
                reply = one.respond(event(one.root, "save", title="Cat", count=count))
                self.assertIn("count", reply["form"]["errors"])
                self.assertFalse(one.closed)
            write.assert_not_called()
            request = event(one.root, "save", title="Cat", count="3")
            self.assertIn("denied", two.respond(request))
            reply = one.respond(request)
            self.assertEqual(reply["form"], {"result": "Saved"})
            self.assertNotIn("private receipt", json.dumps(reply))
            self.assertIn("denied", one.respond(request))
            write.assert_called_once_with("Cat", 3)

    def test_completed_write_is_not_replayed_after_bad_projection(self):
        writer = Mock()

        def broken(model):
            if writer.called:
                raise ValueError("private")
            return screen(model)

        with patch(__name__ + "._write", writer):
            session = ui.session(broken, state=dict)
            request = event(session.root, "save", title="Cat")
            reply = session.respond(request)
            self.assertTrue(reply["completed"])
            self.assertNotIn("private", str(reply))
            self.assertTrue(session.closed)
            self.assertIn("denied", session.respond(request))
            writer.assert_called_once()

    def test_invalid_input_error_stays_private(self):
        def fail():
            raise hug.InputError("_private", "secret")

        session = ui.session(lambda _: ui.button("Go", fail, key="go"), state=dict)
        self.assertNotIn("secret", str(session.respond(event(session.root, "go"))))
        self.assertTrue(session.closed)

    def test_board_reopens_corrects_conflicts_and_backs_up(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = directory / "app.py"
        shutil.copy(
            Path(__file__).resolve().parents[1] / "examples/family_board/app.py", path
        )
        app = runpy.run_path(str(path))
        one = ui.session(app["board"])
        invalid = one.respond(event(one.root, "add_chore", task="  "))
        self.assertIn("task", invalid["form"]["errors"])
        self.assertFalse(app["chores"].snapshots().items)
        one.respond(event(one.root, "add_chore", task="Feed cat"))
        two = ui.session(app["board"])
        self.assertIn("denied", one.respond(event(one.root, "chore-1", checked=1)))
        one.respond(event(one.root, "chore-1", checked=True))
        stale = two.respond(event(two.root, "chore-1", checked=True))
        self.assertIn("Someone", stale["correction"])
        self.assertEqual(app["chores"].get(1).revision, 2)
        two.respond(event(two.root, "chore-1", checked=False))
        one.close()
        two.close()
        reopened = runpy.run_path(str(path))
        row = reopened["chores"].get(1)
        self.assertEqual(
            (row.record.task, row.record.done, row.revision), ("Feed cat", False, 3)
        )
        copy = reopened["db"].backup(
            directory / "copy.sqlite3", verify=[reopened["chores"]]
        )
        self.assertTrue(copy.is_file())

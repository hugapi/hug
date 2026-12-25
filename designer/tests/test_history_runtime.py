"""Restart a real installed editor with an isolated, opt-in history location."""

import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, TRIPWIRE, Project, api, server

LOCATION = "GUIBUILDER_HISTORY_DIR"
SOURCE = TRIPWIRE.replace(b', _actor: str = "canary"', b"") + b"\n# private-canary\n"
INTENT = {
    "kind": "create_page",
    "path": "home.py",
    "name": "home",
    "route": "/quotes",
    "root": {
        "kind": "column",
        "children": [
            {"kind": "heading", "text": "Shipping quotes", "level": 1},
            {
                "kind": "form",
                "target": {"path": "file.py", "name": NAME},
                "binding": "shipping",
                "button": "Get rates",
                "clear_on_success": [],
                "focus_on_success": None,
            },
        ],
    },
}


@unittest.skipUnless(os.name == "posix", "History requires private Unix storage")
class Restart(Project):
    def setUp(self):
        super().setUp()
        private = tempfile.TemporaryDirectory(prefix="private history ")
        self.addCleanup(private.cleanup)
        self.state = Path(private.name).resolve()
        self.state.chmod(0o700)
        self.source.write_bytes(SOURCE)
        self.page = self.project / "home.py"

    @contextmanager
    def designer(self, selection=".", *, configured=True):
        with patch.dict(os.environ):
            os.environ.pop("HUG_DESIGNER_HISTORY_DIR", None)
            if configured:
                os.environ[LOCATION] = str(self.state)
            else:
                os.environ.pop(LOCATION, None)
            with server(
                self.project,
                HUG,
                "design",
                selection,
                "--no-open",
                python=sys.executable,
            ) as url:
                yield url

    def create(self, url, **selection):
        review = api(url, "create", intent=INTENT, mode="review")
        self.assertTrue(review["history_available"])
        self.assertIn("Shipping quotes", review["diff"])
        self.assertFalse(self.page.exists())
        return api(
            url,
            "create",
            intent=INTENT,
            mode="save",
            digest=review["digest"],
            acknowledged=True,
            **selection,
        )

    def check_files(self, *, page=True):
        self.assertEqual(self.source.read_bytes(), SOURCE)
        files = [self.source, self.page] if page else [self.source]
        self.assertCountEqual(self.project.iterdir(), files)

    def check_catalog(self, url, target, removed):
        entry = api(url, "project")["targets"][target]
        self.assertEqual(entry["name"], "home")
        self.assertEqual(entry["removed"], removed)

    def test_directory_is_not_consent_and_a_browser_cannot_choose_it(self):
        with self.designer(configured=False) as url:
            review = api(url, "create", intent=INTENT, mode="review")
            self.assertFalse(review["history_available"])
            save = {
                "intent": INTENT,
                "mode": "save",
                "digest": review["digest"],
                "acknowledged": True,
                "remember": True,
            }
            api(url, "create", status=400, directory=str(self.state), **save)
            api(url, "create", status=409, **save)
            self.check_files(page=False)
        with self.designer() as url:
            self.create(url)
            self.assertTrue(api(url, "historyinfo")["removing"])
        self.assertEqual(list(self.state.iterdir()), [])
        with self.designer() as url:
            self.assertEqual(api(url, "historyinfo"), {})
        self.check_files()

    def test_private_function_cannot_be_saved_or_remembered(self):
        self.source.write_bytes(TRIPWIRE)
        with self.designer() as url:
            denied = api(url, "create", intent=INTENT, mode="review", status=409)
            self.assertIn("private inputs", denied)
            self.assertNotIn("canary", denied)
            self.assertEqual(api(url, "historyinfo"), {})
        self.assertEqual(list(self.state.iterdir()), [])
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_filtered_page_round_trip_after_renaming_history_setting(self):
        from test_table_runtime import LIBRARY

        self.source.write_bytes(LIBRARY)
        table = {
            "kind": "table",
            "target": {"path": "file.py", "name": "books"},
            "columns": ["title"],
            "page_size": 20,
            "refresh_on": None,
            "refresh_every": None,
        }
        draft = {
            "intent": INTENT | {"root": table},
            "filters": [{"path": [], "names": ["category"]}],
        }
        with self.designer() as url:
            review = api(url, "create", mode="review", **draft)
            api(
                url,
                "create",
                mode="save",
                **draft,
                digest=review["digest"],
                remember=True,
                acknowledged=True,
            )
            original = self.page.read_bytes()
            self.assertIn(b"filters=", original)
        for removing in (True, False):
            with (
                patch.dict(
                    os.environ,
                    HUG_DESIGNER_HISTORY_DIR=str(self.state),
                    GUIBUILDER_HISTORY_DIR=str(self.project),
                ),
                server(
                    self.project, HUG, "design", ".", "--no-open", python=sys.executable
                ) as url,
            ):
                info = api(url, "historyinfo")
                self.assertEqual(info["removing"], removing)
                target = info["target"]
                review = api(url, "history", target=target)
                self.assertIn("filters=", review["diff"])
                api(url, "history", target=target, digest=review["digest"])
                self.assertEqual(self.page.exists(), not removing)
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), LIBRARY)

    def test_reopen_review_undo_reopen_redo_and_forget(self):
        with self.designer() as url:
            first = self.create(url, remember=True)
            self.assertNotIn("history_warning", first)
            prior = api(url, "history", target=first["target"])["digest"]
            original = self.page.read_bytes()
        (receipt,) = self.state.iterdir()
        stored = receipt.read_text()
        self.assertIn("Shipping quotes", stored)
        for private in ("def home", "canary", str(self.project)):
            self.assertNotIn(private, stored)
        for removing in (True, False):
            with self.designer() as url:
                info = api(url, "historyinfo")
                target = info["target"]
                self.assertEqual(info["removing"], removing)
                self.check_catalog(url, target, not removing)
                api(url, "history", target=target, digest=prior, status=409)
                review = api(url, "history", target=target)
                self.assertIn("Shipping quotes", review["diff"])
                self.assertNotEqual(review["digest"], prior)
                self.check_files(page=removing)
                result = api(url, "history", target=target, digest=review["digest"])
                self.assertEqual(result["removed"], removing)
                self.check_catalog(url, target, removing)
                self.check_files(page=not removing)
                prior = review["digest"]
                api(url, "history", target=target, digest=prior, status=409)
        with self.designer() as url:
            self.assertTrue(api(url, "historyinfo")["removing"])
            self.assertEqual(api(url, "forgethistory"), {})
            self.assertEqual(api(url, "historyinfo"), {})
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual(list(self.state.iterdir()), [])
        self.check_files()

    def test_changed_inputs_and_limited_selection_block_history(self):
        with self.designer() as url:
            self.create(url, remember=True)
        for scope in ("file.py", "home.py:home"):
            with self.designer(scope) as url:
                message = api(url, "historyinfo", status=409)
                self.assertNotIn("Shipping quotes", message)
        with self.designer() as url:
            target = api(url, "historyinfo")["target"]
            review = api(url, "history", target=target)
            self.source.write_bytes(SOURCE + b"# outside edit\n")
            api(url, "history", target=target, digest=review["digest"], status=409)
        with self.designer() as url:
            api(url, "historyinfo", status=409)
        self.source.write_bytes(SOURCE)
        outside = self.page.read_bytes() + b"# New work\n"
        self.page.write_bytes(outside)
        with self.designer() as url:
            api(url, "historyinfo", status=409)
        self.assertEqual(self.page.read_bytes(), outside)
        self.check_files()

    @contextmanager
    def busy(self, directory):
        import fcntl

        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def test_private_and_project_locks_fail_without_losing_active_history(self):
        with self.designer() as url:
            saved = self.create(url, remember=True)
            target = saved["target"]
            source = self.page.read_bytes()
            (receipt,) = self.state.iterdir()
            original = receipt.read_bytes()
            review = api(url, "history", target=target)
            with self.busy(self.state):
                denied = api(
                    url, "history", target=target, digest=review["digest"], status=409
                )
                self.assertIn("history operation", denied)
                api(url, "forgethistory", status=409)
            # Failed Forget must preserve this session's active entry.
            retry = api(url, "history", target=target)
            with self.busy(self.project):
                denied = api(
                    url, "history", target=target, digest=retry["digest"], status=409
                )
                self.assertIn("Another save", denied)
                # The failed project write must release private storage.
                with self.busy(self.state):
                    self.assertEqual(receipt.read_bytes(), original)
            self.assertEqual(self.page.read_bytes(), source)
            self.check_files()
            latest = api(url, "history", target=target)
            done = api(url, "history", target=target, digest=latest["digest"])
            self.assertTrue(done["removed"])
            self.assertNotIn("history_warning", done)
        self.check_files(page=False)
        with self.designer() as other:
            self.assertFalse(api(other, "historyinfo")["removing"])
            api(other, "forgethistory")
        self.assertEqual(list(self.state.iterdir()), [])

    def test_interrupted_history_warns_after_a_successful_page_save(self):
        with self.designer() as url:
            self.create(url, remember=True)
        (receipt,) = self.state.iterdir()
        pending = receipt.with_suffix(".pending")
        pending.write_bytes(b"partial-private-canary")
        pending.chmod(0o600)
        prior = receipt.read_bytes()
        self.page.unlink()
        with self.designer() as url:
            diagnostic = api(url, "historyinfo", status=409)
            self.assertNotIn("canary", diagnostic)
            self.assertNotIn("Shipping quotes", diagnostic)
            result = self.create(url, remember=True)
            self.assertIn("was saved", result["history_warning"])
            self.assertNotIn("canary", str(result))
            saved = self.page.read_bytes()
            self.assertEqual(receipt.read_bytes(), prior)
            self.assertEqual(pending.read_bytes(), b"partial-private-canary")
            self.check_files()
        with self.designer() as url:
            api(url, "historyinfo", status=409)
            api(url, "forgethistory")
            self.assertEqual(api(url, "historyinfo"), {})
        self.assertEqual(list(self.state.iterdir()), [])
        self.assertEqual(self.page.read_bytes(), saved)
        self.check_files()

    def test_forgetting_in_another_window_revokes_an_open_review(self):
        with self.designer() as url:
            self.create(url, remember=True)
        with self.designer() as left, self.designer() as right:
            target = api(left, "historyinfo")["target"]
            review = api(left, "history", target=target)
            api(right, "forgethistory")
            api(left, "history", target=target, digest=review["digest"], status=409)
        self.assertEqual(list(self.state.iterdir()), [])
        self.check_files()

    def test_corrupted_receipt_does_not_obscure_a_successful_project_save(self):
        with self.designer() as url:
            self.create(url, remember=True)
        (receipt,) = self.state.iterdir()
        receipt.write_bytes(b"broken-canary")
        self.page.unlink()
        with self.designer() as url:
            self.assertNotIn("canary", api(url, "historyinfo", status=409))
            saved = self.create(url, remember=True)
            self.assertIn("saved", saved["history_warning"])
            self.assertEqual(receipt.read_bytes(), b"broken-canary")
            api(url, "forgethistory")
        self.check_files()


if __name__ == "__main__":
    unittest.main()

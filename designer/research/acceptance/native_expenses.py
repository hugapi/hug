"""One private expense ledger across installed Qt, web and CLI surfaces."""

import ast
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QPushButton, QTableWidget

from hug_studio.desktop import Studio
from hug_studio.session import Session

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import qt_desktop
from test_runtime import (
    EXAMPLES,
    HUG,
    SUFFIX,
    environment,
    protocol_args,
    request,
    server,
    source_argument,
)

# Use the exact output asserted by the browser authoring study without importing
# its separately installed Playwright runtime into the Qt environment.
(ENTRY,) = (
    ast.literal_eval(node.value)
    for node in ast.parse((HERE / "test_expenses.py").read_bytes()).body
    if isinstance(node, ast.Assign)
    and isinstance(node.targets[0], ast.Name)
    and node.targets[0].id == "ENTRY"
)
LEDGER = (EXAMPLES / "expenses/expenses.py").read_bytes()
ACTIONS = (HERE / "expenses.py").read_bytes()
EDITED = ENTRY.replace(b"My expenses", b"My travel and supplies")


class Expenses(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    type_text = qt_desktop.Desktop.type_text
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Travel ledger "))
        ).resolve()
        self.source = self.root / "app.py"
        self.db = self.root / "expenses.sqlite3"
        self.source.write_bytes(ENTRY)
        (self.root / "ledger.py").write_bytes(LEDGER)
        (self.root / "expenses.py").write_bytes(ACTIONS)
        self.addCleanup(self.policy)

    def policy(self):
        self.assertEqual((self.root / "ledger.py").read_bytes(), LEDGER)
        self.assertEqual((self.root / "expenses.py").read_bytes(), ACTIONS)

    @contextmanager
    def editor(self, name):
        args = [
            "--source",
            source_argument(self.source),
            "--function",
            name,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        with Session(
            HUG.with_name("hug-studio" + SUFFIX), args, native=True
        ) as session:
            w = self.window = Studio(session)
            w.show()
            try:
                self.wait(lambda: w.draft and not w.pending)
                self.assertEqual(w.draft.opened["name"], name)
                yield w
            finally:
                w.watch.stop()
                w.preview_timer.stop()
                w.hide()
                w.pool.waitForDone()
                w.deleteLater()
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def command(self, actor, *args, status=0):
        proc = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.root,
            timeout=20,
            capture_output=True,
            text=True,
            env=dict(environment(sys.executable), EXPENSES_ACTOR=actor),
        )
        self.assertEqual(proc.returncode, status, proc.stderr)
        return (proc.stderr if status else proc.stdout).strip()

    def native(self, actor, mode, *, status=0):
        # A private sibling copy carries an observer for this test only.
        page = self.source.read_bytes()
        if mode == "link":
            page = page.replace(
                b'hug.heading("My expenses"),',
                b'hug.heading("My expenses"), hug.link("Review", "/review"),',
            )
        (self.root / "observer.py").write_bytes(
            (HERE / "native_expense_runtime.py").read_bytes()
        )
        (self.root / "probe.py").write_bytes(
            page
            + f"""

@hug.lifespan
def observe():
    import observer
    app = observer.schedule({mode!r})
    yield
""".encode()
        )
        marker = self.root / "checked"
        marker.unlink(missing_ok=True)
        route = ["--page", "/review"] if mode == "review" else []
        output = self.command(
            actor, "ui", "--native", *route, "--sign-in", "probe.py", status=status
        )
        if not status:
            self.assertEqual(marker.read_text(encoding="utf-8"), mode)
        else:
            self.assertFalse(marker.exists())
            self.assertIn("Access required", output)

    @contextmanager
    def web(self, actor):
        with (
            patch.dict(os.environ, EXPENSES_ACTOR=actor),
            server(self.root, HUG, "dev", "app.py", python=sys.executable) as local,
        ):
            yield local

    def authorize(self, local, number, status):
        markup, cookie = request(local, "/review")
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', markup)[1]
        request(
            local,
            "/review",
            urlencode(
                {"_hug_csrf": token, "_hug_form": "authorize", "expense_id": number}
            ),
            {
                "Cookie": cookie.split(";")[0],
                "Content-Type": "application/x-www-form-urlencoded",
            },
            status,
        )

    def test_native_edit_record_refile_web_review_and_cli_totals(self):
        with self.editor("personal") as w:
            self.assertEqual(w.draft.opened["actor"]["name"], "account")
            buttons = w.canvas.findChildren(QPushButton, "submit")
            self.assertEqual(len(buttons), 3)
            self.assertTrue(all(not b.isEnabled() for b in buttons))
            self.assertEqual(w.canvas.findChild(QTableWidget).rowCount(), 0)
            w.select("0.0")
            self.type_text("text", "My travel and supplies")
            self.review("My travel and supplies", accept=False)
            self.assertEqual(self.source.read_bytes(), ENTRY)
            self.review("My travel and supplies")
            self.assertEqual(self.source.read_bytes(), EDITED)
        self.assertFalse(self.db.exists())
        self.policy()
        self.native("alex", "file")
        self.assertEqual(
            self.command("max", "run", "ledger.py", "submit", "Taxi", "900"), "3"
        )
        with self.web("alex") as local:
            self.assertIn("My travel and supplies", request(local)[0])
            request(local, "/review", status=403)
        with self.web("max") as local:
            markup, _ = request(local, "/review")
            self.assertIn("Train", markup)
            for private in ("Hotel", "Taxi", "Travel", "Supplies"):
                self.assertNotIn(private, markup)
            self.authorize(local, 2, 403)
            self.authorize(local, 3, 403)
            self.authorize(local, 1, 303)
            self.assertNotIn("Train", request(local, "/review")[0])
        denied = self.command("pat", "run", "ledger.py", "approve", "2", status=1)
        self.assertIn("Approval denied", denied)
        self.assertIn(
            "Approved", self.command("lee", "run", "ledger.py", "approve", "2")
        )
        self.assertEqual(
            json.loads(self.command("alex", "run", "ledger.py", "totals")),
            {"approved": 100001, "pending": 0},
        )
        self.native("alex", "totals")
        self.assertEqual(self.source.read_bytes(), EDITED)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT id,submitted_by,approved_by FROM expenses ORDER BY id"
                ).fetchall(),
                [(1, "alex", "max"), (2, "alex", "lee"), (3, "max", None)],
            )
            self.assertEqual(
                db.execute(
                    "SELECT expense_id,category,revision FROM filing"
                ).fetchall(),
                [(1, "Travel", 2)],
            )

    def test_fresh_reviewer_entry_rechecks_each_approval(self):
        self.assertIn(
            "--sign-in",
            self.command(
                "max",
                "ui",
                "--native",
                "--page",
                "/review",
                "app.py",
                status=2,
            ),
        )
        self.native("alex", "review", status=2)
        self.assertFalse(self.db.exists())
        for who, purpose, cents in (
            ("alex", "Train", "50000"),
            ("alex", "Hotel", "50001"),
            ("max", "Taxi", "900"),
        ):
            self.command(who, "run", "ledger.py", "submit", purpose, cents)
        self.native("max", "review")
        with self.web("max") as local:
            self.assertNotIn("Train", request(local, "/review")[0])
        items = json.loads(self.command("max", "run", "ledger.py", "recent"))
        self.assertEqual(
            [(i["id"], i["approved_by"]) for i in items],
            [(3, None), (2, None), (1, "max")],
        )
        self.assertEqual(self.source.read_bytes(), ENTRY)

    def test_access_and_distinct_providers(self):
        self.native("", "guest", status=2)
        self.assertFalse(self.db.exists())
        with self.editor("review") as w:
            self.assertEqual(w.draft.opened["actor"]["name"], "reviewer")
            proposal = w.session.request(
                "runreview", target=w.target, revision=w.draft.opened["revision"]
            )
            self.assertEqual(proposal["kind"], "native")
            self.assertEqual(proposal["name"], "review")
            self.assertEqual(proposal["route"], "/review")
            self.assertIs(proposal["sign_in"], True)
            self.assertEqual(w.session.request("runstatus"), {"running": False})
        self.assertFalse(self.db.exists())
        # The manager can reach this route over HTTP. Qt's signed-in window
        # cannot transfer the personal account to a different provider.
        self.native("max", "link")
        with self.web("max") as local:
            self.assertIn("Ready for approval", request(local, "/review")[0])
        self.assertEqual(self.source.read_bytes(), ENTRY)


if __name__ == "__main__":
    unittest.main()

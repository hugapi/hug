"""A storage failure must not clear a draft, even when SQLite ignores a write."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class BoardStorage(DevServerTests):
    def test_native_save_failure(self):
        self.exercise(False)

    def test_enhanced_save_failure(self):
        self.exercise(True)

    def exercise(self, scripts):
        board = Path(__file__).resolve().parents[1] / "examples/board/board.py"
        self.start_dev(board.read_text(encoding="utf-8"))
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": 320, "height": 700}
        )
        page.goto(self.url)
        email = page.get_by_label("Email")
        field = page.get_by_label("Text")
        save = page.get_by_role("button", name="Create Post")
        table = page.get_by_role("table")
        email.fill("writer@example.org")
        field.fill("First post")
        save.press("Enter")
        expect(table).to_contain_text("First post")

        with closing(sqlite3.connect(self.root / "board.sqlite3")) as db:
            db.execute("""
                CREATE TRIGGER block_post BEFORE INSERT ON hug_records
                BEGIN SELECT RAISE(IGNORE); END
            """)
            field.fill("Second post")
            with page.expect_response(lambda r: r.request.method == "POST") as response:
                save.press("Enter")
            self.assertEqual(response.value.status, 500)
            summary = page.get_by_role("region", name="Check your submission")
            expect(summary).to_be_focused()
            expect(summary).to_contain_text("Check the outcome")
            expect(page.locator("[data-success]")).to_have_count(0)
            expect(field).to_have_value("Second post")
            expect(email).to_have_value("writer@example.org")
            expect(table).not_to_contain_text("Second post")
            self.assertEqual(
                db.execute("SELECT count(*) FROM hug_records").fetchone(), (1,)
            )

            db.execute("DROP TRIGGER block_post")
            save.press("Enter")
            expect(table).to_contain_text("Second post")
            expect(field).to_have_value("")
            expect(field).to_be_focused()
            rows = db.execute("SELECT payload FROM hug_records ORDER BY id")
            self.assertEqual(
                [json.loads(row[0])["text"] for row in rows],
                ["First post", "Second post"],
            )

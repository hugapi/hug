"""The same composed form must bind identical Python text with or without JS."""

import json
from urllib.parse import parse_qs

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class Multiline(DevServerTests):
    def test_native_and_enhanced_post_the_same_text_and_quoted_csv(self):
        self.start_dev("""
import csv
import io
import json
from pathlib import Path
from typing import Annotated
import hug

def save(text: Annotated[str, hug.TextArea()], number: int):
    rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    with Path("messages").open("a") as log:
        print(json.dumps([text, number, rows]), file=log)

@hug.page("/")
def board():
    return hug.column(hug.heading("Board"), hug.form(save, clear_on_success=["text"]))
""")
        # A textarea exposes LF to scripts. Form submission uses CRLF, including
        # line breaks inside a quoted CSV cell. HTML display hides this difference.
        draft = '\n001,"Oak & Pine + café\nsecond line"\n\n'
        expected = draft.replace("\n", "\r\n")
        rows = [[], ["001", "Oak & Pine + café\r\nsecond line"], []]
        for scripts in (False, True):
            with self.subTest(scripts=scripts):
                page = self.browser.new_page(java_script_enabled=scripts)
                page.goto(self.url)
                field = page.get_by_label("Text")
                field.fill(draft)
                page.get_by_label("Number").fill("42")
                with page.expect_request(lambda r: r.method == "POST") as post:
                    page.get_by_role("button", name="Save").click()
                expect(field).to_have_value("")
                self.assertEqual(post.value.is_navigation_request(), not scripts)
                self.assertEqual(parse_qs(post.value.post_data)["text"], [expected])
                page.close()
        messages = (self.root / "messages").read_text().splitlines()
        self.assertEqual(
            [json.loads(line) for line in messages], [[expected, 42, rows]] * 2
        )

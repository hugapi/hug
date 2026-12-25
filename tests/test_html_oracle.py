"""Protect HTML timing samples against plausible but incorrect responses."""

import runpy
import unittest
from html import escape
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
BOARD = runpy.run_path(str(BENCH / "board.py"))
PAGES = BOARD["pages"](BOARD["records"]())
ORACLE = runpy.run_path(str(BENCH / "html_oracle.py"))
verify = ORACLE["verify"]
form_fields = ORACLE["form_fields"]
older = ORACLE["older"]

FORM = """<form method="post" data-hug-form="create_post" action="/">
<input name="_hug_csrf" value="test&amp;token" type="hidden">
<input type="hidden" name="_hug_form" value="create_post">
<label for="author">Email</label><input id="author" name="email" type="email">
<label for="note">Text</label><input name="text" type="text" id="note">
<button type="submit">Create Post</button></form>"""


def document(table):
    return f"<!doctype html><html><head><title>home</title></head><body>{FORM}{table}</body></html>"


def reader(page, current="/"):
    rows = "".join(
        f"<tr><td>{row['created']}</td><td>{escape(row['text'])}</td></tr>"
        for row in page["items"]
    )
    links = f'<a href="{current}" data-page="refresh">Refresh</a>'
    if current != "/":
        links += '<a data-page="newest" href="/">Newest</a>'
    if cursor := page["next_cursor"]:
        links += f'<a data-page="older" href="/?cursor.recent_posts={cursor}">Older</a>'
    return f"""<section data-hug-table="recent_posts"><table>
<thead><tr><th>Created</th><th>Text</th></tr></thead>
<tbody>{rows}</tbody></table><nav>{links}</nav></section>"""


class HtmlOracle(unittest.TestCase):
    def setUp(self):
        self.expected = PAGES[0][1]
        self.table = reader(self.expected)
        self.full = document(self.table)

    def check(self, value, expected=None, *, fragment=False):
        return verify(
            200,
            "text/html; charset=utf-8",
            value.encode(),
            expected or self.expected,
            fragment=fragment,
        )

    def test_walk_complete_fixture_and_extract_hidden_values(self):
        current = "/"
        for _, page in PAGES:
            table = reader(page, current)
            full = document(table)
            self.assertEqual(
                verify(200, "text/html", full.encode(), page, path=current), "ok"
            )
            self.assertEqual(
                verify(
                    200,
                    "text/html",
                    full.encode(),
                    page,
                    path="/?cursor.recent_posts=999",
                ),
                "wrong_cursor",
            )
            self.assertEqual(self.check(table, page, fragment=True), "ok")
            self.assertEqual(
                form_fields(full.encode()),
                {"_hug_csrf": "test&token", "_hug_form": "create_post"},
            )
            self.assertEqual(form_fields(table.encode()), {})
            self.assertEqual(older(full.encode()), older(table.encode()))
            current = older(full.encode())
        self.assertIsNone(current)
        self.assertEqual(self.check(self.full.replace("+00:00", "Z")), "ok")

    def test_boundaries_and_read_contract(self):
        self.assertEqual(verify(403, "text/html", b"", self.expected), "http_403")
        self.assertNotEqual(
            verify(200, "application/json", self.full.encode(), self.expected), "ok"
        )
        self.assertNotEqual(verify(200, "text/html", b"\xff", self.expected), "ok")
        self.assertNotEqual(self.check(self.full, fragment=True), "ok")
        self.assertNotEqual(self.check(self.table), "ok")
        for invalid in [
            self.full.replace(FORM, ""),
            self.full.replace(FORM, FORM + FORM),
            self.full.replace("test&amp;token", ""),
            self.full.replace('type="hidden"', 'type="text"'),
            self.full.replace('for="note"', 'for="other"'),
            self.full.replace('value="create_post"', 'value="fake"'),
            self.full.replace('action="/"', 'action="//foreign"'),
        ]:
            self.assertNotEqual(self.check(invalid), "ok")
            self.assertEqual(form_fields(invalid.encode()), {})
        for invalid in [
            self.table + FORM,
            self.table + self.table,
            self.table + "tail",
            self.table[:-10],
        ]:
            self.assertNotEqual(self.check(invalid, fragment=True), "ok")

    def test_exact_rows_markup_and_privacy(self):
        for changed in [
            self.table.replace("Created", "created"),
            self.table.replace("Dispatch 203", "Dispatch 202"),
            self.table.replace("<td>", "<td>extra</td><td>", 1),
            self.table.replace("📦", "<i>📦</i>"),
            self.table.replace("📦", "📦<script></script>"),
            self.table.replace("é", "e"),
            self.table.replace("\n📦", " 📦"),
            self.table.replace("00:03:23", "00:03:22"),
            reader(self.expected | {"items": self.expected["items"][1:]}),
            reader(self.expected | {"items": self.expected["items"][::-1]}),
        ]:
            self.assertNotEqual(self.check(changed, fragment=True), "ok")
        for leaked in ["author-8@example.invalid", "author-8&#x40;example.invalid"]:
            for element in [f"<!--{leaked}-->", f"<div>{leaked}</div>"]:
                self.assertEqual(
                    self.check(self.full.replace("<body>", "<body>" + element)),
                    "email_exposed",
                )
            self.assertEqual(
                self.check(self.full.replace("<body>", f'<body data-test="{leaked}">')),
                "email_exposed",
            )
        literal = {
            "items": [
                {"created": "2026-01-01T00:00:00Z", "text": "<b>bold</b> & hello"}
            ],
            "next_cursor": None,
        }
        encoded = reader(literal)
        self.assertEqual(self.check(encoded, literal, fragment=True), "ok")
        self.assertNotEqual(
            self.check(encoded.replace("&lt;b&gt;", "<b>"), literal, fragment=True),
            "ok",
        )

    def test_only_exact_local_continuations(self):
        path = "/?cursor.recent_posts=184"
        self.assertEqual(older(self.full.encode()), path)
        for bad in [
            "/",
            "//foreign" + path,
            "https://elsewhere" + path,
            path + "&x=1",
            path + "#end",
            path.replace("184", "0184"),
            path.replace("recent_posts", "other"),
        ]:
            page = self.full.replace(path, bad)
            self.assertNotEqual(self.check(page), "ok")
            self.assertIsNone(older(page.encode()))
        self.assertNotEqual(
            self.check(self.full.replace('184">Older', '185">Older')), "ok"
        )
        self.assertNotEqual(
            self.check(self.full.replace('data-page="older"', "")), "ok"
        )

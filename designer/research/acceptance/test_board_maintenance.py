"""Scripted edits against the same checked board, with and without the editor."""

import difflib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from layout_edits import EDITS, edit
from test_board_watch import EMAIL, ENTRY, POSTS
from test_creation import form
from test_runtime import HUG, SUFFIX, request, server

START = {"app.py": ENTRY.decode(), "posts.py": POSTS.decode()}
# Match the study cards to the actual names and existing caption produced
# by the two-module tutorial, without changing the behavior requested.
STEPS = EDITS.copy()
STEPS[2] = ('"Neighborhood board"', '"Dispatches"')
STEPS[3] = ('button="Share a post"', 'button="Share"')
STEPS[6] = tuple(part.replace("composer,", "create_post_form,") for part in STEPS[6])
LAYOUT = {3: "Dispatches", 4: "Share", 7: "Please use fictional data."}
TABLE = (2, 5, 6, 10)


def source(root):
    return {path.name: path.read_bytes().decode() for path in root.iterdir()}


def command(root, worker, *args):
    return subprocess.run(
        [Path(worker).with_name("hug" + SUFFIX), *args],
        env=dict(os.environ, HUG_PYTHON=worker),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    ).stdout


def changes(current):
    lines = [
        line[:1]
        for name in START
        for line in difflib.ndiff(START[name].splitlines(), current[name].splitlines())
    ]
    return {
        "added": lines.count("+"),
        "removed": lines.count("-"),
        "nonblank": sum(
            bool(line.strip())
            for text in current.values()
            for line in text.splitlines()
        ),
    }


class Maintenance(unittest.TestCase):
    def setUp(self):
        self.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        self.hug = Path(self.worker).with_name("hug" + SUFFIX)
        self.assertEqual(self.hug.read_bytes(), HUG.read_bytes())
        driver = self.enterContext(sync_playwright())
        self.browser = driver.chromium.launch()
        self.addCleanup(self.browser.close)

    def project(self):
        root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Board maintenance "))
        )
        for name, original in START.items():
            (root / name).write_bytes(original.encode())
        return root

    def test_identical_results_after_each_of_ten_edits(self):
        code = self.project()
        studio = self.project()
        elapsed = {"python": 0, "editor": 0}
        expected = START.copy()
        with (
            server(
                studio, HUG, "design", "app.py:home", "--no-open", python=sys.executable
            ) as local,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(7500)
            page.goto(local.geturl())
            expect(page.locator("#function")).to_have_text("home")
            for step, (old, new) in enumerate(STEPS, 1):
                module = "posts.py" if step in (1, 8, 9) else "app.py"
                expected[module] = edit(expected[module], old, new)
                row = {
                    "step": step,
                    "file": module,
                    "visual": step in LAYOUT or step in TABLE,
                }
                pair = [("python", code, None), ("editor", studio, page)]
                # Alternate which side goes first. Each gets the same checks.
                for arm, root, editor in pair[:: 1 if step % 2 else -1]:
                    start = time.perf_counter()
                    if editor and step in LAYOUT:
                        self.layout(editor, step)
                    elif editor and step in TABLE:
                        self.table_options(editor, step)
                    else:
                        self.write(root / module, old, new, editor)
                    self.assertEqual(source(root), expected)
                    command(root, self.worker, "check", "--strict", module)
                    changed = time.perf_counter()
                    if step in TABLE:
                        self.exercise(source(root), step)
                    end = time.perf_counter()
                    elapsed[arm] += end - start
                    row[arm] = {
                        "edit_s": round(changed - start, 3),
                        "verify_s": round(end - changed, 3),
                        "total_s": round(end - start, 3),
                        "cumulative_s": round(elapsed[arm], 3),
                    }
                self.assertEqual(source(studio), source(code))
                print(json.dumps(row | changes(expected)), flush=True)
        self.assertEqual(source(studio), source(code))

    def layout(self, page, step):
        layer = 1 if step == 4 else 0
        page.locator(f'#tree [data-key="0.{layer}"]').press("Enter")
        page.get_by_role("button", name="Edit layout").press("Enter")
        if step == 7:
            page.get_by_role("button", name="Text", exact=True).press("Enter")
            expect(page.locator("#prop-text")).to_have_value("New text")
        value = LAYOUT[step]
        field = "#prop-button" if step == 4 else "#prop-text"
        page.locator(field).fill(value)
        expect(page.frame_locator("#preview").locator("body")).to_contain_text(value)
        page.keyboard.press("Control+s")
        dialog = page.get_by_role("dialog")
        expect(dialog.locator("pre")).to_contain_text(value)
        dialog.get_by_role("button", name="Save changes").press("Enter")
        expect(page.locator("#status")).to_have_text("Saved")

    def table_options(self, page, step):
        # Step 7 inserts the reminder above the form and its table.
        index = 3 if step == 10 else 2
        page.locator(f'#tree [data-key="0.{index}"]').press("Enter")
        page.get_by_role("button", name="Table options", exact=True).press("Enter")
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("create_post_form.success")
        if step == 2:
            dialog.get_by_label("Rows per page").fill("10")
        elif step == 5:
            dialog.get_by_role("button", name="Move text up", exact=True).press("Enter")
        elif step == 6:
            dialog.get_by_label("Refresh interval in seconds").fill("15")
        else:
            dialog.get_by_role("checkbox", name="Automatic refresh").press("Space")
        dialog.get_by_role("button", name="Review table").press("Enter")
        old, new = STEPS[step - 1]
        expect(dialog.locator("pre")).to_contain_text((new or old).strip())
        dialog.get_by_role("checkbox").press("Space")
        dialog.get_by_role("button", name="Save page change").press("Enter")
        expect(dialog).to_be_hidden()
        expect(page.locator("#status")).to_have_text("Saved")

    def write(self, path, old, new, page):
        # A Python edit, whether the visual inspector is open or not.
        data = edit(path.read_bytes().decode(), old, new).encode()
        if page is None:
            path.write_bytes(data)
            return

        def reload(response):
            req = response.request
            return (
                req.url.endswith("/api")
                and req.method == "POST"
                and req.post_data_json["op"] == "open"
            )

        with page.expect_response(reload) as reread:
            path.write_bytes(data)
            page.bring_to_front()
        self.assertEqual(reread.value.status, 200)
        expect(page.locator("#status")).to_have_text("Reloaded from disk")
        expect(page.frame_locator("#preview").locator("form,script")).to_have_count(0)

    def exercise(self, files, step):
        # Only called after every byte matches the independent proposal.
        with (
            tempfile.TemporaryDirectory(prefix="Board checkpoint ") as tmp,
            ExitStack() as stack,
        ):
            root = Path(tmp)
            for name, content in files.items():
                (root / name).write_bytes(content.encode())
            url = stack.enter_context(
                server(root, self.hug, "dev", "app.py", python=self.worker)
            )
            _, fields, headers = form(url, "/")
            bad = urlencode(fields | {"email": "bad", "text": " "})
            error = request(url, "/", bad, headers, 400)[0]
            self.assertIn("email address", error)
            self.assertIn("whitespace", error)
            self.assertFalse((root / "board.sqlite3").exists())
            for index in range(20):
                data = urlencode(fields | {"email": EMAIL, "text": f"Message {index}"})
                request(url, "/", data, headers, 303)
            page = stack.enter_context(self.browser.new_page())
            page.set_default_timeout(5000)
            page.goto(url.geturl())
            self.assertNotIn(EMAIL, page.content())
            table = page.locator("[data-hug-table]")
            expect(table).to_have_attribute("data-refresh-on", "create_post")
            if step == 10:
                self.assertIsNone(table.get_attribute("data-seconds"))
                self.assertLess(
                    page.content().index(LAYOUT[7]), page.content().index("<form")
                )
                reader = stack.enter_context(self.browser.new_page())
                reader.goto(url.geturl())
                reader.get_by_label("Text").fill("Unsent")
            else:
                expect(table).to_have_attribute(
                    "data-seconds", "15" if step == 6 else "30"
                )
            caption = "Share" if step >= 5 else "Share a post"
            expect(page.locator("h1")).to_have_text(
                "Dispatches" if step >= 5 else "Neighborhood board"
            )
            columns = ["Text", "Created"] if step >= 5 else ["Created", "Text"]
            expect(table.locator("th")).to_have_text(columns)
            text = page.get_by_label("Text")
            email = page.get_by_label("Email")
            expect(text).to_have_attribute("rows", "7" if step == 10 else "5")
            email.fill(EMAIL)
            text.fill("Newest\nSecond line")
            page.get_by_role("button", name=caption, exact=True).press("Enter")
            expect(table).to_contain_text("Newest")
            expect(text).to_be_focused()
            expect(text).to_have_value("")
            expect(email).to_have_value(EMAIL)
            expect(page.locator(".issue,.errors")).to_have_count(0)
            expect(table.locator("tbody tr")).to_have_count(10)
            self.assertNotIn(EMAIL, table.inner_html())
            if step == 10:
                expect(reader.locator("tbody")).not_to_contain_text("Newest")
                reader.get_by_role("link", name="Refresh", exact=True).press("Enter")
                expect(reader.locator("tbody")).to_contain_text("Newest")
                expect(reader.get_by_label("Text")).to_have_value("Unsent")
            page.get_by_role("link", name="Older").press("Enter")
            expect(table).to_contain_text("Message 10")
            expect(table.locator("tbody tr")).to_have_count(10)
            page.get_by_role("link", name="Older").press("Enter")
            expect(table.locator("tbody tr")).to_have_count(1)
            expect(table).to_contain_text("Message 0")
            raw = command(root, self.worker, "run", "recent_posts")
            self.assertNotIn(EMAIL, raw)
            items = json.loads(raw)["items"]
            self.assertEqual(len(items), 5 if step == 10 else 20)
            self.assertEqual(items[0]["text"], "Newest\nSecond line")
            self.assertTrue(all(set(item) == {"created", "text"} for item in items))

    def test_rename_repair_on_copies_of_edits_two_and_ten(self):
        baseline = START.copy()
        for step, (old, new) in enumerate(STEPS, 1):
            name = "posts.py" if step in (1, 8, 9) else "app.py"
            baseline[name] = edit(baseline[name], old, new)
            if step not in (2, 10):
                continue
            with self.subTest(checkpoint=step):
                self.repair(baseline, step)

    def diagnostics(self, root, expected):
        result = subprocess.run(
            [self.hug, "check", "--strict", "--json", "app.py"],
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=self.worker),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 1 if expected else 0)
        errors = json.loads(result.stdout)["diagnostics"]
        self.assertEqual(len(errors), len(expected))
        for error, key in zip(errors, expected):
            self.assertEqual(error["code"], "HUG-FORM-001")
            self.assertIn(key, error["reason"])
            self.assertIn("message", error["correction"])
            self.assertIn("posts.py", error["correction"])

    def repair(self, baseline, step):
        code = self.project()
        studio = self.project()
        for root in (code, studio):
            for name, data in baseline.items():
                (root / name).write_bytes(data.encode())
        action = edit(baseline["posts.py"], "text: Annotated", "message: Annotated")
        action = edit(action, "Post(email, text,", "Post(email, message,")
        (code / "posts.py").write_bytes(action.encode())
        clear = "clear_on_success"
        focus = "focus_on_success"
        self.diagnostics(code, [clear, focus])
        # Isolate both stale-reference cases, keeping the other success option valid.
        sequence = [(clear, '["text"]'), (focus, 'focus_on_success="text"')]
        if step == 2:
            sequence.reverse()
        app = baseline["app.py"]
        for i, (_, literal) in enumerate(sequence):
            app = edit(app, literal, literal.replace("text", "message"))
            (code / "app.py").write_bytes(app.encode())
            self.diagnostics(code, [] if i else [sequence[1][0]])

        with (
            server(
                studio, HUG, "design", "app.py:home", "--no-open", python=sys.executable
            ) as local,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(8000)
            page.goto(local.geturl())
            expect(page.locator("#function")).to_have_text("home")
            (studio / "posts.py").write_bytes(action.encode())
            page.locator("#properties").get_by_role(
                "button", name="Repair form references"
            ).press("Enter")
            dialog = page.get_by_role("dialog")
            review = dialog.get_by_role("button", name="Review repair")
            expect(review).to_be_disabled()
            dialog.get_by_label("Replacement input").select_option("message")
            review.press("Enter")
            diff = dialog.locator("pre")
            for key, _ in sequence:
                expect(diff).to_contain_text(key)
            self.assertEqual(
                (studio / "app.py").read_bytes(), baseline["app.py"].encode()
            )
            dialog.get_by_role("checkbox").check()
            dialog.get_by_role("button", name="Save page change").press("Enter")
            expect(dialog).to_be_hidden()
        self.assertEqual(source(studio), source(code))
        self.diagnostics(studio, [])
        self.verify_renamed(studio)

    def verify_renamed(self, root):
        with (
            server(root, self.hug, "dev", "app.py", python=self.worker) as url,
            self.browser.new_page() as page,
        ):
            page.goto(url.geturl())
            email = page.get_by_label("Email")
            message = page.get_by_label("Message")
            send = page.locator("form").get_by_role("button")
            email.fill(EMAIL)
            message.fill("   ")
            with page.expect_response(lambda r: r.request.method == "POST") as rejected:
                send.press("Enter")
            self.assertEqual(rejected.value.status, 400)
            expect(message).to_have_attribute("aria-invalid", "true")
            self.assertFalse((root / "board.sqlite3").exists())
            message.fill("Original column")
            send.press("Enter")
            expect(page.locator("tbody")).to_contain_text("Original column")
            expect(email).to_have_value(EMAIL)
            expect(message).to_be_focused()
            expect(message).to_have_value("")
            expect(page.locator('.errors,.issue,[aria-invalid="true"]')).to_have_count(
                0
            )
        stored = json.loads(command(root, self.worker, "run", "recent_posts"))["items"]
        self.assertEqual(len(stored), 1)
        self.assertEqual(set(stored[0]), {"created", "text"})
        self.assertEqual(stored[0]["text"], "Original column")


if __name__ == "__main__":
    unittest.main()

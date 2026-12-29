"""Drive the board over the installed dev server, including a second session."""

import os
from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class BoardTests(DevServerTests):
    def start_board(self, *, fail_read=False):
        board = Path(__file__).resolve().parents[1] / "examples/board/board.py"
        # Shorten polling and page size for the test. The failure variant
        # waits for a manual retry so it cannot recover from a background poll.
        source = board.read_text(encoding="utf-8")
        source = source.replace("refresh_every=30", "refresh_every=1").replace(
            "page_size=20", "page_size=1"
        )
        if fail_read:
            source = source.replace("refresh_every=1,", "").replace(
                "    return posts.recent",
                "    from pathlib import Path\n"
                '    if Path("fail-read").exists():\n'
                '        raise RuntimeError("reader unavailable")\n'
                "    return posts.recent",
            )
        self.start_dev(source)

    def open_board(self, scripts, width):
        page = self.browser.new_page(
            java_script_enabled=scripts, viewport={"width": width, "height": 840}
        )
        page.goto(self.url)
        expect(page.locator("main > header, main svg")).to_have_count(0)
        self.assertNotIn(" · hug", page.title())
        expect(page.get_by_role("heading", name="Post board")).to_be_visible()
        return page

    def test_without_scripts(self):
        self.start_board()
        self.exercise(self.open_board(False, 320), False)

    def test_live_correction_keeps_additional_descriptions(self):
        self.start_board()
        page = self.open_board(True, 320)
        email = page.get_by_label("Email")
        # Simulate extra help supplied by a page integration.
        email.evaluate("""field => {
            field.insertAdjacentHTML("afterend",
                '<small id="audience">Private</small><small id="usage">For replies</small>');
            field.setAttribute("aria-describedby", "audience usage");
        }""")
        error = email.get_attribute("id") + "-error"
        for value in ("bad", "still bad"):
            email.fill(value)
            expect(email).to_have_attribute(
                "aria-describedby", f"{error} audience usage"
            )
        email.fill("reader@example.org")
        expect(email).to_have_attribute("aria-describedby", "audience usage")
        expect(email).to_have_accessible_description("Private For replies")

    def test_live_email_hint_matches_server(self):
        self.start_board()
        page = self.open_board(True, 320)
        errors = []
        page.on("pageerror", lambda event: errors.append(event))
        email = page.get_by_label("Email")
        submit = page.get_by_role("button", name="Create Post")
        longest = "a@" + ("b" * 63 + ".") * 3 + "c" * 60
        # Leave Text blank so the server checks each address without writing.
        for address, valid in (
            ("ada..m@example.org", False),
            ("ada.m+test@example.org", True),
            (".ada@example.org", False),
            ("ada.@example.org", False),
            ("missing-host", False),
            ("ada@", False),
            ("ada@example.org@extra", False),
            ("ada@localhost", False),
            ("ada@-example.org", False),
            ("ada@" + "x" * 64 + ".org", False),
            ("a" * 64 + "@example.org", True),
            ("a" * 65 + "@example.org", False),
            (longest, True),
            (longest + "c", False),
        ):
            with self.subTest(address=address):
                email.fill(address)
                self.assertEqual(
                    email.get_attribute("aria-invalid") == "true", not valid
                )
                with page.expect_response(lambda r: r.request.method == "POST") as sent:
                    submit.click()
                self.assertEqual(sent.value.status, 400)
                self.assertEqual(
                    'data-code="invalid_email"' in sent.value.text(), not valid
                )
                expect(
                    page.get_by_role("region", name="Check your submission")
                ).to_be_focused()
        self.assertEqual(errors, [])
        self.assertFalse((self.root / "board.sqlite3").exists())

    def test_retry_after_save_only_reads(self):
        self.start_board(fail_read=True)
        page = self.open_board(True, 320)
        page.get_by_label("Email").fill("reader@example.org")
        page.get_by_label("Text").fill("Saved once")
        failure = self.root / "fail-read"
        failure.touch()
        writes = []
        page.on(
            "request",
            lambda req: writes.append(req.url) if req.method == "POST" else None,
        )
        page.get_by_role("button", name="Create Post").click()
        expect(page.locator("[data-success]")).to_have_text("Saved.")
        expect(page.get_by_role("status").filter(has_text="Saved.")).to_have_count(1)
        expect(page.locator(".announce")).to_have_text("Saved.")
        retry = page.get_by_role("link", name="Retry")
        expect(retry).to_be_visible()
        failure.unlink()
        page.get_by_label("Text").fill("Another draft")
        retry.click()
        expect(page.get_by_role("table")).to_contain_text("Saved once")
        expect(page.get_by_label("Text")).to_have_value("Another draft")
        self.assertEqual(writes, [self.url])

    def test_paging_focus_survives_delayed_successful_polls(self):
        self.start_board()
        page = self.open_board(True, 320)
        table = page.get_by_role("table")
        page.get_by_label("Email").fill("reader@example.org")
        draft = page.get_by_label("Text")
        for message in ("First post", "Second post"):
            draft.fill(message)
            page.get_by_role("button", name="Create Post").click()
            expect(table).to_contain_text(message)
        draft.fill("Still editing")

        for label, destination in (("Older", "First post"), ("Newest", "Second post")):
            link = page.get_by_role("link", name=label)
            link.focus()
            # Delay one real table response. Release it only after verifying
            # the polling request has left keyboard focus on the link.
            page.evaluate("""() => {
                const send = window.fetch;
                window.release = null;
                window.fetch = async (...args) => {
                    window.fetch = send;
                    const response = await send(...args);
                    if (response.ok && args[1].headers["X-Hug-Table"]) {
                        await new Promise(resolve => { window.release = resolve; });
                    }
                    return response;
                };
            }""")
            page.wait_for_function("() => !!window.release", timeout=5000)
            expect(link).to_be_focused()
            previous = link.element_handle()
            page.evaluate("window.release()")
            page.wait_for_function("node => !node.isConnected", arg=previous)
            expect(link).to_be_focused()
            page.keyboard.press("Enter")
            expect(table).to_contain_text(destination)
            expect(draft).to_have_value("Still editing")

    def test_two_sessions(self):
        self.start_board()
        author = self.open_board(True, 960)
        reader = self.open_board(True, 320)
        draft = reader.get_by_label("Text")
        draft.fill("Still editing")
        self.exercise(author, True)
        expect(reader.get_by_role("table")).to_contain_text("First post")
        expect(draft).to_have_value("Still editing")
        expect(draft).to_be_focused()
        expect(reader.get_by_label("Email")).to_have_value("")
        author.get_by_label("Email").fill("reader@example.org")
        author.get_by_label("Text").fill("Second post")
        author.get_by_role("button", name="Create Post").click()
        expect(reader.get_by_role("table")).to_contain_text("Second post")
        reader.get_by_role("link", name="Older").click()
        table = reader.get_by_role("table")
        expect(table).to_contain_text("First post")
        with reader.expect_response(
            lambda response: "x-hug-table" in response.request.headers
        ):
            pass
        expect(table).to_contain_text("First post")
        expect(draft).to_have_value("Still editing")
        reader.get_by_role("link", name="Newest").click()
        expect(table).to_contain_text("Second post")
        expect(draft).to_have_value("Still editing")

    def exercise(self, page, scripts):
        email = page.get_by_label("Email")
        text = page.get_by_label("Text")
        action = page.get_by_role("button", name="Create Post")
        email.fill("invalid")
        text.fill("   ")
        if scripts:
            expect(email).to_have_attribute("aria-invalid", "true")
            expect(text).to_have_attribute("aria-invalid", "true")
        with page.expect_response(
            lambda response: response.request.method == "POST"
        ) as invalid:
            action.click()
        self.assertEqual(invalid.value.status, 400)
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(summary.get_by_role("link")).to_have_count(2)
        expect(page.get_by_role("table")).to_have_count(0)
        email.fill("reader@example.org")
        text.fill("First post")
        with page.expect_response(
            lambda response: response.request.method == "POST"
        ) as saved:
            action.click()
        self.assertEqual(saved.value.status, 303)
        expect(page.get_by_role("table")).to_contain_text("First post")
        expect(email).to_have_value("reader@example.org")
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(text).not_to_have_attribute("aria-invalid", "true")
        expect(summary).to_have_count(0)
        self.assertNotIn("reader@example.org", page.get_by_role("table").inner_text())
        self.assertLessEqual(
            page.evaluate("document.documentElement.scrollWidth"),
            page.viewport_size["width"],
        )
        if path := os.environ.get("HUG_SCREENSHOTS"):
            page.screenshot(
                path=Path(path) / f"board-{page.viewport_size['width']}.png",
                full_page=True,
            )
        page.reload()
        expect(page.get_by_role("table")).to_contain_text("First post")
        expect(page.get_by_role("link", name="Older")).to_have_count(0)

    def test_no_script_reader_can_check_updates_without_sending_a_draft(self):
        self.start_board()
        author = self.open_board(False, 960)
        reader = self.open_board(False, 320)
        seen = []
        reader.context.on(
            "request", lambda r: seen.append((r.method, r.url, r.post_data))
        )
        reader.get_by_label("Email").fill("draft@example.org")
        draft = reader.get_by_label("Text")
        draft.fill("My unsent draft")
        author.get_by_label("Email").fill("writer@example.org")
        author.get_by_label("Text").fill("Published")
        author.get_by_role("button", name="Create Post").click()
        expect(author.get_by_role("table")).to_contain_text("Published")
        with reader.context.expect_page() as popup:
            reader.get_by_role("link", name="Check updates in a new tab").click()
        updated = popup.value
        expect(updated.get_by_role("table")).to_contain_text("Published")
        expect(updated.get_by_label("Text")).to_have_value("")
        expect(updated.get_by_label("Email")).to_have_value("")
        updated.close()
        expect(draft).to_have_value("My unsent draft")
        self.assertTrue(seen)
        for method, url, body in seen:
            self.assertEqual(method, "GET")
            self.assertNotIn("draft", url)
            self.assertIsNone(body)
        reader.get_by_role("button", name="Create Post").click()
        expect(reader.get_by_role("table")).to_contain_text("My unsent draft")

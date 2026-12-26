"""Real loopback watcher checks with observable timers and deliberate request races."""

import os
import sys
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, TRIPWIRE, Project, server

# Record only operation names and delays. Keep genuine timers, requests,
# responses and application state. Hold one request for race coverage.
OBSERVE = """
window.delays = [];
window.requests = [];
const schedule = window.setTimeout.bind(window);
window.setTimeout = (callback, ms, ...args) => {
    if (callback.name === "watch") delays.push(ms);
    return schedule(callback, ms, ...args);
};
const originalFetch = window.fetch.bind(window);
window.fetch = async (url, options) => {
    if (url === "/api") {
        const { op } = JSON.parse(options.body);
        requests.push(op);
        if (op === window.hold) {
            window.hold = null;
            await new Promise(resolve => window.resume = resolve);
            window.resume = null;
        }
    }
    return originalFetch(url, options);
};
"""


class Watch(Project):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = getattr(
            cls.playwright, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.source.write_bytes(TRIPWIRE)
        url = self.enterContext(
            server(
                self.project, HUG, "design", NAME, "--no-open", python=sys.executable
            )
        )
        self.page = p = self.browser.new_page()
        self.addCleanup(p.close)
        p.set_default_timeout(6000)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        p.on("pageerror", lambda error: errors.append(str(error)))
        p.add_init_script(OBSERVE)
        p.goto(url.geturl())
        self.label = p.locator("#prop-label")
        expect(self.label).to_have_value("Weight")

    def tearDown(self):
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def wake(self):
        self.page.evaluate("window.dispatchEvent(new Event('focus'))")

    def test_idle_backoff_broken_preview_and_recovery(self):
        p = self.page
        p.wait_for_function("() => delays.includes(1600)")
        self.assertEqual(p.evaluate("delays.slice(-4)"), [300, 600, 1200, 1600])
        self.assertEqual(p.evaluate("requests.filter(x=>x==='open').length"), 1)
        p.evaluate("requests.length = delays.length = 0")
        self.source.write_bytes(b"def calculate_shipping(:\n")
        self.wake()
        expect(p.locator("#problem")).to_contain_text("Preview out of date")
        expect(p.locator("#run")).to_be_disabled()
        p.wait_for_function("() => delays.includes(600)")
        self.assertEqual(p.evaluate("requests.filter(x=>x==='open').length"), 1)
        expect(self.label).to_have_value("Weight")
        self.source.write_bytes(TRIPWIRE.replace(b"weight", b"height"))
        expect(self.label).to_have_value("Height")
        expect(p.locator("#notice")).to_be_hidden()
        expect(p.locator("#run")).to_be_enabled()
        self.assertIn(150, p.evaluate("delays"))

    def test_canceled_review_cannot_replace_the_project_picker(self):
        p = self.page
        self.label.fill("Mass in kilograms")
        p.evaluate("window.hold = 'review'")
        p.keyboard.press("Control+s")
        p.wait_for_function("() => typeof window.resume === 'function'")
        modal = p.get_by_role("dialog")
        expect(modal.get_by_role("button", name="Back to design")).to_be_focused()
        p.keyboard.press("Escape")
        expect(self.label).to_be_focused()
        p.locator("#project").click()
        search = modal.get_by_role("searchbox")
        search.fill("shipping")
        with p.expect_response(
            lambda r: (
                r.url.endswith("/api") and '"review"' in (r.request.post_data or "")
            )
        ) as response:
            p.evaluate("window.resume()")
        self.assertTrue(response.value.ok)
        response.value.finished()
        p.evaluate("() => new Promise(resolve => requestAnimationFrame(resolve))")
        expect(search).to_be_focused()
        expect(search).to_have_value("shipping")
        expect(modal.get_by_role("button", name="Save changes")).to_have_count(0)
        p.keyboard.press("Escape")
        expect(self.label).to_have_value("Mass in kilograms")

    def test_canceled_reapply_keeps_the_conflict_and_new_dialog(self):
        p = self.page
        self.label.fill("Mass in kilograms")
        expect(
            p.frame_locator("#preview")
            .get_by_text("Mass in kilograms", exact=False)
            .first
        ).to_be_visible()
        self.source.write_bytes(b"# edited elsewhere\n" + TRIPWIRE)
        self.wake()
        p.locator("#compare").click()
        modal = p.get_by_role("dialog")
        p.evaluate("window.hold = 'preview'")
        modal.get_by_role("button", name="Reapply and review").click()
        p.wait_for_function("() => typeof window.resume === 'function'")
        p.keyboard.press("Escape")
        p.locator("#project").click()
        search = modal.get_by_role("searchbox")
        search.fill("shipping")
        with p.expect_response(
            lambda r: (
                r.url.endswith("/api") and '"preview"' in (r.request.post_data or "")
            )
        ) as response:
            p.evaluate("window.resume()")
        self.assertTrue(response.value.ok)
        response.value.finished()
        p.evaluate("() => new Promise(resolve => requestAnimationFrame(resolve))")
        expect(search).to_be_focused()
        expect(search).to_have_value("shipping")
        p.keyboard.press("Escape")
        expect(p.locator("#compare")).to_be_visible()
        expect(self.label).to_have_value("Mass in kilograms")

    def test_escape_during_rescan_keeps_later_picker_usable(self):
        p = self.page
        self.label.fill("Mass in kilograms")
        p.evaluate("window.hold = 'rescan'")
        p.locator("#project").click()
        modal = p.get_by_role("dialog")
        refresh = modal.get_by_role("button", name="Refresh list")
        refresh.click()
        p.wait_for_function("() => typeof window.resume === 'function'")
        expect(refresh).to_be_disabled()
        p.keyboard.press("Escape")
        p.locator("#project").click()
        search = modal.get_by_role("searchbox")
        search.fill("shipping")
        with p.expect_response(
            lambda r: (
                r.url.endswith("/api") and '"rescan"' in (r.request.post_data or "")
            )
        ):
            p.evaluate("window.resume()")
        expect(search).to_have_value("shipping")
        expect(refresh).to_be_enabled()
        expect(modal.get_by_role("button", name="New function")).to_be_enabled()
        expect(modal.get_by_role("status")).to_contain_text("Refresh after")
        p.keyboard.press("Escape")
        expect(self.label).to_have_value("Mass in kilograms")
        expect(p.locator("#status")).to_have_text("Unsaved changes")

    def test_overlapping_focus_events_share_one_pending_check(self):
        p = self.page
        p.evaluate("requests.length = 0; window.hold = 'status'")
        self.wake()
        p.wait_for_function("() => typeof window.resume === 'function'")
        for _ in range(3):
            self.wake()
        self.assertEqual(p.evaluate("requests"), ["status"])
        p.evaluate("window.resume()")
        p.wait_for_function("() => requests.length >= 2")
        self.assertEqual(p.evaluate("requests.slice(0,2)"), ["status", "status"])
        expect(self.label).to_have_value("Weight")

    def test_same_timestamp_edit_does_not_replace_newer_draft(self):
        p = self.page
        p.evaluate("window.hold = 'open'")
        stamp = self.source.stat()
        edited = TRIPWIRE.replace(b"weight", b"height")
        self.source.write_bytes(edited)
        os.utime(self.source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.wake()
        p.wait_for_function("() => typeof window.resume === 'function'")
        self.label.fill("Mass (kg)")
        p.evaluate("window.resume()")
        expect(p.locator("#compare")).to_be_visible()
        expect(self.label).to_have_value("Mass (kg)")
        self.assertEqual(self.source.read_bytes(), edited)
        self.source.write_bytes(TRIPWIRE)
        self.wake()
        expect(p.locator("#compare")).to_be_hidden()
        expect(self.label).to_have_value("Mass (kg)")
        expect(p.locator("#status")).to_have_text("Unsaved changes")


if __name__ == "__main__":
    unittest.main()

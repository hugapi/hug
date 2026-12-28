"""Rehearse install metadata, a disconnected launch and recovery."""

from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect

from dev_server import DevServerTests


class Install(DevServerTests):
    def test_offline_launch(self):
        self.start_dev("""
import hug
hug.pwa("Clay workshop", offline=True)
@hug.page("/")
def home():
    return hug.column(hug.heading("Workshop records"), hug.form(save))

def save(note: str):
    return note
""")
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(6000)
        # Firefox can still reach loopback in Playwright's offline mode.
        # Drop the actual connection instead, keeping the same app origin.
        host = urlsplit(self.url).netloc
        disconnected = Event()
        writes = []

        class Relay(BaseHTTPRequestHandler):
            def do_POST(self):
                writes.append(self.path)
                self.close_connection = True

            def do_GET(self):
                if disconnected.is_set():
                    self.close_connection = True
                    return
                upstream = HTTPConnection(host, timeout=5)
                try:
                    upstream.request("GET", self.path)
                    result = upstream.getresponse()
                    self.send_response_only(result.status)
                    for key, value in result.getheaders():
                        if key.lower() not in {"connection", "transfer-encoding"}:
                            self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(result.read())
                finally:
                    upstream.close()

        relay = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Relay))
        Thread(target=relay.serve_forever, daemon=True).start()
        self.addCleanup(relay.shutdown)
        page.goto(f"http://127.0.0.1:{relay.server_port}/")
        expect(page.get_by_role("heading")).to_have_text("Workshop records")
        page.wait_for_function(
            "() => navigator.serviceWorker.getRegistration().then(r => !!r?.active)"
        )
        if self.browser.browser_type.name == "chromium":
            session = context.new_cdp_session(page)
            manifest = session.send("Page.getAppManifest")
            self.assertFalse(manifest["errors"])
            self.assertIn("Clay workshop", manifest["data"])
            self.assertFalse(
                session.send("Page.getInstallabilityErrors")["installabilityErrors"]
            )
        page.reload()
        self.assertTrue(page.evaluate("!!navigator.serviceWorker.controller"))
        self.assertEqual(page.evaluate("caches.keys()"), [])
        disconnected.set()
        failed = page.evaluate(
            """async () => {
                try { await fetch("/", {method:"POST",body:"sample"}); return false }
                catch { return true }
            }"""
        )
        self.assertTrue(failed)
        self.assertEqual(writes, ["/"])
        try:
            page.reload()
            expect(page.get_by_role("heading")).to_have_text("Connection needed")
            self.assertNotIn("Workshop records", page.content())
            self.assertEqual(page.evaluate("caches.keys()"), [])
        finally:
            disconnected.clear()
        page.get_by_role("link", name="Try again").click()
        expect(page.get_by_role("heading")).to_have_text("Workshop records")
        self.assertEqual(writes, ["/"])
        plain = self.browser.new_page(java_script_enabled=False)
        self.addCleanup(plain.close)
        plain.goto(self.url)
        expect(plain.get_by_role("heading")).to_have_text("Workshop records")

"""Inspect the browser accessibility tree. Linux AT-SPI is independently opt-in."""

import os
import secrets
import select
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import browser_name

if __package__:
    from . import test_shipping, test_tracker
else:
    import test_shipping
    import test_tracker

PROJECT = test_shipping.PROJECT
READER = os.environ.get("HUG_ATSPI_PYTHON")
NATIVE = browser_name() == "firefox" and bool(READER)


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)


def isolated_bus(test):
    # No session inheritance, service autostart or real desktop applications.
    home = Path(
        test.enterContext(tempfile.TemporaryDirectory(prefix="hug-at-", dir="/tmp"))
    )
    runtime = home / "run"
    runtime.mkdir(mode=0o700)
    bus = f"unix:path={runtime}/hug-test-bus"
    test.enterContext(
        patch.dict(
            os.environ,
            HOME=str(home),
            XDG_RUNTIME_DIR=str(runtime),
            XDG_CONFIG_HOME=str(home / "config"),
            XDG_DATA_HOME=str(home / "data"),
            XDG_CACHE_HOME=str(home / "cache"),
            GSETTINGS_BACKEND="memory",
            DBUS_SESSION_BUS_ADDRESS=bus,
            AT_SPI_BUS_ADDRESS=bus,
            NO_AT_BRIDGE="0",
        )
    )
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
        os.environ.pop(name, None)
    config = home / "bus.conf"
    config.write_text(
        f"<busconfig><type>session</type><listen>{bus}</listen>"
        '<policy context="default"><allow send_destination="*"/>'
        '<allow receive_sender="*"/><allow own="*"/></policy></busconfig>',
        encoding="utf-8",
    )
    daemon = subprocess.Popen(
        ["dbus-daemon", "--nofork", "--print-address", f"--config-file={config}"],
        stdout=subprocess.PIPE,
    )
    test.addCleanup(daemon.stdout.close)
    test.addCleanup(stop, daemon)
    test.assertTrue(daemon.stdout.readline().startswith(bus.encode()))
    registry = subprocess.Popen(
        ["/usr/libexec/at-spi2-registryd"], stdout=subprocess.DEVNULL
    )
    test.addCleanup(stop, registry)


def reader(mode):
    return [READER, "-IB", PROJECT / "research/access-tree.py", mode]


def tree(page):
    session = page.context.new_cdp_session(page)
    try:
        return [
            (
                n["role"]["value"],
                n["name"]["value"],
                {
                    "description": n.get("description", {}).get("value"),
                    **{
                        prop["name"]: prop["value"].get("value")
                        for prop in n["properties"]
                    },
                },
            )
            for n in session.send("Accessibility.getFullAXTree")["nodes"]
            if not n["ignored"]
        ]
    finally:
        session.detach()


def node(nodes, role, name):
    (result,) = [props for r, n, props in nodes if (r, n.strip()) == (role, name)]
    return result


@unittest.skipUnless(
    browser_name() == "chromium" or NATIVE,
    "Chromium CDP or isolated Linux Firefox AT-SPI",
)
class AccessTreeTests(unittest.TestCase):
    def setUp(self):
        if NATIVE:
            isolated_bus(self)
        playwright = self.enterContext(sync_playwright())
        self.browser = self.enterContext(
            playwright.firefox.launch(
                firefox_user_prefs={"accessibility.force_disabled": -1}
            )
            if NATIVE
            else playwright.chromium.launch()
        )

    def test_field_error(self):
        with test_shipping.shipping_server() as url:
            page = self.browser.new_page(java_script_enabled=False)
            page.goto(url)
            page.keyboard.press("Tab")
            if NATIVE:
                subprocess.run(reader("start"), check=True, timeout=10)
            else:
                field = node(tree(page), "textbox", "Weight")
                self.assertTrue(field["focused"] and field["required"])
                self.assertEqual(field["invalid"], "false")
            page.keyboard.press("Enter")
            expect(
                page.get_by_role("region", name="Check your submission")
            ).to_be_focused()
            if NATIVE:
                subprocess.run(reader("error"), check=True, timeout=10)
                return
            nodes = tree(page)
            self.assertTrue(node(nodes, "region", "Check your submission")["focused"])
            field = node(nodes, "textbox", "Weight")
            self.assertEqual(field["description"], "Weight is required.")
            self.assertEqual(field["describedby"], "hug-field-weight-error")
            self.assertEqual(field["invalid"], "true")
            self.assertTrue(field["required"])

    def test_denial(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("issues.py", "tracker.py"):
            shutil.copy(PROJECT / "examples/issues" / name, root)
        with patch.dict(
            os.environ,
            ISSUES_ADA_TOKEN=secrets.token_hex(32),
            ISSUES_LIN_TOKEN=secrets.token_hex(32),
        ):
            host = self.enterContext(test_tracker.server(root, "tracker.py", dev=True))
        page = self.browser.new_page(java_script_enabled=False)
        self.assertEqual(page.goto(f"http://{host}/").status, 403)
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="Open this page again")).to_be_focused()
        if NATIVE:
            subprocess.run(reader("denied"), check=True, timeout=10)
            return
        nodes = tree(page)
        self.assertEqual(node(nodes, "heading", "Access required")["level"], 1)
        self.assertTrue(node(nodes, "link", "Open this page again")["focused"])
        self.assertFalse({"textbox", "table"} & {r for r, _, _ in nodes})

    def submit_board(self, source, edited):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "board.py").write_text(source, encoding="utf-8")
        cli = subprocess.run(
            ["hug", "run", "create_post", "--help"],
            cwd=root,
            capture_output=True,
            timeout=10,
            check=True,
        ).stdout
        self.assertIn(b"text", cli)
        host = self.enterContext(test_tracker.server(root, "board.py", dev=True))
        page = self.browser.new_page(java_script_enabled=edited)
        page.goto(f"http://{host}/")
        if edited:
            expect(page.locator("textarea")).to_have_attribute("rows", "5")
            expect(page.get_by_role("button", name="Create Post")).to_have_css(
                "background-color", "rgb(36, 92, 144)"
            )
        else:
            expect(page.locator("input[name=text]")).to_have_count(1)
        if edited and NATIVE:
            listener = subprocess.Popen(reader("listen"), stdout=subprocess.PIPE)
            self.addCleanup(listener.stdout.close)
            self.addCleanup(stop, listener)
            self.assertEqual(listener.stdout.readline(), b"ready\n")
        page.keyboard.press("Tab")
        page.keyboard.type("writer@example.org")
        page.keyboard.press("Tab")
        page.keyboard.type("Edited note")
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Create Post")).to_be_focused()
        if edited and NATIVE:
            # Only submit after the platform reports focus. Registration can
            # finish after the first Tab. Repeat focus movement, never the write.
            for _ in range(3):
                if select.select([listener.stdout], [], [], 0.5)[0]:
                    break
                page.keyboard.press("Shift+Tab")
                page.keyboard.press("Tab")
            self.assertEqual(listener.stdout.readline(), b"focused\n")
        with page.expect_request(lambda req: req.method == "POST") as sent:
            page.keyboard.press("Enter")
        expect(page.get_by_role("table")).to_contain_text("Edited note")
        expect(page.get_by_label("Text")).to_be_focused()
        if edited and NATIVE:
            self.assertEqual(listener.wait(timeout=10), 0)
        fields = parse_qs(sent.value.post_data, keep_blank_values=True)
        public = {
            key: value for key, value in fields.items() if not key.startswith("_")
        }
        return page, cli, public

    def test_replaced_control_after_save(self):
        source = (PROJECT / "examples/board/board.py").read_text(encoding="utf-8")
        original, help_before, args = self.submit_board(source, edited=False)
        original.close()
        self.assertEqual(
            args, {"email": ["writer@example.org"], "text": ["Edited note"]}
        )
        changed = source.replace(
            "hug.NonEmpty()", "hug.NonEmpty(), hug.TextArea(rows=5)"
        ).replace("import hug\n", 'import hug\n\nhug.site(accent="#245c90")\n')
        page, help_after, edited = self.submit_board(changed, edited=True)
        self.assertEqual(help_before, help_after)
        self.assertEqual(args, edited)
        if NATIVE:
            subprocess.run(reader("board"), check=True, timeout=10)
            return
        nodes = tree(page)
        text = node(nodes, "textbox", "Text")
        self.assertTrue(text["focused"] and text["multiline"] and text["required"])
        self.assertEqual(text["invalid"], "false")
        self.assertEqual(
            [name for role, name, _ in nodes if role == "columnheader"],
            ["Created", "Text"],
        )
        self.assertEqual(
            [role for role, _, props in nodes if props.get("live") == "polite"],
            ["status"],
        )
        node(nodes, "cell", "Edited note")

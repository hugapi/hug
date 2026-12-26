"""Review scoped preferences in installed studio, then run the chosen trusted module."""

import inspect
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import HUG, api, environment, server

PICKER = "--picker" in sys.argv
PROJECT = "project"
PACKAGE = "delivery/north"
MODULE = PACKAGE + "/tools.py"
OTHER = "delivery/south/tools.py"
QUOTE = "calculate_shipping"
SUM = "sum"
DAYS = "transit_days"
SOURCE = """from pathlib import Path
import os

def _record(action):
    with Path(__file__).with_name("activity").open("a") as log:
        print(action, file=log)

_record("import")

def calculate_shipping(weight: float, international: bool = False):
    _record("quote")
    return weight * (4.5 if international else 1.25)

def sum(number1: int, number2: int) -> int:
    _record("sum")
    return number1 + number2

def transit_days(overnight: bool = False):
    _record("days")
    return 1 if overnight else 3
"""
SIBLING = """from pathlib import Path
Path(__file__).with_name("activity").touch()

def calculate_shipping(weight: float):
    return weight * 9

def sum(number1: int, number2: int):
    return number1 - number2

def untyped(item):
    return item
"""
SETTINGS = b"""[calculate_shipping]
title = "Parcel cost"
button = "Quote"
[sum]
title = "Parcel total"
[transit_days]
title = "Delivery time"
"""
HEADER = b"# preserve this comment\r\n[other]\r\nname = 'Parcel desk'\r\n"
EXPECTED = {
    "grouped": ["Parcel total", "Parcel cost"],
    "sidebar": ["Parcel total", "Delivery time", "Parcel cost"],
    "stack": ["Delivery time", "Parcel cost", "Parcel total"],
}


def _observe():
    """Only included in this synthetic module for the offscreen hug ui trial."""
    import time
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QLineEdit,
        QListWidget,
        QPlainTextEdit,
        QPushButton,
        QWidget,
    )

    app = QApplication.instance()
    try:
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        nav = window.findChild(QListWidget)
        total = window.findChild(QWidget, "sum")
        cost = window.findChild(QWidget, "calculate_shipping")
        days = window.findChild(QWidget, "transit_days")
        if nav:
            assert total.isVisible() and not cost.isVisible()
            names = [nav.item(i).text() for i in range(nav.count())]
        else:
            assert days.y() < cost.y() < total.y()
            names = [form.windowTitle() for form in (days, cost, total)]

        def submit(form, answer):
            button = form.findChild(QPushButton, "submit")
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)
            limit = time.monotonic() + 4
            while time.monotonic() < limit:
                QTest.qWait(10)
                result = form.findChild(QPlainTextEdit, "result")
                if result and result.toPlainText() == answer:
                    return result
            raise AssertionError("Expected result " + answer)

        total.findChild(QLineEdit, "number1").setText("12")
        total.findChild(QLineEdit, "number2").setText("8")
        result = submit(total, "20")
        if nav:
            nav.setFocus()
            QTest.keyClick(nav, Qt.Key.Key_End)
        assert (
            cost.isVisible() and cost.findChild(QPushButton, "submit").text() == "Quote"
        )
        cost.findChild(QLineEdit, "weight").setText("10")
        submit(cost, "12.5")
        cost.findChild(QCheckBox, "international").click()
        submit(cost, "45.0")
        if nav:
            nav.setFocus()
            QTest.keyClick(nav, Qt.Key.Key_Home)
        assert total.isVisible() and result.toPlainText() == "20"
        Path(__file__).with_name("verified").write_text(
            "|".join(names), encoding="utf-8"
        )
    finally:
        app.quit()


def trusted_source():
    return (
        SOURCE
        + "\n"
        + inspect.getsource(_observe)
        + """
if os.getenv("HUG_TEST_OBSERVE") == "offscreen":
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, _observe)
"""
    ).encode()


def native_picker():
    """Drive the installed project selector, including its real reviewed CLI child."""
    import time

    from hug._project_desktop import Project
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    assert app.platformName() == "offscreen"
    root = Path.cwd()
    widget = Project(HUG, root)
    widget.show()

    def ready():
        until = time.monotonic() + 8
        while (not widget.isEnabled() or widget.apps) and time.monotonic() < until:
            QTest.qWait(15)
        assert widget.isEnabled() and not widget.apps, widget.status.text()

    def enter(term):
        widget.search.setFocus()
        widget.search.setText(term)
        QTest.keyClick(widget.search, Qt.Key.Key_Return)
        ready()

    try:
        ready()
        enter("delivery")
        enter("delivery.south")
        widget.search.setText("sum(")
        assert "delivery.south.tools.sum" in widget.review.toPlainText()
        assert not widget.trust.isVisible()
        widget.up.click()
        ready()
        enter("delivery.north")
        enter("delivery.north.tools")
        widget.search.setText("weight")
        assert "delivery.north.tools.calculate_shipping" in widget.review.toPlainText()
        assert not list(root.rglob("activity"))
        assert widget.open_button.text() == "Open " + MODULE
        assert not widget.open_button.isEnabled()
        widget.trust.setFocus()
        QTest.keyClick(widget.trust, Qt.Key.Key_Space)
        assert widget.open_button.isEnabled()
        QTest.keyClick(widget.open_button, Qt.Key.Key_Space)
        ready()
        assert "Closed delivery.north.tools" in widget.status.text(), (
            widget.status.text()
        )
    finally:
        for child in tuple(widget.apps.values()):
            child.kill()
        widget.end_session()
        widget.close()


def web_picker(page, expect):
    def visit(name):
        page.get_by_role("link", name=name, exact=True).press("Enter")

    visit("delivery")
    visit("delivery.south")
    page.locator("summary").filter(has_text="sum(").press("Enter")
    expect(page.locator("details[open]")).to_contain_text("delivery.south.tools.sum")
    visit("delivery")
    visit("delivery.north")
    visit("delivery.north.tools")
    expect(page.get_by_role("navigation", name="Breadcrumb")).to_contain_text(
        "delivery / north / tools"
    )
    assert not list(Path.cwd().rglob("activity"))
    with page.context.expect_page() as opened:
        page.get_by_role("button", name="Trust and open module", exact=True).press(
            "Enter"
        )
    app = opened.value
    app.get_by_role("link", name="Open the application").press("Enter")
    return app


def browser(layout):
    """The browser driver can run in a second interpreter without installing hug."""
    from urllib.parse import urlsplit

    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as tools:
        engine = getattr(tools, os.getenv("GUIBUILDER_BROWSER", "chromium"))
        client = engine.launch()
        page = client.new_page(viewport={"width": 1100, "height": 800})
        page.set_default_timeout(5000)
        url = sys.stdin.read()
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port:
            raise ValueError("Expected the disposable loopback worker.")
        page.goto(url)
        if PICKER:
            page = web_picker(page, expect)
        grouped = layout == "grouped"
        mode = "sidebar" if grouped else layout
        group = page.locator(f'.hug-adaptive[data-layout="{mode}"]')
        expect(group.locator("form[data-hug-form] > h2")).to_have_text(EXPECTED[layout])
        total = page.get_by_role("form", name="Sum", exact=True)
        total.get_by_label("Number1").fill("12")
        total.get_by_label("Number2").fill("8")
        total.get_by_label("Number2").press("Enter")
        expect(total.locator("[data-success] pre")).to_have_text("20")
        nav = page.get_by_role("navigation", name="Functions")
        if mode == "sidebar":
            expect(nav.get_by_role("button")).to_have_text(EXPECTED[layout])
            if grouped:
                expect(nav.locator("h2")).to_have_text(["Billing", "Other tools"])
                expect(group.get_by_text("Delivery time", exact=True)).to_have_count(0)
            nav.get_by_role("button", name="Parcel cost").press("Enter")
        cost = page.get_by_role("form", name="Quote", exact=True)
        cost.get_by_label("Weight").fill("10")
        quote = cost.get_by_role("button", name="Quote")
        quote.press("Space")
        expect(cost.locator("[data-success] pre")).to_have_text("12.5")
        page.set_viewport_size({"width": 360, "height": 720})
        cost.get_by_label("International").check()
        quote.press("Space")
        expect(cost.locator("[data-success] pre")).to_have_text("45.0")
        if mode == "sidebar":
            nav.get_by_role("button", name="Parcel total").press("Enter")
        expect(total.locator("[data-success] pre")).to_have_text("20")
        expect(total.get_by_label("Number2")).to_have_value("8")
        client.close()


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / MODULE
        self.other = self.root / OTHER
        self.layout = self.root / "hug.layout.toml"
        self.presentation = self.source.with_suffix(".hug.toml")
        for path in (self.source, self.other):
            path.parent.mkdir(parents=True)
            path.with_name("__init__.py").touch()
        (self.root / "delivery/__init__.py").touch()
        self.other.with_name("__init__.py").write_text(
            "from .tools import sum\n", encoding="utf-8"
        )
        self.other.write_bytes(SIBLING.encode())
        self.original = trusted_source()
        self.source.write_bytes(self.original)
        self.presentation.write_bytes(SETTINGS)
        self.layout.write_bytes(HEADER)
        self.marker = self.source.with_name("activity")

    def editor(self, scope="."):
        return server(
            self.root, HUG, "design", "--web", "--no-open", scope, python=sys.executable
        )

    def check_source(self):
        self.assertFalse(self.other.with_name("activity").exists())
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(self.presentation.read_bytes(), SETTINGS)
        self.assertTrue(self.layout.read_bytes().startswith(HEADER))

    def run_apps(self, layout):
        self.assertFalse(self.marker.exists())
        self.check_source()
        before = self.layout.read_bytes()
        for host in ("ui", "web"):
            with self.subTest(layout=layout, host=host):
                self.marker.unlink(missing_ok=True)
                if host == "ui":
                    env = dict(
                        environment(sys.executable),
                        QT_QPA_PLATFORM="offscreen",
                        HUG_TEST_OBSERVE="offscreen",
                    )
                    verified = self.source.with_name("verified")
                    verified.unlink(missing_ok=True)
                    command = (
                        [sys.executable, "-IB", __file__, "--native-picker"]
                        if PICKER
                        else [HUG, "ui", MODULE]
                    )
                    result = subprocess.run(
                        command,
                        cwd=self.root,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=20,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(verified.exists(), result.stderr)
                    self.assertEqual(
                        verified.read_text(encoding="utf-8").split("|"),
                        ["Billing", "Parcel total", "Other tools", "Parcel cost"]
                        if layout == "grouped"
                        else EXPECTED[layout],
                    )
                    verified.unlink()
                else:
                    with server(
                        self.root,
                        HUG,
                        "web",
                        "--no-open",
                        "." if PICKER else MODULE,
                        python=sys.executable,
                    ) as url:
                        driver = os.getenv("HUG_STUDIO_BROWSER_PYTHON", sys.executable)
                        subprocess.run(
                            [
                                driver,
                                "-IB",
                                __file__,
                                "--browser",
                                layout,
                                *(["--picker"] if PICKER else []),
                            ],
                            cwd=self.root,
                            input=url.geturl(),
                            text=True,
                            timeout=40,
                            check=True,
                        )
                self.assertEqual(
                    self.marker.read_text().splitlines(),
                    ["import", "sum", "quote", "quote"],
                )
                self.check_source()
                self.assertEqual(self.layout.read_bytes(), before)
        self.marker.unlink(missing_ok=True)

    def view(self, scope):
        view = api(self.url, "adaptive_scope", scope=scope)["adaptive"]
        self.assertEqual(view["scope"], scope)
        self.assertFalse(view["warning"])
        return view

    def save(self, scope, layout, order):
        before = self.layout.read_bytes()
        params = {"scope": scope, "layout": layout, "order": order}
        review = api(self.url, "adaptive_layout", **params)
        self.assertEqual(self.layout.read_bytes(), before)
        self.assertIn("hug.layout.toml", review["diff"])
        self.assertEqual(review["adaptive"]["scope"], scope)
        api(self.url, "adaptive_layout", digest=review["digest"], **params)
        api(self.url, "rescan")
        view = self.view(scope)
        self.assertEqual(view["history"], "undo")
        self.assertEqual(view["preference"], layout)
        self.assertEqual(view["order"], order)
        self.assertEqual(view["entries"], review["adaptive"]["entries"])
        self.assertFalse(self.marker.exists())
        self.check_source()

    def module(self, layout, origin, order, names):
        view = self.view(MODULE)
        self.assertEqual(view["layout"], layout)
        self.assertEqual(
            view["origins"],
            {
                "layout": origin,
                "layout_reason": f"Set by hug.layout.toml to {layout}.",
                "order": order,
                "organization": {"groups": {}, "hidden": []},
            },
        )
        self.assertEqual([e["name"] for e in view["entries"]], names)

    def test_saved_groups_hide_delivery_and_preserve_both_results(self):
        with self.editor() as self.url:
            entries = self.view(MODULE)["entries"]
            ids = {e["name"]: e["target"] for e in entries}
            params = {
                "scope": MODULE,
                "layout": "sidebar",
                "order": [ids[SUM]],
                "organization": {
                    "hidden": [f"{MODULE}:{DAYS}"],
                    "groups": {f"{MODULE}:{SUM}": "Billing"},
                },
            }
            review = api(self.url, "adaptive_layout", **params)
            self.assertEqual(self.layout.read_bytes(), HEADER)
            api(self.url, "adaptive_layout", digest=review["digest"], **params)
        with self.editor() as self.url:
            opened = self.view(MODULE)
            self.assertEqual(opened["sections"], review["adaptive"]["sections"])
            self.assertEqual(
                opened["sections"],
                [
                    {"label": "Billing", "names": [SUM]},
                    {"label": "Other tools", "names": [QUOTE]},
                ],
            )
            self.assertEqual({e["name"] for e in opened["entries"]}, {SUM, QUOTE, DAYS})
            self.assertFalse(self.marker.exists())
        self.run_apps("grouped")

    def test_scopes_conflict_and_trusted_launch(self):
        with self.editor() as self.url:
            view = self.view(PROJECT)
            view_at_open = view["entries"]
            automatic = view["layout"]
            ids = {
                (Path(e["file"]).as_posix(), e["name"]): e["target"]
                for e in view["entries"]
            }
            north, south = ids[MODULE, QUOTE], ids[OTHER, QUOTE]
            self.assertNotEqual(north, south)
            unsupported = next(e for e in view["entries"] if e["name"] == "untyped")
            self.assertFalse(unsupported["eligible"])
            self.assertTrue(unsupported["reason"])
            self.assertEqual(sum(e["name"] == SUM for e in view["entries"]), 2)
            api(self.url, "adaptive_scope", scope="../outside", status=409)
            for scope, id_ in [
                (PACKAGE, south),
                (MODULE, south),
                (PROJECT, unsupported["target"]),
            ]:
                api(
                    self.url,
                    "adaptive_layout",
                    scope=scope,
                    layout="grid",
                    order=[id_],
                    status=409,
                )
            self.assertEqual(self.layout.read_bytes(), HEADER)
            self.save(PROJECT, "grid", [south, north])
            self.save(PACKAGE, "stack", [ids[MODULE, DAYS]])
            self.module("stack", PACKAGE, [PROJECT, PACKAGE], [DAYS, QUOTE, SUM])
            self.assertEqual(self.view(MODULE)["preference"], "inherit")
            inherited = self.layout.read_bytes()
            params = {"scope": MODULE, "layout": "sidebar", "order": [ids[MODULE, SUM]]}
            pending = api(self.url, "adaptive_layout", **params)
            changed = SIBLING.replace("* 9", "* 8").encode()
            self.other.write_bytes(changed)
            api(
                self.url,
                "adaptive_layout",
                digest=pending["digest"],
                status=409,
                **params,
            )
            self.assertEqual(self.layout.read_bytes(), inherited)
            api(self.url, "rescan")
            self.save(**params)
            saved = self.layout.read_bytes()
            data = tomllib.loads(saved.decode())
            self.assertEqual(
                data["project"]["order"], [OTHER + ":" + QUOTE, MODULE + ":" + QUOTE]
            )
            self.assertEqual(data["packages"][PACKAGE]["order"], [MODULE + ":" + DAYS])
            self.assertEqual(data["modules"][MODULE]["order"], [MODULE + ":" + SUM])
            for expected in (inherited, saved):
                review = api(self.url, "adaptive_undo")
                api(self.url, "adaptive_undo", digest=review["digest"])
                self.assertEqual(self.layout.read_bytes(), expected)
            self.assertFalse(self.marker.exists())
            self.check_source()
        with self.editor() as self.url:
            self.module(
                "sidebar", MODULE, [PROJECT, PACKAGE, MODULE], [SUM, DAYS, QUOTE]
            )
        with self.editor(MODULE) as url:
            view = api(url, "project")["adaptive"]
            self.assertEqual(view["scope"], "tools.py")
            self.assertFalse(view["editable"])
            api(url, "adaptive_layout", status=409, **params)
        self.run_apps("sidebar")
        with self.editor() as self.url:
            self.save(MODULE, "inherit", [])
            self.module("stack", PACKAGE, [PROJECT, PACKAGE], [DAYS, QUOTE, SUM])
        self.run_apps("stack")
        with self.editor() as self.url:
            self.save(PACKAGE, "inherit", [])
            self.module("grid", PROJECT, [PROJECT], [QUOTE, SUM, DAYS])
            self.save(PROJECT, "auto", [])
            reset = self.view(PROJECT)
            self.assertEqual(reset["layout"], automatic)
            self.assertEqual(reset["entries"], view_at_open)
        self.assertEqual(self.other.read_bytes(), changed)
        self.assertFalse(self.marker.exists())
        self.check_source()


if __name__ == "__main__":
    if (
        sys.argv[1:2] in (["--browser"], ["--native-picker"])
        and Path(MODULE).read_bytes() != trusted_source()
    ):
        raise RuntimeError("Run the driver only in its generated project.")
    if sys.argv[1:2] == ["--browser"]:
        browser(sys.argv[2])
    elif sys.argv[1:] == ["--native-picker"]:
        native_picker()
    else:
        unittest.main(argv=[s for s in sys.argv if s != "--picker"])

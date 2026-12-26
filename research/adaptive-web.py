"""Rehearse a reviewed browser launch in a disposable 10,000-leaf project."""

import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

ROOT = Path(__file__).resolve().parents[1]
discovery = runpy.run_path(str(ROOT / "benchmarks/adaptive_discovery.py"))
sys.path.insert(0, str(ROOT))
from browser_tests.test_library_browser import library_browser

SOURCE = """
from pathlib import Path

def _log(message):
    with Path(__file__).with_name("events").open("a") as file:
        file.write(message + " ")

_log("import")

def add(first: int, second: int):
    _log("add")
    return first + second

def shipping(weight: float):
    _log("shipping")
    return weight * 1.25

def preview(note: str):
    _log("preview")
    return note

def inactive(value: str):
    _log("inactive")
    return value
"""
SETTINGS = """[modules."tools/g001/m00.py"]
layout = "sidebar"
hidden = ["tools/g001/m00.py:inactive"]
groups = { "tools/g001/m00.py:add" = "Arithmetic", "tools/g001/m00.py:shipping" = "Rates" }
"""


def trust(page, status):
    with (
        page.context.expect_page() as popup,
        page.context.expect_event(
            "response", predicate=lambda r: r.request.method == "POST"
        ) as reply,
    ):
        page.get_by_role("button", name="Trust and open module").press("Enter")
    assert reply.value.status == status
    return popup.value


def exercise(root, browser):
    discovery["generate"](root, 100)
    # Keep unrelated leaves' import traps. Remove the benchmark's eager re-export.
    (root / "tools/__init__.py").write_text("")
    module = root / "tools/g001/m00.py"
    module.write_text(SOURCE)
    log = module.with_name("events")
    settings = root / "hug.layout.toml"
    settings.write_text(SETTINGS)
    with library_browser(".", project=root) as url:
        page = browser.new_page(viewport={"width": 320, "height": 720})
        page.goto(url)
        page.get_by_role("searchbox", name="Search this level").fill("add")
        page.get_by_role("button", name="Search project").press("Enter")
        expect(page.locator("article")).to_have_count(2)
        expect(page.get_by_role("link", name="tools.g000.m00.add")).to_be_visible()
        page.get_by_role("link", name="tools.g001.m00.add").press("Enter")
        expect(page.locator("details[open] summary")).to_have_text(
            "add(first: int, second: int)"
        )
        assert not log.exists() and not list(root.rglob("imported"))

        settings.write_text(SETTINGS.replace("Rates", "Quotes"))
        stale = trust(page, 409)
        stale.get_by_role("link", name="Review the module").press("Enter")
        expect(
            stale.get_by_role("button", name="Trust and open module")
        ).to_be_visible()
        assert not log.exists() and not list(root.rglob("imported"))
        app = trust(stale, 200)
        app.get_by_role("link", name="Open the application").press("Enter")
        expect(app.get_by_role("heading", name="Quotes")).to_be_visible()
        expect(app.locator("form")).to_have_count(3)
        expect(app.locator('form[data-hug-form="inactive"]')).to_have_count(0)
        assert log.read_text().split() == ["import"]

        search = app.get_by_role("searchbox", name="Find a function")
        search.fill("arithmetic")
        search.press("Enter")
        first = app.get_by_label("First")
        expect(first).to_be_focused()
        first.fill("12")
        search.fill("quotes")
        search.press("Enter")
        weight = app.get_by_label("Weight")
        weight.fill("10")
        weight.press("Enter")
        result = app.get_by_text("12.5", exact=True)
        expect(result).to_be_visible()
        search.fill("preview")
        search.press("Enter")
        note = app.get_by_label("Note")
        expect(note).to_be_focused()
        note.fill("draft")
        search.fill("arithmetic")
        search.press("Enter")
        expect(first).to_have_value("12")
        second = app.get_by_label("Second")
        second.fill("8")
        second.press("Enter")
        expect(app.get_by_text("20", exact=True)).to_be_visible()
        search.fill("quotes")
        search.press("Enter")
        expect(result).to_be_visible()
        expect(weight).to_have_value("10")
        search.fill("preview")
        search.press("Enter")
        expect(note).to_have_value("draft")
        assert log.read_text().split() == ["import", "shipping", "add"]
        assert not list(root.rglob("imported"))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run with assertions enabled.")
    os.environ["HUG_PYTHON"] = sys.executable
    print(discovery["artifact"](Path(shutil.which("hug")), Path(sys.argv[1])))
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as playwright,
        launch_browser(playwright) as engine,
    ):
        exercise(Path(directory), engine)
        print(engine.browser_type.name, engine.version, "passed")

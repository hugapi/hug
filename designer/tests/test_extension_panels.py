"""Installed Studio panel catalog, protected API and browser keyboard checks."""

import json
import os
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, TRIPWIRE, api, request, server


def flutter_panels(page, panels, warning):
    # Flutter renders every title and body in one scrollable dialog.
    page.set_default_timeout(15000)
    opener = page.get_by_role("button", name="Extension panels (F8)", exact=True)
    expect(opener).to_be_visible()
    expect(page.get_by_role("heading", name="Calculate Shipping")).to_be_visible()
    # Wait for the editor to take keyboard input after the first paint.
    page.wait_for_function("document.fonts.status === 'loaded'")
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
    )
    page.keyboard.press("F8")
    close = page.get_by_role("button", name="Close", exact=True)
    expect(close).to_be_visible()
    semantics = page.locator("flt-semantics")
    if warning:
        expect(
            semantics.get_by_text("Some panels are unavailable.", exact=False)
        ).to_be_visible()
    elif not panels:
        expect(
            semantics.get_by_text("No extension panels installed.", exact=True)
        ).to_be_visible()
    for title, body in panels:
        expect(semantics.get_by_text(title, exact=True)).to_be_attached()
        expect(semantics.get_by_text(body, exact=True)).to_be_attached()
        if title == "meter-demo · meter_panel":
            assert "<b>Plain</b>" in body and "mcp · meter_double" in body
            assert page.locator("flt-semantics b").count() == 0
        if title == "hug-tasks · task_plans":
            assert "Review a named task plan" in body
    page.set_viewport_size({"width": 320, "height": 640})
    expect(close).to_be_visible()
    page.keyboard.press("Escape")
    expect(close).to_have_count(0)
    expect(opener).to_be_visible()


def exercise(root, meter=None, *, empty=False, warning=False):
    source = root / "shipping.py"
    source.write_bytes(TRIPWIRE)
    with (
        server(
            root,
            HUG,
            "design",
            "calculate_shipping",
            "--web",
            "--no-open",
            python=sys.executable,
        ) as url,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
        browser.new_page() as page,
    ):
        page.set_default_timeout(5000)
        request(
            url,
            "/api",
            '{"op":"extensionpanels"}',
            {"Origin": f"http://{url.netloc}"},
            403,
        )
        flutter = files("hug_studio").joinpath("web/main.dart.js").is_file()
        response = api(
            url, "extensionpanels", status=409 if flutter else 400, target=42
        )
        if flutter:
            assert "Panel requests take no arguments" in response
        catalog = api(url, "extensionpanels")
        if flutter:
            catalog = catalog["result"]
        panels = catalog["panels"]
        if empty:
            assert not panels
        if warning:
            assert catalog["warning"]
        if meter is not None:
            assert ("meter-demo · meter_panel" in dict(panels)) == meter
        assert all("hug_tasks.plans" not in text for _, text in panels)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url.geturl())
        if flutter:
            flutter_panels(page, panels, catalog["warning"])
        else:
            button = page.get_by_role("button", name="Extension panels", exact=True)
            button.focus()
            page.keyboard.press("F8")
            dialog = page.get_by_role("dialog", name="Extension panels")
            expect(dialog).to_be_visible()
            if panels:
                choices = dialog.get_by_role("combobox")
                expect(choices).to_be_focused()
                contents = dialog.get_by_role("region", name="Panel contents")
                for index, (name, text) in enumerate(panels):
                    if index:
                        page.keyboard.press("ArrowDown")
                    expect(choices).to_have_value(name)
                    expect(contents).to_have_text(text)
                    assert contents.locator("*").count() == 0
                    if name == "meter-demo · meter_panel":
                        assert "<b>Plain</b>" in text and "mcp · meter_double" in text
                    if name == "hug-tasks · task_plans":
                        assert "Review a named task plan" in text
                    print("Read", name)
            else:
                expect(dialog).to_contain_text("No extension panels available")
            if catalog["warning"]:
                expect(dialog.get_by_role("alert")).to_contain_text(
                    "hug extensions check"
                )
            if axe := os.environ.get("HUG_AXE_JS"):
                page.evaluate(Path(axe).read_text(encoding="utf-8"))
                violations = page.evaluate(
                    "async()=> (await axe.run('#modal')).violations.map(v=>v.id)"
                )
                assert not violations, violations
            page.set_viewport_size({"width": 320, "height": 640})
            assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
            page.keyboard.press("Escape")
            expect(dialog).not_to_be_visible()
            expect(button).to_be_focused()
            button.click()
            expect(dialog).to_be_visible()
            page.keyboard.press("Escape")
        assert not errors
    assert source.read_bytes() == TRIPWIRE
    assert not (root / "imported").exists()
    assert not (root / "called").exists()


class Panels(unittest.TestCase):
    def test_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            exercise(Path(directory))

    def test_invalid_wheel_text(self):
        from unittest.mock import patch

        from hug import extensions

        from hug_studio.panels import snapshot

        hooks = [
            extensions.Hook("demo", kind, "page", "demo:page")
            for kind in (extensions.Kind.DOCS, extensions.Kind.PANEL)
        ]
        with patch.object(extensions, "inventory", return_value=(hooks, [])):
            for source in ({"page": "bad \ud800"}, RecursionError(), MemoryError()):
                with patch.object(extensions, "documentation", side_effect=[source]):
                    data = json.loads(snapshot())
                    self.assertIn("Panel unavailable", data["panels"][0][1])
            with patch.object(
                extensions, "documentation", return_value={"page": "x" * 262144}
            ):
                self.assertEqual(
                    json.loads(snapshot()), {"panels": [], "warning": True}
                )

    def test_disabled(self):
        from importlib.metadata import entry_points

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            disabled = [ep.name for ep in entry_points(group="hug.extensions")]
            (root / "pyproject.toml").write_text(
                "[tool.hug.extensions]\ndisabled=" + json.dumps(disabled)
            )
            exercise(root, empty=True)

    def test_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").write_text(
                '[tool.hug.extensions]\nenabled=["absent-panel-example"]'
            )
            exercise(root, warning=True)


if __name__ == "__main__":
    if sys.argv[1:] in (["--meter"], ["--removed"]):
        with tempfile.TemporaryDirectory() as directory:
            exercise(Path(directory), meter=sys.argv[1] == "--meter")
    else:
        unittest.main()

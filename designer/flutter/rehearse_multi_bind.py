"""Exercise a blank multi-form sketch with a disposable Python editor."""

import argparse
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_bind import STUB, previews, save, sketch, typed_form
from rehearse_blank import Collection, adapter
from rehearse_visual import click, exchange, pick, safe

FILE = "actions.py"
BLANK = (
    STUB
    + "\n\ndef stock(\n    *,\n    paper: str,\n):\n    raise NotImplementedError\n"
)
IMPLEMENTED = BLANK.replace(
    "raise NotImplementedError", 'return f"{sheets * 3} credits"', 1
).replace("raise NotImplementedError", 'return f"Paper: {paper}"')


def approve(page, label):
    expect(button(page, label)).to_be_disabled()
    page.get_by_role("checkbox", name="I ").dispatch_event("click")
    click(page, label)


def generate(page, source):
    click(page, "Bind Python")
    click(page, "New Python module")
    with exchange(page, "op", "sketch_functions") as review:
        click(page, "Review functions")
    assert review.value.json()["result"]["diff"].count("raise NotImplementedError") == 2
    click(page, "Cancel")
    assert not source.exists()
    click(page, "Review functions")
    approve(page, "Save functions")
    expect(button(page, "Locate stock")).to_be_enabled()
    assert source.read_text() == BLANK, repr(source.read_text())
    click(page, "Undo creation")
    approve(page, "Remove module")
    expect(button(page, "Redo creation")).to_be_enabled()
    assert not source.exists()
    click(page, "Return to sketch")
    click(page, "Bind Python")
    click(page, "New Python module")
    click(page, "Review functions")
    expect(button(page, "Save functions")).to_be_disabled()
    assert "Saving replaces Undo or Redo" in safe(page)
    click(page, "Cancel")
    expect(button(page, "Review functions")).to_be_enabled()
    click(page, "Cancel")
    click(page, "Generated functions")
    click(page, "Redo creation")
    approve(page, "Restore module")
    expect(button(page, "Locate price")).to_be_enabled()
    assert source.read_text() == BLANK
    with exchange(page, "op", "location") as found:
        click(page, "Locate price")
    assert found.value.json()["result"]["line"] == 5, found.value.json()
    with exchange(page, "op", "jump") as opened:
        click(page, "Open in Vim")
    assert opened.value.json()["result"]["opened"], opened.value.json()
    deadline = time.monotonic() + 5
    while source.read_text() != IMPLEMENTED:
        if time.monotonic() > deadline:
            raise AssertionError("Fixture editor did not implement the module")
        time.sleep(0.02)
    click(page, "Close")
    with exchange(page, "op", "sketch_functions_undo") as changed:
        click(page, "Undo creation")
    assert not changed.value.json().get("ok") and source.read_text() == IMPLEMENTED
    click(page, "Return to sketch")


def trial(root, browser, studio, app):
    root.mkdir()
    source = root / FILE
    command = [studio, "hug", "design", "--web", "--no-open", "."]
    with (
        adapter(root, Collection(FILE, "Studio", "price", BLANK, IMPLEMENTED)),
        visit(browser, root, command) as page,
    ):
        sketch(page, root)
        typed_form(page, root)
        button(page, "Select price").first.dispatch_event("click")
        click(page, "Add another form")
        enter(page, "Function name", "stock")
        enter(page, "Input 1 name", "paper")
        click(page, "Add to sketch")
        expect(button(page, "Select stock")).to_have_count(2)
        expect(button(page, "Select price")).to_have_count(2)
        assert not list(root.iterdir())
        generate(page, source)
        click(page, "Bind Python")
        expect(button(page, "Preview bindings")).to_be_disabled()
        pick(page, "Form 1", "actions.py:stock")
        pick(page, "Form 2", "actions.py:price")
        click(page, "Preview bindings")
        expect(
            page.get_by_text("Match each public input", exact=False).first
        ).to_be_attached()
        expect(button(page, "Preview bindings")).to_be_enabled()
        assert not (root / "hug.layout.toml").exists()
        pick(page, "Form 1", "Swap with actions.py:price")
        click(page, "Preview bindings")
        previews(page, True)
        saved = save(page, source, IMPLEMENTED.encode())
        blocks = tomllib.loads(saved.decode())["visual"][FILE]["blocks"]
        assert [b["target"] for b in blocks if b["kind"] == "tool"] == [
            "actions.py:price",
            "actions.py:stock",
        ]
        assert "signature" not in saved.decode()
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1560, "height": 1380})
        previews(page, True)
        safe(page)
    with visit(browser, root, [app, "hug", "web", "--no-open", FILE]) as page:
        for field, value, submit, expected in [
            ("Sheets", "7", "Price", "21 credits"),
            ("Paper", "Maple", "Stock", "Paper: Maple"),
        ]:
            enter(page, field, value)
            with exchange(page, "action", "submit") as sent:
                button(page, submit).click()
            assert sent.value.json()["result"] == expected
        assert "21 credits" in safe(page)
    assert source.read_bytes() == IMPLEMENTED.encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            trial(
                Path(folder) / "project",
                browser,
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified two bindings, undo, conflict, editor, reopen and both standalone actions."
    )

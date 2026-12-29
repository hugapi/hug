"""Design the real workshop form, then submit and reopen it with only Hug.

Like rehearse_visual.py, this uses two local wrappers that accept hug followed by
the command arguments. All files and all entries belong to a disposable copy.
"""

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, compare, exchange, pick, safe

MODULE = "file.py"
WRITER = "file.py:record"
READER = "file.py:recent"
PROMPT = "Save this task in the workshop notebook?"
BEHAVIOR = {
    "confirmation": PROMPT,
    "focus_on_success": "task.title",
    "clear_on_success": ["task.title", "task.notes"],
}
STYLE = {"web+wide": {"scale": 150}}
TITLE = "Replace belt"
NOTE = "Spare in drawer B"


def fixture(root):
    original = (HERE.parents[1] / "examples" / "workshop_records" / MODULE).read_bytes()
    # The fixture's own SQLite store, validation, save, generated date and
    # refresh registration stay untouched. The marker detects premature import.
    sentinel = b'from pathlib import Path as _Path\n_Path("imported").touch()\n'
    imports = b"from dataclasses import"
    assert original.count(imports) == 1
    file = original.replace(imports, sentinel + b"\n" + imports)
    (root / MODULE).write_bytes(file)
    return file


def form_settings(page):
    click(page, "Record Form")
    click(page, "Form behavior")
    enter(page, "Confirmation (optional)", PROMPT)
    pick(page, "Focus after success", "task.title")
    for field in BEHAVIOR["clear_on_success"]:
        item = page.get_by_role("checkbox", name="Clear " + field)
        item.dispatch_event("click")
        expect(item).to_be_checked()
    expect(page.get_by_role("checkbox", name="Clear task.created")).to_have_count(0)
    expect(page.get_by_role("checkbox", name="Clear task.station")).not_to_be_checked()
    expect(button(page, "Focus after success task.title")).to_be_attached()


def style(page):
    click(page, "Application style")
    click(page, "Style file.py · All platforms")
    click(page, "Target filters")
    pick(page, "Renderer Any", "Web")
    pick(page, "Width Any", "Wide")
    pick(page, "Text size", "Text size 150%")
    expect(button(page, "Reset text size")).to_be_enabled()
    assert "Set by file.py · Web + Wide" in safe(page)


def design(page, root):
    page.set_viewport_size({"width": 1580, "height": 1720})
    expect(button(page, "Review changes")).to_be_disabled()
    compare(page)
    expect(button(page, "Select Record")).to_have_count(2)
    for pane in button(page, "Select Record").all():
        expect(pane.get_by_role("textbox", name="Title (required)")).to_be_disabled()
        expect(pane.get_by_role("textbox", name="Task · Notes")).to_be_disabled()
        expect(button(pane, "Record")).to_be_disabled()
    assert "Check the input annotations" not in safe(page)
    form_settings(page)
    style(page)
    click(page, "Recent Result")
    click(page, "Table")
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    submitted = review.value.request.post_data_json
    assert submitted["visual"]["forms"] == {WRITER: BEHAVIOR}
    assert submitted["visual"]["results"] == {READER: {"shared": {"kind": "table"}}}
    assert submitted["appearance"] == {MODULE: STYLE}
    reply = review.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert PROMPT in safe(page)
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as save:
        click(page, "Save changes")
    assert save.value.request.post_data_json == {**submitted, "digest": reply["digest"]}
    assert save.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    path = root / "hug.layout.toml"
    raw = path.read_bytes()
    assert [
        line[1:] for line in reply["diff"].splitlines()[3:] if line.startswith("+")
    ] == raw.decode().splitlines()
    parsed = tomllib.loads(raw.decode())
    assert parsed["visual"][MODULE]["forms"] == {WRITER: BEHAVIOR}
    assert parsed["appearance"][MODULE]["rules"] == STYLE
    assert parsed["visual"][MODULE]["results"] == submitted["visual"]["results"]
    assert set(root.iterdir()) == {root / MODULE, path}
    return raw


def confirm(page):
    button(page, "Record").click()
    expect(button(page, "Confirm")).to_be_enabled()
    assert PROMPT in safe(page)


def appearance(page):
    # Measure the displayed heading, so a saved but ignored rule fails too.
    heading = page.get_by_role("heading", name="Record", exact=True)
    wide = heading.bounding_box()["height"]
    page.set_viewport_size({"width": 520, "height": 1380})
    expect(heading).not_to_have_css("height", f"{wide:g}px")
    narrow = heading.bounding_box()["height"]
    assert abs(wide - narrow * 1.5) <= 1, (wide, narrow)
    page.set_viewport_size({"width": 1410, "height": 1380})
    expect(heading).to_have_css("height", f"{wide:g}px")


def table(page):
    expect(
        page.get_by_role(
            "row", name="Title Station Minutes Remind Notes Created", exact=True
        )
    ).to_be_attached()
    expect(page.get_by_role("row", name="Title, " + TITLE)).to_have_count(1)
    expect(page.get_by_role("table").get_by_role("row")).to_have_count(2)
    assert NOTE in safe(page)


def app(page, root):
    page.set_viewport_size({"width": 1410, "height": 1380})
    expect(page.get_by_role("group", name="Recent No entries yet.")).to_be_attached()
    assert (root / "imported").exists()
    title = page.get_by_role("textbox", name="Title (required)")
    notes = page.get_by_role("textbox", name="Task · Notes")
    calls = []
    page.on(
        "request",
        lambda req: (
            calls.append(req.post_data_json["action"]) if req.method == "POST" else None
        ),
    )
    enter(page, "Title (required)", TITLE)
    pick(page, "Task · Station", "Lathe")
    enter(page, "Task · Notes", NOTE)
    confirm(page)
    click(page, "Cancel")
    expect(button(page, "Confirm")).to_have_count(0)
    # After dismissing a modal, Flutter attaches each DOM value on focus.
    title.click()
    expect(title).to_be_focused()
    expect(title).to_have_value(TITLE)
    notes.click()
    expect(notes).to_be_focused()
    expect(notes).to_have_value(NOTE)
    assert calls == []
    confirm(page)
    with exchange(page, "action", "read") as read:
        click(page, "Confirm")
    assert read.value.request.post_data_json == {"action": "read", "id": "recent"}
    rows = read.value.json()["rows"]
    assert len(rows) == 1 and rows[0][0:2] == [TITLE, "Lathe"] and rows[0][4] == NOTE
    assert re.match(r"\d{4}-\d\d-\d\d ", rows[0][-1])
    expect(title).to_be_focused()
    expect(title).to_have_value("")
    page.keyboard.type("Next task")
    expect(title).to_have_value("Next task")
    notes.click()
    expect(notes).to_be_focused()
    expect(notes).to_have_value("")
    expect(page.get_by_role("button", name="Lathe")).to_be_attached()
    table(page)
    appearance(page)
    expect(title).to_have_value("Next task")
    assert calls == ["submit", "read"]


def reopen(page):
    table(page)
    pick(page, "Task · Station", "Bench")
    enter(page, "Task · Notes", "Keep this draft")
    confirm(page)
    with exchange(page, "action", "submit") as invalid:
        click(page, "Confirm")
    assert invalid.value.json()["errors"]["task.title"]
    expect(page.get_by_role("textbox", name="Title (required)")).to_be_focused()
    notes = page.get_by_role("textbox", name="Task · Notes")
    notes.click()
    expect(notes).to_have_value("Keep this draft")
    table(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        python = fixture(root)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                layout = design(page, root)
            assert (root / MODULE).read_bytes() == python
            assert not (root / "imported").exists()
            command = [
                args.app_launcher.resolve(),
                "hug",
                "web",
                "--flutter",
                "--no-open",
                MODULE,
            ]
            with visit(browser, root, command) as page:
                app(page, root)
            with visit(browser, root, command) as page:
                page.set_viewport_size({"width": 1410, "height": 1380})
                reopen(page)
            assert (root / MODULE).read_bytes() == python
            assert (root / "hug.layout.toml").read_bytes() == layout
        finally:
            browser.close()
    print(
        "Verified workshop style, confirmation, single save, refresh, clear, focus and a persisted row."
    )


if __name__ == "__main__":
    main()

"""Follow passive and declared refreshes in both directions without importing the project.

Use the installed studio launcher from rehearse.py. The only reviewed save
in this disposable directory excludes the writer from the interface.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import MODULE, canvas, click, exchange, fixture, safe

WRITER = MODULE + ":create_activity"
RESULT = "Show result activities"
FORM = "Show form create_activity"


def writer(page, *, declared=False):
    expect(button(page, RESULT)).to_be_enabled()
    expect(button(page, FORM)).to_have_count(0)
    text = safe(page)
    expect(page.get_by_role("heading", name="Form", exact=True)).to_be_attached()
    assert "On success, refresh activities." in text
    if declared:
        assert "Declared reader · calls activities after success while visible." in text
    else:
        assert "Passive list snapshot · no reader call." in text


def reader(page, *, excluded=False):
    expect(page.get_by_role("heading", name="Result", exact=True)).to_be_attached()
    compact = page.viewport_size["width"] < 600
    if excluded:
        assert "No visible refresh link for activities." in safe(page)
        assert "Restore a linked action to refresh automatically." in safe(page)
        caption = "Sample result · No refresh link detected"
        expect(button(page, FORM)).to_have_count(0)
        assert "Passive list snapshot" not in safe(page)
    else:
        expect(button(page, FORM)).to_be_enabled()
        text = safe(page)
        assert "Automatic refresh after create_activity succeeds." in text
        caption = "Sample result · App reads list when shown"
        assert "Passive list snapshot" in text and "Declared reader" not in text
    expect(button(page, RESULT)).to_have_count(0)
    expect(button(page, "Result target Shared")).to_be_attached()
    if compact:
        page.get_by_role("tab", name="Canvas").dispatch_event("click")
    panes = button(page, "Select Activities result")
    expect(panes).to_have_count(1 if compact else 2)
    for pane in panes.all():
        assert caption in pane.aria_snapshot(), pane.aria_snapshot()
    if compact:
        page.get_by_role("tab", name="Properties").dispatch_event("click")


def follow(page):
    writer(page)
    click(page, RESULT)
    reader(page)
    click(page, FORM)
    writer(page)
    expect(button(page, "Review changes")).to_be_disabled()


def exclude(page, root):
    canvas(page)
    click(page, "Create Activity Form")
    follow(page)
    page.set_viewport_size({"width": 390, "height": 970})
    page.get_by_role("tab", name="Properties").dispatch_event("click")
    follow(page)
    page.get_by_role("tab", name="Layers").dispatch_event("click")
    click(page, "Exclude Create Activity")
    expect(button(page, "Restore Create Activity")).to_be_attached()
    click(page, "Activities Result")
    reader(page, excluded=True)
    page.set_viewport_size({"width": 1450, "height": 1120})
    expect(button(page, "Restore Create Activity")).to_be_attached()
    reader(page, excluded=True)
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    reply = review.value.json()["result"]
    assert WRITER in reply["diff"]
    assert set(root.iterdir()) == {root / MODULE}
    expect(button(page, "Save changes")).to_be_enabled()
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **review.value.request.post_data_json,
        "digest": reply["digest"],
    }
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()


def declared(browser, command):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = fixture(root).replace(
            b"    return _activities",
            b'    _Path("reads").touch()\n    return list(_activities)',
        )
        assert b'_Path("reads")' in source
        source += b"\n\nhug.refresh(activities, after=create_activity)\n"
        (root / MODULE).write_bytes(source)
        with visit(browser, root, command) as page:
            canvas(page)
            click(page, "Activities Result")
            expect(button(page, FORM)).to_be_enabled()
            text = safe(page)
            assert "Declared refresh after create_activity succeeds." in text
            assert "Sample result · App calls reader when shown" in text
            assert "Declared reader" in text and "Passive list snapshot" not in text
            click(page, FORM)
            writer(page, declared=True)
            expect(button(page, "Review changes")).to_be_disabled()
        assert set(root.iterdir()) == {root / MODULE}
        assert (root / MODULE).read_bytes() == source


def trial(browser, launcher):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        original = fixture(root)
        command = [launcher, "hug", "design", "--web", "--no-open", "."]
        declared(browser, command)
        with visit(browser, root, command) as page:
            exclude(page, root)
        layout = root / "hug.layout.toml"
        saved = layout.read_bytes()
        assert tomllib.loads(saved.decode())["modules"][MODULE]["hidden"] == [WRITER]
        with visit(browser, root, command) as page:
            canvas(page)
            click(page, "Activities Result")
            reader(page, excluded=True)
            click(page, "Restore Create Activity")
            click(page, "Activities Result")
            reader(page)
            click(page, "Undo")
            expect(button(page, "Review changes")).to_be_disabled()
            click(page, "Activities Result")
            reader(page, excluded=True)
        # The fixture creates an import marker before any handler can run.
        assert set(root.iterdir()) == {root / MODULE, layout}
        assert (root / MODULE).read_bytes() == original
        assert layout.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        try:
            trial(chromium, args.launcher.resolve())
        finally:
            chromium.close()
    print(
        "Verified bidirectional refresh inspection at two widths, exclusion, reopen and undo without imports."
    )

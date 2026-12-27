"""Hide a paragraph on narrow displays, then restore it through Layers.

Use separate installed studio and app-only launcher wrappers. Only the app
may import this fictional module, and resizing must never send another action.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_reuse import choose, save
from rehearse_visual import HELP, MODULE, canvas, click, exchange, fixture, pick, safe

RESET = "Reset target Show on target"
PARAGRAPH = {"kind": "text", "text": HELP}


def visibility(page, *, hidden=False):
    title = "Hidden · select in Layers to restore" if hidden else "Visible"
    return page.get_by_role(
        "switch",
        name=title + " Presentation only. The content remains in the application.",
        exact=True,
    )


def narrow(page, kind):
    choose(page, "Style " + kind)
    click(page, "Target filters")
    pick(page, "Width Any", "Narrow")
    expect(button(page, "Style target Narrow")).to_be_attached()


def protected(page, kind):
    # Tools, containers and tab destinations retain layout options, but a
    # viewport rule cannot silently remove them from the interface.
    narrow(page, kind)
    expect(button(page, "Reset target Padding")).to_be_attached()
    expect(button(page, RESET)).to_have_count(0)
    expect(visibility(page)).to_have_count(0)


def tab_controls(page):
    click(page, "Insert content")
    click(page, "Tabs")
    protected(page, "tabs")
    click(page, "Add inside tabs")
    page.get_by_role("menuitem", name="Paragraph", exact=True).dispatch_event("click")
    protected(page, "text")
    click(page, "Undo")
    expect(button(page, "Add instructions text")).to_have_count(0)
    click(page, "Undo")
    expect(button(page, "Review changes")).to_be_disabled()


def hide(page, layout):
    canvas(page)
    click(page, "Exclude Export Activity")
    click(page, "Add paragraph")
    enter(page, "Paragraph", HELP)
    shown = button(page, "Select " + HELP)
    expect(shown).to_have_count(2)
    click(page, "Create Activity Form")
    protected(page, "tool")

    click(page, HELP + " text")
    narrow(page, "text")
    visible = visibility(page)
    expect(visible).to_be_checked()
    expect(button(page, RESET)).to_be_disabled()
    visible.dispatch_event("click")
    expect(visibility(page, hidden=True)).to_be_attached()
    expect(visibility(page, hidden=True)).not_to_be_checked()
    expect(button(page, RESET)).to_be_enabled()
    expect(shown).to_have_count(1)
    expect(button(page, "Select Create Activity")).to_have_count(2)
    click(page, "Undo")
    expect(shown).to_have_count(2)
    click(page, "Redo")
    expect(shown).to_have_count(1)
    assert not layout.exists()
    (saved,) = save(page, layout)
    assert saved == {
        **PARAGRAPH,
        "id": saved["id"],
        "variants": {"narrow": {"visible": False}},
    }
    return saved["id"]


def restore(page, layout, block_id):
    canvas(page)
    shown = button(page, "Select " + HELP)
    expect(shown).to_have_count(1)
    page.set_viewport_size({"width": 390, "height": 970})
    expect(page.get_by_role("button", name="Preview 2 size")).to_be_attached()
    expect(shown).to_have_count(0)
    page.get_by_role("tab", name="Layers").dispatch_event("click")
    click(page, HELP + " text")
    choose(page, "Style text")
    pick(page, "Style target Shared", "Narrow")
    expect(visibility(page, hidden=True)).not_to_be_checked()
    click(page, RESET)
    expect(visibility(page)).to_be_checked()
    expect(button(page, RESET)).to_be_disabled()
    page.get_by_role("tab", name="Canvas").dispatch_event("click")
    expect(shown).to_have_count(1)
    page.set_viewport_size({"width": 1450, "height": 1120})
    expect(shown).to_have_count(2)
    (saved,) = save(page, layout)
    assert saved == {**PARAGRAPH, "id": block_id}


def live(browser, app, root, *, hidden):
    calls = root / "calls"
    previous = calls.read_text() if calls.exists() else ""
    command = [app, "hug", "web", "--flutter", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        help_text = page.locator("flt-semantics").get_by_text(HELP, exact=True)
        expect(help_text).to_have_count(1)
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        seen = []
        page.on(
            "request",
            lambda r: (
                seen.append(r.post_data_json["action"]) if r.method == "POST" else None
            ),
        )
        enter(page, "Title (required)", "Fold map")
        enter(page, "Author (required)", "Ari")
        with exchange(page, "action", "read") as refreshed:
            button(page, "Create Activity").click()
        (row,) = refreshed.value.json()["rows"]
        assert row[:2] == ["Fold map", "Ari"]
        expect(page.get_by_role("table")).to_have_count(1)
        enter(page, "Title (required)", "Unsaved draft")
        enter(page, "Author (required)", "Lee")
        for width in (599, 600, 390, 1300):
            page.set_viewport_size({"width": width, "height": 1040})
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            expect(help_text).to_have_count(0 if hidden and width < 600 else 1)
            if width in (390, 1300):
                expect(page.get_by_role("table")).to_have_count(int(width == 1300))
            for name, draft in (("Title", "Unsaved draft"), ("Author", "Lee")):
                expect(
                    page.get_by_role("textbox", name=name + " (required)")
                ).to_have_value(draft)
            text = safe(page)
            assert (
                "Fold map" in text and row[2] in text and "Export Activity" not in text
            )
            assert seen == ["submit", "read"]
        assert calls.read_text() == previous + "saved\n"


def trial(browser, root, studio, app):
    source = fixture(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        block_id = hide(page, layout)
    assert set(root.iterdir()) == {root / MODULE, layout}
    first = layout.read_bytes()
    live(browser, app, root, hidden=True)
    assert layout.read_bytes() == first
    imported = (root / "imported").stat().st_mtime_ns
    with visit(browser, root, [*command, MODULE]) as page:
        restore(page, layout, block_id)
    final = layout.read_bytes()
    assert final != first and b"variants" not in final
    with visit(browser, root, [*command, "."]) as page:
        canvas(page)
        expect(button(page, "Select " + HELP)).to_have_count(2)
        tab_controls(page)
    assert (root / "imported").stat().st_mtime_ns == imported
    live(browser, app, root, hidden=False)
    assert layout.read_bytes() == final
    assert (root / MODULE).read_bytes() == source
    assert not (root / "activities.hug.toml").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(directory),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified narrow visibility, reset from Layers, independent app rendering, retained form drafts and no requests on resize."
    )

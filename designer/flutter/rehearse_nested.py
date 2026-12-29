"""Keep an activity journal in two tabs as new tools appear in its module.

Use launcher wrappers as in rehearse_visual.py. Only the test's own temporary
copy is edited, reloaded and finally executed by the independent app host.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, READER, canvas, click, exchange, fixture, pick, safe

WRITER = MODULE + ":create_activity"
COMPOSE = "Write an entry"
JOURNAL = "Read journal"
TIMELINE = {
    "kind": "timeline",
    "time": "timestamp",
    "title": "title",
    "subtitle": "author",
}
LATER = b"""
def notify_members(message: str) -> str:
    _Path("unexpected-call").touch()
    return message
"""


def nest(page, layer, label):
    click(page, layer)
    expect(button(page, "Nest in previous container")).to_be_enabled()
    enter(page, "Label (optional)", label)
    click(page, "Nest in previous container")
    expect(button(page, "Move to top level")).to_be_enabled()


def design(page, root):
    canvas(page)
    curated = page.get_by_role("switch", name="Curated membership")
    curated.dispatch_event("click")
    expect(curated).to_be_checked()
    click(page, "Exclude Export Activity")
    expect(button(page, "Restore Export Activity")).to_be_attached()
    click(page, "Insert content")
    click(page, "Tabs")
    click(page, "Size & spacing")
    enter(page, "Gap", "12")
    page.keyboard.press("Enter")
    nest(page, "Create Activity Form", COMPOSE)
    nest(page, "Activities Result", JOURNAL)
    click(page, "Timeline")
    click(page, "timestamp")
    expect(button(page, "Date field timestamp")).to_be_attached()
    pick(page, "Title field", "title")
    # Mapping the title adds an origin row. Scroll the inspector to the next role.
    expect(button(page, "Title field title")).to_be_attached()
    page.mouse.move(page.viewport_size["width"] - 105, 610)
    page.mouse.wheel(0, 470)
    pick(page, "Subtitle field", "author")
    expect(button(page, "Subtitle field author")).to_be_attached()
    with exchange(page, "op", "adaptive_layout") as approval:
        click(page, "Review changes")
    expect(button(page, "Save changes")).to_be_enabled()
    reviewed = approval.value.json()["result"]
    proposal = approval.value.request.post_data_json
    assert not proposal["organization"]["hidden"]
    assert proposal["visual"]["members"] == [WRITER, READER]
    assert "timeline" in safe(page)
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **proposal,
        "digest": reviewed["digest"],
    }
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    content = (root / "hug.layout.toml").read_text(encoding="utf-8")
    visual = tomllib.loads(content)["visual"][MODULE]
    assert visual["members"] == [WRITER, READER]
    (tabs,) = visual["blocks"]
    assert tabs["kind"] == "tabs" and tabs["gap"] == 12
    assert [(item["target"], item["label"]) for item in tabs["children"]] == [
        (WRITER, COMPOSE),
        (READER, JOURNAL),
    ]
    assert visual["results"] == {READER: {"shared": TIMELINE}}
    return content


def evolve(page, root, original):
    source = root / MODULE
    assert source.read_bytes() == original
    source.write_bytes(original + LATER)
    with exchange(page, "op", "rescan"):
        click(page, "Refresh from disk")
    restore = button(page, "Restore Notify Members")
    expect(restore).to_be_enabled()
    expect(button(page, "Select Notify Members")).to_have_count(0)
    expect(button(page, "Restore Export Activity")).to_be_enabled()
    # A deliberate inclusion can still be undone without reverting the
    # project change. Stop with the preserved, curated set.
    restore.dispatch_event("click")
    expect(button(page, "Exclude Notify Members")).to_be_enabled()
    expect(button(page, "Review changes")).to_be_enabled()
    click(page, "Undo")
    expect(restore).to_be_enabled()
    expect(button(page, "Review changes")).to_be_disabled()
    assert set(root.iterdir()) == {source, root / "hug.layout.toml"}


def run(page, root):
    page.set_viewport_size({"width": 390, "height": 1000})
    writing = page.get_by_role("checkbox", name=COMPOSE)
    journal = page.get_by_role("checkbox", name=JOURNAL)
    expect(writing).to_be_checked()
    assert (root / "imported").exists()
    assert "Export Activity" not in safe(page) and "Notify Members" not in safe(page)
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    enter(page, "Title (required)", "Map trail")
    journal.click()
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    writing.click()
    # Flutter reattaches its DOM editing control when the tab regains focus.
    title_field = page.get_by_role("textbox", name="Title (required)")
    title_field.click()
    expect(title_field).to_have_value("Map trail")
    enter(page, "Author (required)", "Robin")
    button(page, "Create Activity").click()
    expect(
        page.locator("flt-semantics").get_by_text("Saved.", exact=True)
    ).to_be_attached()
    assert (root / "calls").read_text() == "saved\n"
    assert actions == ["read", "submit"]
    with exchange(page, "action", "read") as read:
        journal.click()
    (row,) = read.value.json()["rows"]
    assert row[:2] == ["Map trail", "Robin"]
    stamp = row[2]
    day = stamp.split()[0]
    # Depending on Flutter semantics merging, the date can have its own
    # heading or be grouped into the label of the whole timeline.
    date = page.get_by_role("heading", name=f"Timestamp, {day}", exact=True)
    timeline = page.get_by_role("banner", name=f"Timestamp, {day} Timestamp, {stamp}")
    expect(date.or_(timeline)).to_be_attached()
    current = safe(page)
    assert f"Timestamp, {stamp}" in current
    assert "Title, Map trail" in current and "Author, Robin" in current
    assert "Notify Members" not in current and "Export Activity" not in current
    page.set_viewport_size({"width": 1250, "height": 950})
    expect(journal).to_be_checked()
    assert actions == ["read", "submit", "read"]
    assert not (root / "unexpected-call").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [args.launcher.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                content = design(page, root)
                evolve(page, root, original)
            with visit(
                browser,
                root,
                [
                    args.app_launcher.resolve(),
                    "hug",
                    "web",
                    "--flutter",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                run(page, root)
            assert (root / MODULE).read_bytes() == original + LATER
            assert (root / "hug.layout.toml").read_text(encoding="utf-8") == content
        finally:
            browser.close()
    print(
        "Verified curated membership after a new function, nested tabs, draft retention and a timeline on a separate app host."
    )


if __name__ == "__main__":
    main()

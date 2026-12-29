"""Change workshop labels, spacing and display content at the width boundary.

Use separate local studio and app-only wrappers as in rehearse_visual.py.
Only the independent app may import this disposable workshop copy.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_field_target import field
from rehearse_reuse import choose
from rehearse_visibility import narrow, visibility
from rehearse_visual import click, compare, exchange, pick, safe
from rehearse_workshop import MODULE, NOTE, TITLE, WRITER, fixture

CAPTION = "Keep one entry per repair."
HEADING = "Workshop log"
LABEL = "Task · Title"
NARROW = "Job"
SPACING = {"narrow": {"spacing": 32}}


def previews(page):
    compare(page)
    page.set_viewport_size({"width": 1580, "height": 1720})
    panes = button(page, "Select Record")
    expect(panes).to_have_count(2)
    expect(field(panes.first, LABEL)).to_be_disabled()
    expect(field(panes.last, NARROW)).to_be_disabled()
    for pane in panes.all():
        expect(button(pane, "Record")).to_be_disabled()
    expect(button(page, "Select " + CAPTION)).to_have_count(1)
    expect(button(page, "Select " + HEADING)).to_have_count(2)


def edit(page, root):
    compare(page)
    page.set_viewport_size({"width": 1580, "height": 1720})
    expect(button(page, "Review changes")).to_be_disabled()
    click(page, "Add paragraph")
    enter(page, "Paragraph", CAPTION)
    narrow(page, "text")
    visibility(page).dispatch_event("click")
    expect(visibility(page, hidden=True)).not_to_be_checked()
    click(page, "Insert content")
    click(page, "Heading")
    enter(page, "Heading text", HEADING)
    button(page, "Select Field task.title").last.dispatch_event("click")
    choose(page, "Field style")
    click(page, "Target filters")
    pick(page, "Width Any", "Narrow")
    click(page, LABEL)
    enter(page, "Field label", NARROW)
    click(page, "Apply")
    previews(page)
    click(page, "Application style")
    click(page, "Style file.py · All platforms")
    click(page, "Target filters")
    pick(page, "Width Any", "Narrow")
    pick(page, "Spacing", "Spacing 32 px")
    expect(button(page, "Reset spacing")).to_be_enabled()
    assert "Set by file.py · Narrow" in safe(page)

    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    request = review.value.request.post_data_json
    receipt = review.value.json()["result"]
    assert request["appearance"] == {MODULE: SPACING}
    blocks = request["visual"]["blocks"]
    paragraph, heading, writer, *_ = blocks
    assert paragraph["text"] == CAPTION
    assert paragraph["variants"] == {"narrow": {"visible": False}}
    assert heading["text"] == HEADING
    assert writer["target"] == WRITER
    assert writer["inputs"] == {"task.title": {"narrow": {"label": NARROW}}}
    expect(button(page, "Save changes")).to_be_enabled()
    assert set(root.iterdir()) == {root / MODULE}
    with (
        exchange(page, "op", "rescan"),
        exchange(page, "op", "adaptive_layout") as saved,
    ):
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **request,
        "digest": receipt["digest"],
    }
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    raw = (root / "hug.layout.toml").read_bytes()
    assert [
        line[1:] for line in receipt["diff"].splitlines()[3:] if line.startswith("+")
    ] == raw.decode().splitlines()
    document = tomllib.loads(raw.decode())
    assert document["visual"][MODULE]["blocks"] == blocks
    assert document["appearance"][MODULE]["rules"] == SPACING
    return raw


def resize(page, width):
    page.set_viewport_size({"width": width, "height": 1340})
    small = width < 600
    current = field(page, NARROW if small else LABEL)
    expect(current).to_be_enabled()
    expect(field(page, LABEL if small else NARROW)).to_have_count(0)
    caption = page.locator("flt-semantics").get_by_text(CAPTION, exact=True)
    expect(caption).to_have_count(0 if small else 1)
    # Compare actual positions of the same two headings on both sides of the
    # boundary. The hidden paragraph is above both, outside the measured gap.
    heading = page.get_by_role("heading", name=HEADING, exact=True).bounding_box()
    form = page.get_by_role("heading", name="Record", exact=True).bounding_box()
    gap = form["y"] - heading["y"] - heading["height"]
    for control, draft in [
        (current, TITLE),
        (page.get_by_role("textbox", name="Task · Notes"), NOTE),
    ]:
        control.click()
        expect(control).to_be_focused()
        expect(control).to_have_value(draft)
    expect(
        page.get_by_role("button", name="Task · Station", exact=False)
    ).to_have_accessible_name("Task · Station (required) Lathe")
    return gap


def app(page):
    expect(page.get_by_role("group", name="Recent No entries yet.")).to_be_attached()
    actions = []
    page.on(
        "request",
        lambda request: (
            actions.append(request.post_data_json["action"])
            if request.method == "POST"
            else None
        ),
    )
    enter(page, LABEL + " (required)", TITLE)
    pick(page, "Task · Station", "Lathe")
    enter(page, "Task · Notes", NOTE)
    gap = {width: resize(page, width) for width in (599, 600, 390, 1300)}
    assert abs((gap[599] - gap[600]) - (32 - 18)) <= 1, gap
    assert abs(gap[390] - gap[599]) <= 1, gap
    assert abs(gap[1300] - gap[600]) <= 1, gap
    record = button(page, "Record")
    page.get_by_role("textbox", name="Task · Notes").click()
    for _ in range(12):
        page.keyboard.press("Tab")
        if record.evaluate("node => node === document.activeElement"):
            break
    expect(record).to_be_focused()
    assert not actions, actions
    with (
        exchange(page, "action", "submit") as sent,
        exchange(page, "action", "read") as refresh,
    ):
        page.keyboard.press("Space")
    submitted = sent.value.request.post_data_json["values"]
    assert (
        submitted["task.title"],
        submitted["task.station"],
        submitted["task.notes"],
    ) == (TITLE, "Lathe", NOTE)
    (row,) = refresh.value.json()["rows"]
    assert row[:2] == [TITLE, "Lathe"] and row[4] == NOTE
    expect(page.get_by_role("row", name="Title, " + TITLE)).to_have_count(1)
    assert actions == ["submit", "read"]


def trial(browser, root, studio, standalone):
    original = fixture(root)
    design = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, design) as page:
        layout = edit(page, root)
    with visit(browser, root, design) as page:
        previews(page)
    path = root / "hug.layout.toml"
    assert set(root.iterdir()) == {path, root / MODULE}
    assert (root / MODULE).read_bytes() == original
    with visit(
        browser, root, [standalone, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        app(page)
    assert (root / "imported").is_file()
    assert path.read_bytes() == layout
    assert (root / MODULE).read_bytes() == original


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
        "Verified workshop target labels, spacing and visibility, retained drafts, one explicit save and one refresh."
    )

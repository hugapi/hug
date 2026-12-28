"""Change a narrow input label without touching Python or its shared field.

Run with private launchers as in rehearse_visual.py. Work only in a disposable
copy of the activities fixture. Independent Flutter web reads the saved layout.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_reuse import choose, save
from rehearse_visual import MODULE, canvas, click, exchange, fixture, pick, safe

FIELD = "activity.title"
SHARED = "Activity · Title"
NARROW = "Project"
RESET = "Reset target Field label"
TITLE = "Repair gate"
AUTHOR = "Maya"


def field(page, label):
    return page.get_by_role("textbox", name=f"{label} (required)", exact=True)


def previews(page, narrow):
    selected = button(page, "Select Field " + FIELD)
    expect(selected).to_have_count(2)
    expect(field(selected.first, SHARED)).to_be_disabled()
    expect(field(selected.last, narrow)).to_be_disabled()
    expect(field(page, NARROW)).to_have_count(1 if narrow == NARROW else 0)
    expect(field(page, SHARED)).to_have_count(1 if narrow == NARROW else 2)


def customize(page):
    click(page, SHARED)
    enter(page, "Field label", NARROW)
    click(page, "Apply")
    previews(page, NARROW)
    expect(button(page, RESET)).to_be_enabled()


def edit(page, path):
    canvas(page)
    previews(page, SHARED)
    button(page, "Select Field " + FIELD).last.dispatch_event("click")
    choose(page, "Field style")
    click(page, "Target filters")
    pick(page, "Width Any", "Narrow")
    expect(button(page, RESET)).to_be_disabled()
    customize(page)
    assert f"Inherits {SHARED} from Automatic · Shared" in safe(page)
    click(page, RESET)
    previews(page, SHARED)
    expect(button(page, RESET)).to_be_disabled()
    customize(page)
    assert not path.exists()
    blocks = save(page, path)
    assert blocks[0]["target"] == MODULE + ":create_activity"
    assert blocks[0]["inputs"] == {FIELD: {"narrow": {"label": NARROW}}}
    assert all("inputs" not in block for block in blocks[1:])
    previews(page, NARROW)
    return path.read_bytes()


def resize(page, width, label):
    page.set_viewport_size({"width": width, "height": 1170})
    current = field(page, label)
    expect(current).to_be_enabled()
    expect(field(page, SHARED if label == NARROW else NARROW)).to_have_count(0)
    # Flutter exposes a text control's live value to the DOM while focused.
    current.click()
    expect(current).to_have_value(TITLE)


def submit(page, root):
    expect(button(page, "Create Activity")).to_be_enabled()
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    assert (root / "imported").is_file()
    calls = root / "calls"
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    enter(page, SHARED + " (required)", TITLE)
    resize(page, 390, NARROW)
    enter(page, "Author (required)", AUTHOR)
    # The 600 logical pixel boundary is shared by preview and the live app.
    resize(page, 600, SHARED)
    resize(page, 599, NARROW)
    resize(page, 1340, SHARED)
    resize(page, 390, NARROW)
    assert actions == [] and not calls.exists()
    with (
        exchange(page, "action", "submit") as sent,
        exchange(page, "action", "read") as refreshed,
    ):
        button(page, "Create Activity").click()
    payload = sent.value.request.post_data_json
    assert payload["id"] == "create_activity"
    assert payload["values"][FIELD] == TITLE
    assert payload["values"]["activity.author"] == AUTHOR
    assert NARROW not in payload["values"]
    (row,) = refreshed.value.json()["rows"]
    assert row[:2] == [TITLE, AUTHOR]
    expect(
        page.locator("flt-semantics").get_by_text("Saved.", exact=True)
    ).to_be_attached()
    page.set_viewport_size({"width": 1340, "height": 1170})
    expect(field(page, SHARED)).to_be_enabled()
    assert TITLE in safe(page)
    assert actions == ["submit", "read"]
    assert calls.read_text() == "saved\n"


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        saved = edit(page, layout)
    with visit(browser, root, [*command, MODULE]) as page:
        canvas(page)
        previews(page, NARROW)
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original
    with visit(
        browser, root, [app, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        submit(page, root)
    assert layout.read_bytes() == saved
    assert (root / MODULE).read_bytes() == original
    assert not (root / "activities.hug.toml").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as project, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(project),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified narrow-only field label, reset, review, reopen, draft retention across resizes and one submission with one refresh."
    )

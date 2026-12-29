"""Verify custom record views and a local clock on one reviewed snapshot.

Supply the same two installation wrappers as rehearse_workshop.py.
"""

import argparse
import sys
import tempfile
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick, safe
from rehearse_workshop import MODULE, NOTE, READER, TITLE, fixture, style

CUSTOM = {
    "kind": "custom",
    "search": True,
    "title": "title",
    "subtitle": "notes",
    "icon": "task",
    "badge": "station",
    "group": "station",
    "format": "uppercase",
    "companion": "table",
}
NARROW = {"kind": "table", "clock": "relative", "time": "created"}


def design(page, root):
    page.set_viewport_size({"width": 1550, "height": 1840})
    review = button(page, "Review changes")
    expect(review).to_be_disabled()
    style(page)
    expect(review).to_be_enabled()
    click(page, "Reset target")
    expect(review).to_be_disabled()
    click(page, "Recent Result")
    click(page, "Custom")
    click(page, "title")
    pick(page, "Subtitle field", "notes")
    pick(page, "Badge field", "station")
    pick(page, "Group by", "station")
    pick(page, "Icon", "Task")
    pick(page, "Title format", "Uppercase")
    pick(page, "Companion view", "Table")
    page.get_by_role("switch", name="Search this page").dispatch_event("click")
    click(page, "Reuse view")
    click(page, "Copy to Narrow")
    expect(page.get_by_role("checkbox", name="Narrow")).to_be_checked()
    pick(page, "Companion view", "List")
    expect(button(page, "Companion view List")).to_be_attached()
    click(page, "Reset Narrow")
    expect(button(page, "Companion view Table")).to_be_attached()
    click(page, "Table")
    pick(page, "Absolute", "Relative")
    click(page, "created")
    expect(button(page, "Clock field created")).to_be_attached()
    click(page, "Reset clock")
    expect(button(page, "Clock field created")).to_have_count(0)
    pick(page, "Absolute", "Relative")
    click(page, "created")
    expect(button(page, "Clock field created")).to_be_attached()
    with exchange(page, "op", "adaptive_layout") as reviewed:
        review.click()
    payload = reviewed.value.request.post_data_json
    assert not payload.get("appearance")
    expected = {READER: {"shared": CUSTOM, "narrow": NARROW}}
    assert payload["visual"]["results"] == expected
    receipt = reviewed.value.json()["result"]
    save = button(page, "Save changes")
    expect(save).to_be_enabled()
    assert "appearance" not in receipt["diff"]
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as saved:
        save.click()
    assert saved.value.request.post_data_json == {
        **payload,
        "digest": receipt["digest"],
    }
    assert saved.value.json()["result"]["saved"]
    expect(review).to_be_disabled()
    layout = root / "hug.layout.toml"
    raw = layout.read_bytes()
    assert tomllib.loads(raw.decode())["visual"][MODULE]["results"] == expected
    assert set(root.iterdir()) == {root / MODULE, layout}
    return raw


def custom(page):
    expect(page.get_by_role("heading", name="Station · Lathe (1)")).to_be_attached()
    expect(page.get_by_role("row", name=f"Title, {TITLE}")).to_have_count(1)
    text = safe(page)
    assert "Station · Lathe (1)" in text and "Station: Lathe" in text
    assert TITLE.upper() in text and NOTE in text and "Same page · table" in text


def app(page):
    page.set_viewport_size({"width": 1380, "height": 1610})
    expect(page.get_by_role("group", name="Recent No entries yet.")).to_be_attached()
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
    with exchange(page, "action", "read") as read:
        button(page, "Record").click()
    assert read.value.request.post_data_json == {"action": "read", "id": "recent"}
    rows = read.value.json()["rows"]
    assert len(rows) == 1 and rows[0][0] == TITLE
    stamp = rows[0][-1]
    created = datetime.fromisoformat(stamp)
    assert created.tzinfo is not None
    custom(page)
    enter(page, "Search this page", "unmatched")
    expect(page.get_by_role("group", name="No matches on this page.")).to_be_attached()
    expect(page.get_by_role("row")).to_have_count(0)
    assert "Station · Lathe (1)" not in safe(page)
    enter(page, "Search this page", "lathe")
    custom(page)
    enter(page, "Title (required)", "Draft for later")
    # Advance only this page's virtual browser clock. The UTC instant comes
    # from the actual persisted row, never the test machine's time zone.
    page.clock.install(time=created + timedelta(seconds=5))
    page.set_viewport_size({"width": 500, "height": 1580})
    relative = page.get_by_role("cell", name=f"Created, {stamp} · just now")
    expect(relative).to_be_attached()
    expect(page.get_by_role("textbox", name="Search this page")).to_have_value("lathe")
    assert "Same page · table" not in safe(page)
    page.clock.fast_forward(65_000)
    expect(
        page.get_by_role("cell", name=f"Created, {stamp} · 1 min ago")
    ).to_be_attached()
    page.set_viewport_size({"width": 1380, "height": 1610})
    custom(page)
    expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
        "Draft for later"
    )
    assert calls == ["submit", "read"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        source = fixture(root)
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
            assert (root / MODULE).read_bytes() == source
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
                app(page)
            assert (root / MODULE).read_bytes() == source
            assert (root / "hug.layout.toml").read_bytes() == layout
        finally:
            browser.close()
    print(
        "Verified target reset, custom group, badge, companion and foreground clock without extra reads."
    )


if __name__ == "__main__":
    main()

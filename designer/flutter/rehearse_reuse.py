"""Verify linked content, a width variant, reset and detachment on installed Flutter hosts."""

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, focus, visit
from rehearse_visual import MODULE, canvas, click, exchange, fixture, pick, safe

SHARED = "Find the oak door"
NARROW = "Oak door"
AFTER = "Annex entry"
CARD = "Arrival"
LINK = "Annex"
DETAILS = [
    ("Label", "Label text", "Main entrance"),
    ("Icon", "Label (optional)", "Information desk"),
    ("Divider", None, None),
    ("Help", "Help text", "Ask for a map"),
    ("Spacer", None, None),
]


def choose(page, partial):
    page.get_by_role("button", name=partial).first.dispatch_event("click")


def headings(page, title, count):
    # Drag handles contribute a shortcut prefix on editable originals.
    expect(
        page.get_by_role(
            "heading", name=re.compile(r"(?:^| )" + re.escape(title) + r"$")
        )
    ).to_have_count(count)


def variant(page, text):
    click(page, SHARED)
    enter(page, "Content", text)
    click(page, "Apply")


def save(page, layout):
    previous = layout.read_bytes() if layout.exists() else None
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    payload = review.value.request.post_data_json
    reply = review.value.json()["result"]
    assert "digest" not in payload and reply["digest"] and reply["diff"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert (layout.read_bytes() if layout.exists() else None) == previous
    with (
        exchange(page, "op", "rescan"),
        exchange(page, "op", "adaptive_layout") as write,
    ):
        click(page, "Save changes")
    assert write.value.request.post_data_json == {**payload, "digest": reply["digest"]}
    assert write.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    blocks = tomllib.loads(layout.read_text(encoding="utf-8"))["visual"][MODULE][
        "blocks"
    ]
    assert payload["visual"]["blocks"] == blocks
    return blocks


def link(page, root):
    canvas(page)
    click(page, "Insert content")
    click(page, "Card")
    enter(page, "Label (optional)", CARD)
    click(page, "Add inside " + CARD)
    page.get_by_role("menuitem", name="Heading").dispatch_event("click")
    enter(page, "Heading text", SHARED)
    click(page, CARD + " card")
    for kind, field, value in DETAILS:
        click(page, "Add inside " + CARD)
        page.get_by_role("menuitem", name=kind, exact=True).dispatch_event("click")
        if field:
            enter(page, field, value)
        click(page, CARD + " card")
    click(page, "Make linked copy")
    enter(page, "Label (optional)", LINK)
    click(page, "Edit original")
    expect(button(page, "Ungroup")).to_be_disabled()
    expect(button(page, "Select " + SHARED)).to_have_count(2)
    button(page, "Select " + SHARED).first.dispatch_event("click")
    choose(page, "Style heading")
    click(page, "Target filters")
    pick(page, "Width Any", "Narrow")
    variant(page, NARROW)
    headings(page, NARROW, 2)
    headings(page, SHARED, 2)
    click(page, "Reset target Content")
    headings(page, SHARED, 4)
    headings(page, NARROW, 0)
    variant(page, NARROW)
    headings(page, NARROW, 2)
    assert "linked copy" in safe(page)
    original, copy = save(page, root / "hug.layout.toml")
    assert original["kind"] == "card" and original["label"] == CARD
    child, *rest = original["children"]
    assert [item["kind"] for item in rest] == [row[0].lower() for row in DETAILS]
    assert child["text"] == SHARED and child["variants"] == {"narrow": {"text": NARROW}}
    assert copy == {
        "kind": "reuse",
        "target": original["id"],
        "label": LINK,
        "id": copy["id"],
    }
    assert len({copy["id"], child["id"], original["id"]}) == 3
    return original, copy


def detach(page, root, before):
    canvas(page)
    headings(page, SHARED, 2)
    headings(page, NARROW, 2)
    page.set_viewport_size({"width": 390, "height": 970})
    click(page, "Show preview 2")
    headings(page, NARROW, 2)
    click(page, "Select " + LINK)
    click(page, "Detach copy")
    page.get_by_role("tab", name="Layers").dispatch_event("click")
    button(page, SHARED + " heading").last.dispatch_event("click")
    enter(page, "Heading text", AFTER)
    choose(page, "Style heading")
    pick(page, "Style target Shared", "Narrow")
    click(page, "Reset target Content")
    page.get_by_role("tab", name="Canvas").dispatch_event("click")
    headings(page, NARROW, 1)
    headings(page, AFTER, 1)
    original, copy = save(page, root / "hug.layout.toml")
    assert original == before[0]
    assert copy["kind"] == "card" and copy["label"] == LINK and "target" not in copy
    assert copy["id"] not in (original["id"], before[1]["id"])
    child, *rest = copy["children"]
    for new, old in zip(rest, original["children"][1:], strict=True):
        assert new["id"] != old["id"]
        assert {**new, "id": old["id"]} == old
    assert "variants" not in child and child["text"] == AFTER
    assert child["id"] != original["children"][0]["id"]


def live(browser, app, root, linked):
    # Consume untouched saved bytes in an independent app-only process.
    with visit(
        browser, root, [app, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        expect(button(page, "Create Activity")).to_be_enabled()
        for width, current, absent in [
            (1300, SHARED, NARROW),
            (390, NARROW, SHARED),
            (1300, SHARED, NARROW),
        ]:
            page.set_viewport_size({"width": width, "height": 1040})
            headings(page, current, 2 if linked else 1)
            headings(page, absent, 0)
            headings(page, AFTER, 0 if linked else 1)
            snapshot = safe(page)
            assert LINK in snapshot
            for _, _, value in DETAILS:
                if value:
                    assert snapshot.count(value) == 2, snapshot
    assert (root / "imported").is_file() and not (root / "calls").exists()


def trial(browser, root, studio, app):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        saved = link(page, root)
    assert set(root.iterdir()) == {root / MODULE, layout}
    live(browser, app, root, True)
    imported = (root / "imported").stat().st_mtime_ns
    with visit(browser, root, [*command, MODULE]) as page:
        detach(page, root, saved)
    assert (root / "imported").stat().st_mtime_ns == imported
    live(browser, app, root, False)
    assert (root / MODULE).read_bytes() == original
    assert not (root / "activities.hug.toml").exists()


def linked_tabs(browser, root, app):
    root.mkdir()
    original = fixture(root)
    layout = root / "hug.layout.toml"
    settings = (
        Path(__file__).resolve().parent / "fixtures/linked_tabs.toml"
    ).read_bytes()
    layout.write_bytes(settings)
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        details = page.get_by_role("checkbox", name="Details")
        more = page.get_by_role("checkbox", name="More")
        expect(details).to_have_count(2)
        expect(details.first).to_be_checked()
        expect(details.last).to_be_checked()
        requests = []
        page.on(
            "request",
            lambda r: requests.append(r.method) if r.method == "POST" else None,
        )
        page.set_viewport_size({"width": 390, "height": 1400})
        focus(page, more.last)
        page.keyboard.press("Space")
        for width in (390, 1200, 390):
            page.set_viewport_size({"width": width, "height": 1400})
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            expect(details.first).to_be_checked()
            expect(more.last).to_be_checked()
            expect(more.last).to_be_focused()
            snapshot = safe(page)
            for label in ("Bring tools", "Favorite", "Reserve a bench"):
                assert snapshot.count(label) == 1, snapshot
            assert "Info icon" not in snapshot
        focus(page, details.last, reverse=True)
        page.keyboard.press("Space")
        expect(details.last).to_be_checked()
        assert "Favorite" not in safe(page) and "Reserve a bench" not in safe(page)
        assert not requests, requests
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original and layout.read_bytes() == settings


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            linked_tabs(browser, Path(directory) / "tabs", args.app_launcher.resolve())
            root = Path(directory) / "cards"
            root.mkdir()
            trial(
                browser,
                root,
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified keyboard tab independence at 150%, linked groups, width override and reset, independent detachment and app-only rendering."
    )

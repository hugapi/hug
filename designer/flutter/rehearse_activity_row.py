"""Compose an activity row in studio, then measure the independent Flutter app.

The editor creates every placement through Layers. The test measures the
bounds of the same semantic controls used by assistive technology.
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
from rehearse_reuse import choose
from rehearse_visual import (
    EXPORT,
    HEADING,
    HELP,
    MODULE,
    READER,
    VIEWS,
    canvas,
    click,
    exchange,
    fixture,
    panes,
    pick,
    safe,
)

WRITER = MODULE + ":create_activity"
TITLE = "Restore bench"
AUTHOR = "Maya"
DRAFT = {"Title": "Next job", "Author": "Ari"}
WIDE = 1350
NARROW = 390


def geometry(form, result, *, wide, where):
    left, right = form.bounding_box(), result.bounding_box()
    # Measure the actual Flutter semantics nodes. Use relative bounds so the
    # test also works with scaled studio previews and different font metrics.
    assert left and right, where
    for box in (left, right):
        assert box["width"] > 0 and box["height"] > 0, (where, box)
    along, across = ("x", "y") if wide else ("y", "x")
    extent = "width" if wide else "height"
    gap = right[along] - left[along] - left[extent]
    assert gap > 0 and abs(left[across] - right[across]) <= 1, (where, left, right)
    assert abs(left["width"] - right["width"]) <= 1, (where, left, right)
    print(
        f"{where} measured {left['width']:.1f} px per tool, {gap:.1f} px {'horizontal' if wide else 'vertical'} gap."
    )


def previews(page):
    panes(page)
    forms = button(page, "Select Create Activity")
    results = button(page, "Select Activities result")
    expect(forms).to_have_count(2)
    geometry(forms.first, results.first, wide=True, where="Wide studio")
    geometry(forms.last, results.last, wide=False, where="Narrow studio")


def wide_row(page):
    button(page, "Select column").first.dispatch_event("click")
    choose(page, "Style column")
    click(page, "Target filters")
    pick(page, "Width Any", "Wide")
    expect(button(page, "Style target Wide")).to_be_attached()


def design(page, root, *, arrangement=False):
    canvas(page)
    click(page, "Exclude Export Activity")
    expect(button(page, "Restore Export Activity")).to_be_attached()
    click(page, "Add heading")
    enter(page, "Heading text", HEADING)
    click(page, "Insert content")
    click(page, "Paragraph")
    enter(page, "Paragraph", HELP)
    click(page, "Insert content")
    click(page, "Column" if arrangement else "Row")
    for label in ["Create Activity Form", "Activities Result"]:
        click(page, label)
        click(page, "Nest in previous container")
        expect(button(page, "Move to top level")).to_be_enabled()
    for width, kind in [("Wide", "Table"), ("Narrow", "Cards")]:
        page.get_by_role("checkbox", name=width, exact=True).dispatch_event("click")
        click(page, kind)
        if width == "Wide":
            button(page, "Table").hover()
            page.mouse.wheel(0, 290)
            click(page, "Move timestamp up")
    pick(page, "Title field", "title")
    pick(page, "Subtitle field", "author")
    expect(button(page, "Subtitle field author")).to_be_attached()
    if arrangement:
        wide_row(page)
        geometry(
            button(page, "Select Create Activity").first,
            button(page, "Select Activities result").first,
            wide=False,
            where="Shared column",
        )
        pick(page, "Arrangement Column", "Arrangement Row")
        expect(button(page, "Reset target Arrangement")).to_be_enabled()
        assert "Inherits Column from Shared" in safe(page)
        click(page, "Preview 1 style sources")
        expect(page.get_by_text("Arrangement · Row", exact=True)).to_be_attached()
        click(page, "Close")
    previews(page)
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    sent = review.value.request.post_data_json
    proposed = review.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert set(root.iterdir()) == {root / MODULE}
    assert sent["organization"]["hidden"] == [EXPORT]
    assert sent["visual"]["results"] == {READER: VIEWS}
    assert (
        "private-example" not in proposed["diff"]
        and "_internal" not in proposed["diff"]
    )
    assert "digest" not in sent
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**sent, "digest": proposed["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    data = (root / "hug.layout.toml").read_bytes()
    assert [
        line[1:] for line in proposed["diff"].splitlines()[3:] if line.startswith("+")
    ] == data.decode().splitlines()
    parsed = tomllib.loads(data.decode())
    assert parsed["modules"][MODULE]["hidden"] == [EXPORT]
    visual = parsed["visual"][MODULE]
    assert visual["results"] == {READER: VIEWS}
    title, detail, row = visual["blocks"]
    assert (title["kind"], title["text"]) == ("heading", HEADING)
    assert (detail["kind"], detail["text"]) == ("text", HELP)
    if arrangement:
        assert row["kind"] == "column" and row["variants"] == {
            "wide": {"layout": "row"}
        }
    else:
        assert row["kind"] == "row" and row.get("wrap", True)
    assert [tool["target"] for tool in row["children"]] == [WRITER, READER]
    return data


def application_layout(page, width, stamp):
    page.set_viewport_size({"width": width, "height": 1170})
    wide = width == WIDE
    form = page.get_by_role("group").filter(
        has=button(page, "Create Activity"),
        has_not=button(page, "Refresh"),
    )
    result = page.get_by_role("group", name=re.compile(r"^Activities(?: |$)"))
    if wide:
        expect(result.get_by_role("row", name="Title Timestamp Author")).to_have_count(
            1
        )
        expect(
            result.get_by_role(
                "row",
                name=f"Title, {TITLE} Timestamp, {stamp} Author, {AUTHOR}",
                exact=True,
            )
        ).to_have_count(1)
    else:
        expect(page.get_by_role("table")).to_have_count(0)
        expect(result).to_have_accessible_name(
            f"Activities Title, {TITLE} Author, {AUTHOR}"
        )
        assert stamp in result.aria_snapshot()
    geometry(form, result, wide=wide, where=f"App {width}")
    screen = safe(page)
    assert screen.index("Create Activity") < screen.index("Activities")
    for key, value in DRAFT.items():
        entry = form.get_by_role("textbox", name=f"{key} (required)")
        # Flutter web only attaches the actual input while it has focus.
        entry.click()
        expect(entry).to_have_value(value)


def run(page, root):
    page.set_viewport_size({"width": WIDE, "height": 1170})
    submit = button(page, "Create Activity")
    expect(submit).to_be_enabled()
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    initial = safe(page)
    assert "Export Activity" not in initial
    assert (
        initial.index(HEADING)
        < initial.index(HELP)
        < initial.index("Create Activity")
        < initial.index("Activities")
    )
    expect(page.get_by_role("textbox")).to_have_count(2)
    assert (root / "imported").exists() and not (root / "calls").exists()
    actions = []
    page.on(
        "request",
        lambda r: (
            actions.append(r.post_data_json["action"]) if r.method == "POST" else None
        ),
    )
    enter(page, "Title (required)", TITLE)
    enter(page, "Author (required)", AUTHOR)
    with (
        exchange(page, "action", "submit") as sent,
        exchange(page, "action", "read") as refreshed,
    ):
        submit.click()
    assert sent.value.request.post_data_json["id"] == "create_activity"
    assert refreshed.value.request.post_data_json == {
        "action": "read",
        "id": "activities",
    }
    (row,) = refreshed.value.json()["rows"]
    assert row[:2] == [TITLE, AUTHOR] and len(row) == 3
    stamp = row[2]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp)
    expect(page.get_by_role("row", name="Title Timestamp Author")).to_be_attached()
    for key, value in DRAFT.items():
        enter(page, f"{key} (required)", value)
    for width in (WIDE, NARROW, WIDE):
        application_layout(page, width, stamp)
        assert (
            actions == ["submit", "read"] and (root / "calls").read_text() == "saved\n"
        )


def trial(browser, root, studio, app, *, arrangement=False):
    original = fixture(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        saved = design(page, root, arrangement=arrangement)
    with visit(browser, root, [*command, MODULE]) as page:
        canvas(page)
        previews(page)
        if arrangement:
            wide_row(page)
            click(page, "Reset target Arrangement")
            expect(button(page, "Arrangement Column")).to_be_attached()
            geometry(
                button(page, "Select Create Activity").first,
                button(page, "Select Activities result").first,
                wide=False,
                where="Reset column",
            )
            click(page, "Undo")
            expect(button(page, "Review changes")).to_be_disabled()
            previews(page)
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert (root / MODULE).read_bytes() == original
    with visit(
        browser, root, [app, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        run(page, root)
    assert layout.read_bytes() == saved
    assert (root / MODULE).read_bytes() == original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    parser.add_argument("--arrangement", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            trial(
                browser,
                Path(folder),
                args.studio.resolve(),
                args.app_launcher.resolve(),
                arrangement=args.arrangement,
            )
        finally:
            browser.close()
    print(
        "Verified side-by-side and stacked layouts in studio and app, "
        "one write, one refresh and both retained draft values."
    )


if __name__ == "__main__":
    main()

"""Edit the real workshop schedule layout, with no application imports.

Pass a disposable installation launcher accepting 'hug design ...' as in
rehearse.py. The checked-in sources are only copied into a temporary folder.
"""

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "workshop_schedule"
MODULE = "file.py"
LAYOUT = "hug.layout.toml"
AGENDA = "file.py:agenda"
DURING = "file.py:during"
HEADER = b'[visual."file.py".results."file.py:during"]'
TIMELINE = {"kind": "timeline", "title": "equipment", "time": "due"}
ORIGINAL = {"shared": {**TIMELINE, "clock": "upcoming"}}
CHANGED = {"shared": {**TIMELINE, "clock": "relative"}, "narrow": {"kind": "cards"}}
RESET = {"shared": TIMELINE}


def width(page, name):
    chip = page.get_by_role("checkbox", name=name, exact=True)
    chip.dispatch_event("click")
    expect(chip).to_be_checked()


def mapping(page, name, mode):
    click(page, f"{name} Result")
    expect(page.get_by_role("checkbox", name="Shared", exact=True)).to_be_checked()
    expect(
        page.get_by_role("group", name=re.compile(f"Shared override · {mode} "))
    ).to_be_attached()
    expect(button(page, "Date field due")).to_be_attached()
    expect(button(page, "Title field equipment")).to_be_attached()


def verify(root, agenda):
    assert {path.name for path in root.iterdir()} == {MODULE, LAYOUT}
    assert (root / MODULE).read_bytes() == (EXAMPLE / MODULE).read_bytes()
    raw = (root / LAYOUT).read_bytes()
    before = (EXAMPLE / LAYOUT).read_bytes()
    expected = tomllib.loads(before.decode("utf-8"))
    views = expected["visual"][MODULE]["results"]
    assert views[AGENDA] == ORIGINAL
    assert views[DURING] == {"shared": {**TIMELINE, "kind": "calendar"}}
    views[AGENDA] = agenda
    assert tomllib.loads(raw.decode("utf-8")) == expected
    # Preserve the hand-authored neighboring table, including exact text.
    assert HEADER in before and HEADER in raw
    assert raw.split(HEADER, 1)[1] == before.split(HEADER, 1)[1]


def save(page, root, expected, *, cancel=False):
    layout = root / LAYOUT
    previous = layout.read_bytes()
    requested = tomllib.loads(previous.decode("utf-8"))["visual"][MODULE]["results"]
    requested[AGENDA] = expected
    for attempts in range(2 if cancel else 1):
        with exchange(page, "op", "adaptive_layout") as event:
            click(page, "Review changes")
        sent = event.value.request.post_data_json
        assert "digest" not in sent and sent["visual"]["results"] == requested
        reply = event.value.json()
        assert layout.read_bytes() == previous
        assert reply["ok"], reply.get("error")
        review = reply["result"]
        assert review["digest"] and "hug.layout.toml" in review["diff"]
        expect(button(page, "Save changes")).to_be_enabled()
        if cancel and not attempts:
            click(page, "Cancel")
            expect(button(page, "Review changes")).to_be_enabled()
            assert layout.read_bytes() == previous
            continue
        with (
            exchange(page, "op", "rescan"),
            exchange(page, "op", "adaptive_layout") as write,
        ):
            click(page, "Save changes")
        assert write.value.request.post_data_json == {
            **sent,
            "digest": review["digest"],
        }
        assert write.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
        verify(root, expected)


def design(page, root):
    mapping(page, "During", "Calendar")
    mapping(page, "Agenda", "Timeline")
    expect(button(page, "Upcoming")).to_be_attached()
    pick(page, "Upcoming", "Relative")
    expect(button(page, "Relative")).to_be_attached()
    width(page, "Narrow")
    click(page, "Cards")
    expect(button(page, "Clock field due")).to_be_attached()
    expect(button(page, "Reset Narrow")).to_be_enabled()
    verify(root, ORIGINAL)
    save(page, root, CHANGED, cancel=True)


def reset(page, root):
    mapping(page, "Agenda", "Timeline")
    expect(button(page, "Relative")).to_be_attached()
    width(page, "Narrow")
    expect(
        page.get_by_role("group", name=re.compile("Narrow override · Cards "))
    ).to_be_attached()
    click(page, "Reset Narrow")
    expect(button(page, "Date field due")).to_be_attached()
    expect(button(page, "Relative")).to_be_attached()
    width(page, "Shared")
    click(page, "Reset clock")
    expect(button(page, "Absolute")).to_be_attached()
    expect(button(page, "Date field due")).to_be_attached()
    verify(root, CHANGED)
    save(page, root, RESET)


def restore(page, root):
    mapping(page, "During", "Calendar")
    mapping(page, "Agenda", "Timeline")
    expect(button(page, "Absolute")).to_be_attached()
    width(page, "Narrow")
    expect(button(page, "Reset Narrow")).to_have_count(0)
    width(page, "Shared")
    pick(page, "Absolute", "Upcoming")
    expect(button(page, "Upcoming")).to_be_attached()
    save(page, root, ORIGINAL)


def trial(browser, launcher):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name in (MODULE, LAYOUT):
            (root / name).write_bytes((EXAMPLE / name).read_bytes())
        verify(root, ORIGINAL)
        for step in (design, reset, restore):
            with visit(
                browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
            ) as page:
                page.set_viewport_size({"width": 1520, "height": 1940})
                expect(button(page, "Review changes")).to_be_disabled()
                step(page, root)
        verify(root, ORIGINAL)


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
        "Verified Agenda, calendar, reviewed clock and width edits, reset, restore and byte-identical sibling."
    )

"""Exercise each paged result view with an installed app-only launcher.

Run with python -IB rehearse_paged_gallery.py /path/to/app-only.
The wrapper receives 'hug' or 'python' followed by the command arguments.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from projection_fixture import LABEL, MODULE, RULES, SOURCE, settings
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick, safe

# Reuse the gallery schema with private and deliberately unprojected text.
# The reader is explicitly trusted only during the independent app launch.
MODEL, _, _ = SOURCE.partition(b"_parts: list[Part]")
PAGED = (
    MODEL
    + b"""
from typing import Literal
import hug


def _mark(event):
    with open("calls", "a") as f:
        print(event, file=f)


_mark("imported")
_parts = [
    Part("Hinge", 72, date(2031,5,2), "Cabinet"),
    Part("Bolt", 54, date(2031,5,3), "Locker"),
    Part("Latch", 31, date(2031,5,4), "Pantry"),
    Part("Screw", 16, date(2031,5,5), "Drawer"),
]


def store(title: str):
    _mark("write")
    raise AssertionError("No submission expected")


def stock(cursor=None, limit=2, *, station: Literal["All", "Bench"]="All") -> hug.Page[Part]:
    _mark(f"{station} {limit} {cursor or 'first'}")
    rows = _parts if station == "All" else _parts[:1] + _parts[2:]
    start = 0 if cursor is None else int(cursor)
    end = start + limit
    return hug.Page(rows[start:end], str(end) if end < len(rows) else None)


hug.refresh(stock, after=store)
"""
)

NAMES = ("Hinge", "Bolt", "Latch", "Screw")
HIDDEN = ("Cabinet", "Locker", "Pantry", "Drawer", "private-example", "_internal")
CALLS = [
    "imported",
    "All 2 first",
    "All 2 2",
    "All 2 first",
    "Bench 2 first",
    "Bench 2 2",
    "Bench 2 first",
]


def projected(page):
    tree = safe(page)
    attrs = page.locator("[title], [role=tooltip]").evaluate_all(
        "(nodes) => nodes.map(n => [n.title, n.textContent]).flat().join(' ')"
    )
    assert not any(word in tree + attrs for word in HIDDEN), tree
    return tree


def resize(page, width):
    page.set_viewport_size({"width": width, "height": 1570})
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
    )


def verify(page, kind, rows, total):
    search = page.get_by_role("textbox", name=LABEL, exact=True)
    if kind == "summary":
        expect(search).to_have_count(0)
        unit = "record" if len(rows) == 1 else "records"
        expect(
            page.get_by_role(
                "group", name=f"{len(rows)} {unit} on this page Units total · {total}"
            )
        ).to_be_attached()
    else:
        expect(search).to_have_count(1)
        expect(button(page, "Clear search")).to_have_count(0)
        if kind == "selection":
            expect(button(page, "Clear selection")).to_have_count(0)
            pick(page, "Choose a record", f"1 · {rows[0]}")
            expect(button(page, "Clear selection")).to_be_attached()
    if kind == "calendar":
        for i, day in enumerate(("Friday", "Saturday", "Sunday", "Monday")):
            count = 1 if NAMES[i] in rows else 0
            expect(button(page, f"{day}, May {i + 2}, 2031, 1 record")).to_have_count(
                count
            )
    tree = projected(page).lower()
    for name in NAMES:
        if kind == "summary" or name not in rows:
            assert name.lower() not in tree, tree
        elif kind not in {"selection", "calendar"} or name == rows[0]:
            assert name.lower() in tree, tree
    if kind == "chart":
        assert f"{len(rows)} record" in tree and "2031" not in tree, tree


def local_search(page, kind, fragment, match):
    enter(page, LABEL, fragment)
    status = "1 of 2 on this page" if match else "No matches on this page."
    expect(page.get_by_role("group", name=status).first).to_be_attached()
    tree = projected(page).lower()
    for name in NAMES:
        if name != match or not match:
            assert name.lower() not in tree, tree
        elif kind != "selection":
            assert name.lower() in tree, tree


def inspect_chart(page):
    # The visual tooltip deliberately has no second accessibility label.
    # Compare in-memory pixels against a settled canvas while also checking
    # the single accessible caption and the complete request count.
    bar = page.get_by_text("Hinge, Units, 72", exact=True)
    expect(bar).to_have_count(1)
    bar.scroll_into_view_if_needed()
    page.mouse.move(1, 1)
    page.wait_for_timeout(450)
    original = page.screenshot()
    box = bar.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(850)
    expect(bar).to_have_count(1)
    assert projected(page).count("Hinge, Units, 72") == 1
    assert page.screenshot() != original, "The hovered chart did not change"
    page.mouse.move(1, 1)
    page.wait_for_timeout(700)
    assert page.screenshot() == original, "The chart tooltip did not dismiss"


def check(page, kind, check_search_reset):
    resize(page, 1320)
    expect(button(page, "Older")).to_be_enabled()
    expect(button(page, "Newest")).to_have_count(0)
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    newest = NAMES[:2]
    older = NAMES[2:]
    bench = (NAMES[0], NAMES[2])
    verify(page, kind, newest, 126)
    if kind == "chart":
        inspect_chart(page)
    if kind != "summary":
        local_search(page, kind, "cabi", None)
        clear = button(page, "Clear search")
        clear.hover()
        # Flutter's Clear search tooltip intentionally excludes semantics.
        # Check the exposed labels and any DOM tooltip while hovered.
        page.wait_for_timeout(650)
        projected(page)
        clear.click()
        expect(clear).to_have_count(0)
        local_search(page, kind, "lat", None)
        if not check_search_reset:
            click(page, "Clear search")
            expect(clear).to_have_count(0)
    assert not actions, actions
    click(page, "Older")
    expect(button(page, "Newest")).to_be_enabled()
    expect(button(page, "Older")).to_have_count(0)
    verify(page, kind, older, 47)
    if kind != "summary":
        local_search(page, kind, "priv", None)
        local_search(page, kind, "LaT", "Latch")
    for width in (390, 1320):
        resize(page, width)
        if kind == "summary":
            verify(page, kind, older, 47)
        else:
            expect(
                page.get_by_role("group", name="1 of 2 on this page").first
            ).to_be_attached()
            projected(page)
    if kind != "summary" and not check_search_reset:
        click(page, "Clear search")
        expect(clear).to_have_count(0)
    assert actions == ["read"], actions
    click(page, "Newest")
    expect(button(page, "Older")).to_be_enabled()
    verify(page, kind, newest, 126)
    pick(page, "Station · Stock All", "Bench")
    expect(button(page, "Station · Stock Bench")).to_be_attached()
    assert actions == ["read"] * 2, actions
    with exchange(page, "action", "read"):
        click(page, "Apply filters · Stock")
    resize(page, 1320)
    expect(button(page, "Older")).to_be_enabled()
    verify(page, kind, bench, 103)
    click(page, "Older")
    expect(button(page, "Newest")).to_be_enabled()
    expect(button(page, "Older")).to_have_count(0)
    verify(page, kind, ("Screw",), 16)
    click(page, "Newest")
    expect(button(page, "Older")).to_be_enabled()
    verify(page, kind, bench, 103)
    assert actions == ["read"] * 5, actions


def trial(browser, root, launcher, kind, check_search_reset):
    source = root / MODULE
    source.write_bytes(PAGED)
    layout = root / "hug.layout.toml"
    layout.write_text(settings(kind), encoding="utf-8")
    before = layout.read_bytes()
    info = json.loads(
        subprocess.check_output(
            [
                launcher,
                "hug",
                "library",
                source.stem,
                "--project",
                "--root",
                ".",
                "--json",
            ],
            cwd=root,
        )
    )
    assert info["paged_readers"] == {"stock": 2}
    assert (
        info["visual"]["design"]["results"][f"{MODULE}:stock"]["shared"]["kind"] == kind
    )
    assert not (root / "calls").exists()
    with visit(browser, root, [launcher, "hug", "web", "--no-open", MODULE]) as page:
        try:
            check(page, kind, check_search_reset)
        except Exception:
            print(safe(page))
            raise
    calls = (root / "calls").read_text().splitlines()
    assert calls == CALLS, calls
    assert source.read_bytes() == PAGED and layout.read_bytes() == before


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument(
        "--check-search-reset",
        action="store_true",
        help="Navigate with a query still entered and require it to clear on Older and Newest.",
    )
    args = parser.parse_args()
    launcher = args.launcher.resolve()
    subprocess.run(
        [
            launcher,
            "python",
            "-IB",
            "-c",
            "from importlib.util import find_spec; assert find_spec('hug_studio') is None",
        ],
        check=True,
    )
    with sync_playwright() as driver, driver.chromium.launch() as browser:
        for kind in RULES:
            print("Checking", kind, flush=True)
            with tempfile.TemporaryDirectory() as directory:
                trial(browser, Path(directory), launcher, kind, args.check_search_reset)
    print(f"Verified {len(RULES)} paged views with six reads and zero writes each.")

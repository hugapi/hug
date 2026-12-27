"""Check local search and spoken labels across independent Flutter result views."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import safe

MODULE = "inventory.py"
SOURCE = b"""from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

@dataclass
class Part:
    label: str
    units: int
    day: date
    shelf: str
    _internal: str = field(default='private-example', init=False)


_parts: list[Part] = [
    Part('Hinge', 72, date(2031,5,2), 'Cabinet'),
    Part('Bolt', 54, date(2031,5,3), 'Locker'),
]


def store(part: Part):
    Path('written').touch()
    _parts.append(part)


def stock() -> list[Part]:
    return _parts
"""

RULES = {
    "calendar": 'title="label"\ntime="day"',
    "chart": 'title="label"\nmetric="units"',
    "selection": 'title="label"',
    "custom": 'title="label"\nbadge="units"\nformat="uppercase"\ncompanion="table"',
    "json": "",
    "grid": 'title="label"',
    "cards": 'title="label"',
    "list": 'title="label"',
    "timeline": 'title="label"\ntime="day"',
    "table": "",
    "auto": "",
    "summary": 'metric="units"',
}

LABEL = "Search this page · Stock"
DATE = "Friday, May 2, 2031"


def projected(page):
    tree = safe(page)
    assert all(
        value not in tree for value in ("Cabinet", "Locker", "private-example")
    ), tree
    return tree


def filter_page(page, query, matched):
    enter(page, LABEL, query)
    if matched:
        expect(
            page.get_by_role("group", name="1 of 2 on this page").first
        ).to_be_attached()
        assert "1 of 2 on this page" in projected(page)
    else:
        expect(
            page.get_by_role("group", name="No matches on this page.")
        ).to_be_attached()
        tree = projected(page).lower()
        assert "hinge" not in tree and "bolt" not in tree, tree


def filtered_view(page, kind):
    if kind == "selection" and not button(page, "Clear selection").count():
        button(page, "Choose a record").click()
        page.get_by_role("menuitem", name="1 · Hinge", exact=True).click()
        expect(button(page, "Clear selection")).to_be_attached()
    if kind == "calendar":
        expect(button(page, DATE + ", 1 record")).to_be_attached()
        expect(page.get_by_role("heading", name=DATE, exact=True)).to_be_attached()
        expect(button(page, "Saturday, May 3, 2031, 1 record")).to_have_count(0)
    if kind == "timeline":
        expect(page.get_by_role("heading", name="Day, 2031-05-02")).to_be_attached()
    if kind in {"table", "custom", "auto"}:
        expect(
            page.get_by_role("row", name="Label, Hinge Units, 72 Day, 2031-05-02")
        ).to_be_attached()
    tree = projected(page)
    assert "hinge" in tree.lower() and "72" in tree and "bolt" not in tree.lower(), tree
    if kind == "chart":
        assert "Hinge, Units, 72" in tree and "2031" not in tree, tree
    elif kind == "custom":
        assert "HINGE Units: 72" in tree and "Same page · table" in tree, tree
    elif kind == "json":
        assert "JSON of this page’s display strings" in tree
        assert (
            r"[ { \"label\": \"Hinge\", \"units\": \"72\", \"day\": \"2031-05-02\" } ]"
            in tree
        ), tree
    else:
        assert "Label, Hinge" in tree and "2031-05-02" in tree, tree


def check(page, kind):
    page.set_viewport_size({"width": 1320, "height": 1480})
    expect(button(page, "Store")).to_be_enabled()
    search = page.get_by_role("textbox", name=LABEL, exact=True)
    if kind == "summary":
        # Aggregates do not expose a local row filter, even when inherited.
        expect(search).to_have_count(0)
        expect(
            page.get_by_role(
                "group", name="Stock 2 records on this page Units total · 126"
            )
        ).to_be_attached()
        tree = projected(page)
        assert "Hinge" not in tree and "Bolt" not in tree
        return
    expect(search).to_have_count(1)
    projected(page)
    posts = []
    page.on(
        "request", lambda req: posts.append(req.url) if req.method == "POST" else None
    )
    # Search fragments so the textbox's own value cannot mask an accidental
    # disclosure in the accessibility tree. Shelf is public but not projected.
    filter_page(page, "cabi", False)
    filter_page(page, "priv", False)
    if kind == "chart":
        # Day is approved for the view but unused by this chart.
        filter_page(page, "2031", False)
    filter_page(page, "hIn", True)
    filtered_view(page, kind)
    filter_page(page, "72", True)
    filtered_view(page, kind)
    button(page, "Clear search").click()
    expect(button(page, "Clear search")).to_have_count(0)
    if kind == "selection":
        # The original selection remains present on this loaded page.
        expect(button(page, "2 · Hinge")).to_be_attached()
        expect(button(page, "Clear selection")).to_be_attached()
        expect(button(page, "Refresh")).to_be_enabled()
        filter_page(page, "Bol", True)
        expect(button(page, "Choose a record")).to_be_attached()
        expect(button(page, "Clear selection")).to_have_count(0)
        button(page, "Clear search").click()
        expect(button(page, "Choose a record")).to_be_attached()
        expect(button(page, "Clear selection")).to_have_count(0)
    else:
        filter_page(page, "Bol", True)
    if kind == "table":
        expect(
            page.get_by_role("row", name="Label, Bolt Units, 54 Day, 2031-05-03")
        ).to_be_attached()
    assert not posts, posts


def trial(browser, root, app, repeat_clear):
    (root / MODULE).write_bytes(SOURCE)
    for kind, rule in RULES.items():
        if repeat_clear and kind != "table":
            continue
        print("Checking", kind, flush=True)
        layout = f"""[modules."inventory.py"]
layout="stack"
[visual."inventory.py"]
version=1
[visual."inventory.py".results."inventory.py:stock".shared]
kind="{kind}"
fields=["label","units","day"]
search=true
{rule}
"""
        (root / "hug.layout.toml").write_text(layout, encoding="utf-8")
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            check(page, kind)
        assert not (root / "written").exists()
        assert (root / MODULE).read_bytes() == SOURCE


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path, help="App-only launcher wrapper")
    parser.add_argument(
        "--repeat-clear",
        action="store_true",
        help="Run only the clear and retype regression on a table.",
    )
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(browser, Path(directory), args.launcher.resolve(), args.repeat_clear)

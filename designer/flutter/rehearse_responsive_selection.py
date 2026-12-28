"""Check duplicate-label selection across responsive views of a loaded snapshot."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from projection_fixture import LABEL, MODULE, settings
from rehearse import button, enter, visit
from rehearse_paged_gallery import MODEL, projected, resize
from rehearse_visual import exchange, pick

SOURCE = (
    MODEL
    + b"""
import hug


def _mark(event):
    with open("calls", "a") as stream:
        print(event, file=stream)


def store(label: str):
    _mark("write")
    raise AssertionError("No submission expected")


def stock() -> list[Part]:
    _mark("read")
    return [
        Part("Hinge", 72, date(2031,5,2), "Cabinet"),
        Part("Hinge", 54, date(2031,5,3), "Locker"),
        Part("Hinge", 31, date(2031,5,4), "Pantry"),
    ]


hug.refresh(stock, after=store)
"""
)

LAYOUT = (
    settings("selection")
    + """
[visual."inventory.py".results."inventory.py:stock".narrow]
kind="cards"
fields=["label","day"]
"""
)


def cleared(page):
    expect(button(page, "Choose a record")).to_be_attached()
    expect(button(page, "Clear selection")).to_have_count(0)
    assert "Units" not in projected(page)


def selected(page):
    expect(button(page, "3 · Hinge")).to_be_attached()
    expect(button(page, "Clear selection")).to_be_attached()
    tree = projected(page)
    assert "Units 31" in tree and "2031-05-04" in tree, tree
    assert "Units 54" not in tree and "Units 72" not in tree, tree


def narrow(page):
    resize(page, 390)
    expect(button(page, "Clear selection")).to_have_count(0)
    expect(button(page, "Choose a record")).to_have_count(0)
    tree = projected(page)
    assert "Units" not in tree and "3 · Hinge" not in tree, tree
    assert all(f"2031-05-0{day}" in tree for day in (2, 3, 4)), tree


def check(page):
    resize(page, 1100)
    cleared(page)
    actions = []
    page.on(
        "request",
        lambda req: actions.append(
            req.post_data_json["action"] if req.method == "POST" else req.method
        ),
    )

    pick(page, "Choose a record", "3 · Hinge")
    selected(page)
    enter(page, LABEL, "72")
    expect(page.get_by_role("group", name="1 of 3 on this page").first).to_be_attached()
    cleared(page)
    button(page, "Clear search").click()
    expect(button(page, "Clear search")).to_have_count(0)
    cleared(page)
    narrow(page)
    resize(page, 1100)
    cleared(page)
    assert not actions, actions

    # Even identical rows in a new snapshot must not revive a parked selection.
    pick(page, "Choose a record", "3 · Hinge")
    selected(page)
    narrow(page)
    with exchange(page, "action", "read"):
        button(page, "Refresh").click()
    expect(button(page, "Refresh")).to_be_enabled()
    resize(page, 1100)
    cleared(page)
    assert actions == ["read"], actions

    pick(page, "Choose a record", "3 · Hinge")
    selected(page)
    narrow(page)
    resize(page, 1100)
    expect(
        page.get_by_role(
            "group", name="Select a record on this page to see its details."
        )
    ).to_be_attached()
    assert actions == ["read"], actions
    selected(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path, help="Installed app-only launcher")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as driver:
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        (root / "hug.layout.toml").write_text(LAYOUT, encoding="utf-8")
        command = [args.launcher.resolve(), "hug", "web", "--no-open", MODULE]
        with driver.chromium.launch() as browser, visit(browser, root, command) as page:
            try:
                check(page)
            except Exception:
                print(projected(page), (root / "calls").read_text().splitlines())
                raise
        assert (root / "calls").read_text().splitlines() == ["read", "read"]
    print(
        "Verified responsive selection, filter removal and snapshot reset with two reads and no writes."
    )

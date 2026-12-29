"""Verify synchronized sidebar destination selection and independent saved app drafts."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, compare, exchange

MODULE = "workshop.py"
FILES = {
    MODULE: """from pathlib import Path

with Path("imports").open("a") as log:
    log.write("i")


def log_visit(visitor: str) -> str:
    Path("submitted").touch()
    return visitor


def check_stock(item: str) -> str:
    Path("submitted").touch()
    return item


def reconcile(ledger: str) -> str:
    Path("submitted").touch()
    return ledger
""",
    "workshop.hug.toml": """[log_visit]
title="Guest book"

[check_stock]
title="Shelf report"

[check_stock.fields.item]
label="Material"

[reconcile]
title="Invoices"
""",
    "hug.layout.toml": """[modules."workshop.py"]
layout="sidebar"
order=["workshop.py:log_visit","workshop.py:check_stock"]
groups={"workshop.py:log_visit"="Front desk","workshop.py:check_stock"="Warehouse"}
hidden=["workshop.py:reconcile"]
""",
}


def fixture(root):
    for name, content in FILES.items():
        (root / name).write_text(content)


GUEST = "Guest book Front desk / log_visit"
STOCK = "Shelf report Warehouse / check_stock"


def check(root, *, launched=False):
    expected = dict(FILES)
    if launched:
        expected["imports"] = "i"
    assert set(root.iterdir()) == {root / name for name in expected}
    for name, data in expected.items():
        assert (root / name).read_bytes() == data.encode(), name


def search(page, pane, query):
    entry = page.get_by_role("textbox", name="Search tools", exact=True).nth(pane)
    entry.click()
    expect(entry).to_be_focused()
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
    )
    page.keyboard.press("Control+a")
    page.keyboard.press("Backspace")
    if query:
        page.keyboard.type(query, delay=25)
    expect(entry).to_have_value(query)


def filters(page, pane, panes):
    # Only one chooser is being filtered. Even hidden tools with matching
    # public Python names and labels must never become destinations.
    for term in ("Invoices", "reconcile", "ledger"):
        search(page, pane, term)
        expect(page.get_by_text("No matching tools", exact=True)).to_have_count(1)
        expect(button(page, GUEST)).to_have_count(panes - 1)
        expect(button(page, STOCK)).to_have_count(panes - 1)
    for term in ("WAREhouse", "shelf", "material", "check_stock"):
        search(page, pane, term)
        expect(button(page, STOCK)).to_have_count(panes)
        expect(button(page, GUEST)).to_have_count(panes - 1)
        expect(page.get_by_text("No matching tools", exact=True)).to_have_count(0)


def studio(browser, root, launcher):
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        compare(page)
        page.set_viewport_size({"width": 1680, "height": 1450})
        expect(
            page.get_by_role("textbox", name="Search tools", exact=True)
        ).to_have_count(2)
        for name in (GUEST, STOCK):
            expect(button(page, name)).to_have_count(2)
        visitor = button(page, "Select Field visitor")
        material = button(page, "Select Field item")
        expect(visitor).to_have_count(2)
        for pane in (0, 1):
            filters(page, pane, 2)
            expect(visitor).to_have_count(2)
            if pane:
                button(page, STOCK).nth(pane).click()
            else:
                page.keyboard.press("Enter")
            expect(material).to_have_count(2)
            expect(visitor).to_have_count(0)
            button(page, "Clear tool search").click()
            expect(button(page, GUEST)).to_have_count(2)
            button(page, GUEST).nth(1 - pane).click()
            expect(visitor).to_have_count(2)
            expect(material).to_have_count(0)
            expect(button(page, "Review changes")).to_be_disabled()
            check(root)
        search(page, 0, "warehouse")
        search(page, 1, "desk")
        page.set_viewport_size({"width": 390, "height": 970})
        entries = page.get_by_role("textbox", name="Search tools", exact=True)
        for index, term in [(1, "warehouse"), (2, "desk")]:
            button(page, f"Show preview {index}").click()
            expect(
                page.get_by_role("button", name=f"Preview {index} size")
            ).to_be_attached()
            expect(entries).to_have_count(1)
            expect(button(page, STOCK if index == 1 else GUEST)).to_have_count(1)
            expect(button(page, GUEST if index == 1 else STOCK)).to_have_count(0)
            entries.click()
            expect(entries).to_have_value(term)
        page.set_viewport_size({"width": 1680, "height": 1450})
        expect(entries).to_have_count(2)
        expect(button(page, STOCK)).to_have_count(1)
        expect(button(page, GUEST)).to_have_count(1)
        entries.first.click()
        expect(entries.first).to_have_value("warehouse")
        entries.last.click()
        expect(entries.last).to_have_value("desk")
        check(root)
    check(root)
    print(
        "Studio: each chooser filtered independently, both selections synchronized, source untouched.",
        flush=True,
    )


def application(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", MODULE]) as page:
        expect(button(page, GUEST)).to_be_attached()
        expect(button(page, STOCK)).to_be_attached()
        actions = []
        page.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        for hidden in ("Invoices", "reconcile", "Ledger"):
            assert hidden not in page.locator("body").aria_snapshot()
        visitor = page.get_by_role("textbox", name="Visitor (required)", exact=True)
        material = page.get_by_role("textbox", name="Material (required)", exact=True)
        enter(page, "Visitor (required)", "Sam")
        filters(page, 0, 1)
        # Flutter restores the backing value to the HTML input on focus.
        visitor.click()
        expect(visitor).to_have_value("Sam")
        search(page, 0, "material")
        page.keyboard.press("Enter")
        enter(page, "Material (required)", "Oak")
        page.set_viewport_size({"width": 390, "height": 900})
        material.click()
        expect(material).to_have_value("Oak")
        search(page, 0, "e")
        page.keyboard.press("Enter")
        expect(material).to_be_attached()
        page.keyboard.press("Escape")
        expect(
            page.get_by_role("textbox", name="Search tools", exact=True)
        ).to_have_value("")
        search(page, 0, "desk")
        button(page, GUEST).click()
        visitor.click()
        expect(visitor).to_have_value("Sam")
        search(page, 0, "material")
        button(page, STOCK).click()
        material.click()
        expect(material).to_have_value("Oak")
        page.set_viewport_size({"width": 1250, "height": 900})
        search(page, 0, "")
        expect(button(page, GUEST)).to_be_attached()
        material.click()
        expect(material).to_have_value("Oak")
        assert not actions, actions
    check(root, launched=True)
    print(
        "App: both drafts retained through filtering, switching and resize, no submissions.",
        flush=True,
    )


def nested_fixture(root):
    fixture(root)
    source = root / MODULE
    with source.open("a") as f:
        f.write(
            '\n\ndef inspect_order(order: str = "Birch") -> str:\n    Path("submitted").touch()\n    return order\n'
        )
    with (root / "hug.layout.toml").open("a") as f:
        f.write("""
[visual."workshop.py"]
version=1
blocks=[
  {id="front",kind="column",label="Visitor desk",children=[
    {id="guest",kind="tool",target="workshop.py:log_visit"},
    {id="inventory",kind="tool",target="workshop.py:check_stock",inputs={item={narrow={label="Stock code"}}}},
    {id="accounts",kind="tool",target="workshop.py:reconcile"}
  ]}
]
""")


def nested(browser, root, editor, runtime):
    nested_fixture(root)
    before = {f: f.read_bytes() for f in root.iterdir()}
    for start, args, panes in ((editor, ["design", "--web"], 2), (runtime, ["web"], 1)):
        with visit(browser, root, [start, "hug", *args, "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 1680, "height": 1450})
            if start == editor:
                compare(page)
            desk = button(page, "Visitor desk Front desk / log_visit")
            orders = button(page, "Inspect Order Other tools / inspect_order")
            expect(desk).to_have_count(panes)
            expect(orders).to_have_count(panes)
            for term in ("Material", "Warehouse", "check_stock"):
                search(page, 0, term)
                expect(desk).to_have_count(panes)
                expect(orders).to_have_count(panes - 1)
            search(page, 0, "Stock code")
            expect(desk).to_have_count(panes - 1)
            if panes == 2:
                search(page, 1, "Material")
                expect(desk).to_have_count(0)
                search(page, 1, "Stock code")
                expect(desk).to_have_count(1)
                search(page, 1, "")
            else:
                for width in (390, 1200, 390):
                    page.set_viewport_size({"width": width, "height": 1100})
                    expect(desk).to_have_count(int(width == 390))
                search(page, 0, "Material")
                expect(desk).to_have_count(0)
            for term in ("Ledger", "Birch"):
                search(page, 0, term)
                expect(page.get_by_text("No matching tools", exact=True)).to_have_count(
                    1
                )
            assert not (root / "submitted").exists()
            assert {f: f.read_bytes() for f in before} == before
            if panes == 2:
                assert not (root / "imports").exists()
            else:
                assert (root / "imports").read_text() == "i"
    print(
        "Nested controls indexed by caption without defaults or hidden tools.",
        flush=True,
    )


def restore(browser, root, editor, runtime):
    fixture(root)
    path = root / "hug.layout.toml"
    path.write_text(
        path.read_text().replace(
            '"Warehouse"}', '"Warehouse","workshop.py:reconcile"="Front desk"}'
        )
    )
    original = path.read_bytes()
    labels = [GUEST, "Invoices Front desk / reconcile", STOCK]

    def ordered(page, panes):
        for i in range(panes):
            boxes = []
            for caption in labels:
                item = button(page, caption)
                expect(item).to_have_count(panes)
                boxes.append(item.nth(i).bounding_box()["y"])
            assert boxes[0] < boxes[1] < boxes[2], boxes

    command = [editor, "hug", "design", "--web", "--no-open", MODULE]
    for fresh in (True, False):
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1700, "height": 1600})
            compare(page)
            if fresh:
                expect(button(page, labels[1])).to_have_count(0)
                click(page, "Restore Invoices")
                ordered(page, 2)
                click(page, "Undo")
                expect(button(page, labels[1])).to_have_count(0)
                click(page, "Redo")
                ordered(page, 2)
                with exchange(page, "op", "adaptive_layout"):
                    click(page, "Review changes")
                expect(button(page, "Save changes")).to_be_enabled()
                assert path.read_bytes() == original
                with exchange(page, "op", "adaptive_layout"):
                    click(page, "Save changes")
                expect(button(page, "Review changes")).to_be_disabled()
            ordered(page, 2)
        assert not (root / "imports").exists()
    with visit(browser, root, [runtime, "hug", "web", "--no-open", MODULE]) as page:
        ordered(page, 1)
    assert not (root / "submitted").exists()
    assert (root / MODULE).read_text() == FILES[MODULE]
    print(
        "Restored group order survived undo, redo, save, reopen and independent launch.",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        root = Path(directory)
        fixture(root)
        studio(browser, root, args.launcher.resolve(strict=True))
        application(browser, root, args.app_launcher.resolve(strict=True))
        with tempfile.TemporaryDirectory() as grouped:
            nested(
                browser,
                Path(grouped),
                args.launcher.resolve(strict=True),
                args.app_launcher.resolve(strict=True),
            )
        with tempfile.TemporaryDirectory() as restored:
            restore(
                browser,
                Path(restored),
                args.launcher.resolve(strict=True),
                args.app_launcher.resolve(strict=True),
            )

"""Compare protected page drafts in two simulated sizes in installed web studio."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_page_compare_native import RETIRE
from rehearse_previews import choose, size
from rehearse_visual import click, pick, safe

MODULE = "shelf.py"
SOURCE = """import hug
from tools import identify, register, recent

hug.site(navigation=[("Workshop", "/")], accent="#245c90")


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    intake = hug.form(register, button="Register piece")
    return hug.column(
        hug.heading("Tool shelf"),
        intake,
        hug.table(recent, columns=["label"], page_size=2, refresh_on=intake.success),
    )
"""
TOOLS = """from pathlib import Path
from dataclasses import dataclass

import hug

Path("imported").touch()


@dataclass
class Piece:
    label: str


def identify(request) -> str:
    Path("provider").touch()
    raise PermissionError


def register(material: str, *, _actor) -> str:
    Path("submitted").touch()
    return "Registered"


def recent(cursor=None, limit=2, *, _actor) -> hug.Page[Piece]:
    Path("read").touch()
    return hug.Page([Piece("private-example")])
"""


def picker(root, browser, launcher):
    root.mkdir()
    (root / "retire.py").write_bytes(RETIRE)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", "retire.py"]
    ) as page:
        page.set_viewport_size({"width": 1630, "height": 1560})
        click(page, "Compare page sizes")
        expect(button(page, "Close page preview")).to_be_enabled()
        snapshot = safe(page)
        assert snapshot.count("Destructive action") == 2 and "ID 10" not in snapshot, (
            snapshot
        )
        for name in ("Choose Project", "Archive project"):
            controls = button(page, name)
            expect(controls).to_have_count(2)
            for control in controls.all():
                expect(control).to_be_disabled()
    assert {file.name: file.read_bytes() for file in root.iterdir()} == {
        "retire.py": RETIRE
    }


def trial(root, browser, launcher):
    source = root / MODULE
    tools = root / "tools.py"
    layout = root / "hug.layout.toml"
    settings = """[appearance.project]
version=1
rules={shared={scale=110, accent="#225e98"}}
[appearance."shelf.py"]
version=1
rules={narrow={scale=115}}
[appearance."shelf.py:workshop"]
version=1
rules={narrow={scale=120}}
[appearance."shelf.py:private_example"]
version=1
rules={wide={accent="#111122"}}
"""
    layout.write_text(settings)
    source.write_text(SOURCE)
    tools.write_text(TOOLS)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        page.set_viewport_size({"width": 1630, "height": 1560})
        expect(button(page, "Open page workshop · shelf.py")).to_be_enabled()
        expect(button(page, "Edit button")).to_be_enabled()
        assert "Guarded page" in safe(page)
        operations = []
        page.on(
            "request",
            lambda req: (
                operations.append(req.post_data_json["op"])
                if req.method == "POST"
                else None
            ),
        )

        def compare(
            *, title="Tool shelf", level=1, caption="Register piece", nav="Workshop"
        ):
            click(page, "Compare page sizes")
            expect(button(page, "Close page preview")).to_be_enabled()
            size(page, 1, "Wide web", "840 × 810")
            size(page, 2, "iPhone", "390 × 844")
            for axis in ("platform Linux", "renderer Web", "style sources"):
                expect(button(page, f"Preview 1 {axis}")).to_be_enabled()
            expect(
                page.get_by_role("heading", name=title, level=level, exact=True)
            ).to_have_count(2)
            expect(page.get_by_role("textbox", name="Material")).to_have_count(2)
            for name in (caption, nav, "Refresh"):
                controls = button(page, name)
                expect(controls).to_have_count(2)
                for control in controls.all():
                    expect(control).to_be_disabled()
            snapshot = safe(page)
            assert "Page preview" in snapshot and snapshot.count(nav) >= 2, snapshot
            assert (
                snapshot.count("Example 1") == snapshot.count("Example 2") == 2
                and "Example 3" not in snapshot
            ), snapshot

        def close():
            click(page, "Close page preview")
            expect(button(page, "Compare page sizes")).to_be_enabled()
            assert operations == [], operations

        compare()
        expect(button(page, "Show in page")).to_be_disabled()
        heading = page.get_by_role("heading", name="Tool shelf", exact=True).last
        box = heading.bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        expect(
            page.locator("flt-semantics").get_by_text(
                "Selected · heading · 0.0", exact=True
            )
        ).to_be_attached()
        pick(page, "Select layer", "table recent · 0.2")
        expect(
            page.locator("flt-semantics").get_by_text(
                "Selected · table recent · 0.2", exact=True
            )
        ).to_be_attached()
        click(page, "Show in page")
        expect(button(page, "Compare page sizes")).to_be_enabled()
        assert operations == [], operations
        compare()
        for index, scale in [(1, 110), (2, 120)]:
            click(page, f"Preview {index} style sources")
            expect(button(page, "Close")).to_be_attached()
            trace = safe(page)
            assert f"Text size · {scale}%" in trace and "project · shared" in trace, (
                trace
            )
            assert ("shelf.py:workshop · narrow" in trace) == (index == 2), trace
            assert "Accent · #245c90" in trace and "Inherits #225e98" in trace, trace
            assert "private_example" not in trace and "#111122" not in trace
            show = "Show all 3 text size sources"
            earlier = "110% from project · shared"
            if index == 2:
                assert "Inherits 115% from shelf.py · narrow" in trace, trace
                assert earlier not in trace, trace
                click(page, show)
                hide = "Hide earlier text size sources"
                expect(button(page, hide)).to_be_enabled()
                expanded = safe(page)
                assert earlier in expanded, expanded
                assert "private_example" not in expanded and "#111122" not in expanded
                click(page, hide)
                expect(button(page, show)).to_be_enabled()
                assert earlier not in safe(page)
            else:
                expect(button(page, show)).to_have_count(0)
                assert "shelf.py · narrow" not in trace, trace
            assert operations == [], operations
            click(page, "Close")
        choose(page, 1, "size", "Desktop · 1280 × 800")
        size(page, 1, "Desktop", "1280 × 800")
        choose(page, 2, "display options", "Dark appearance")
        headings = page.get_by_role("heading", name="Tool shelf", exact=True)
        first = headings.first.bounding_box()["height"]
        second = headings.last.bounding_box()["height"]
        choose(page, 2, "display options", "Enlarged text")
        assert headings.first.bounding_box()["height"] == first
        assert headings.last.bounding_box()["height"] >= 1.5 * second
        choose(page, 2, "sample state", "Single")
        size(page, 2, "iPhone", "390 × 844", "Single")
        snapshot = safe(page)
        assert snapshot.count("Example 1") == 2 and snapshot.count("Example 2") == 1, (
            snapshot
        )
        choose(page, 2, "sample state", "Denied")
        size(page, 2, "iPhone", "390 × 844", "Denied")
        size(page, 1, "Desktop", "1280 × 800")
        snapshot = safe(page)
        assert (
            "You do not have access to this example." in snapshot
            and snapshot.count("Example 1") == 1
        ), snapshot
        close()
        for action, label, value, key in (
            ("Appearance and navigation", "Label for /", "Repair desk", "nav"),
            ("Edit text", "Text", "Lending desk", "title"),
            ("Heading level", "Level", 3, "level"),
            ("Edit button", "Button caption", "Check in", "caption"),
        ):
            click(page, action)
            expect(button(page, "Cancel")).to_be_enabled()
            if key == "level":
                pick(page, label, "Level 3")
            else:
                enter(page, label, value)
            compare(**{key: value})
            expect(button(page, "Show in page")).to_have_count(0)
            close()
            if key == "level":
                expect(button(page, "Level Level 3")).to_be_enabled()
            else:
                field = page.get_by_role("textbox", name=label)
                field.click()
                expect(field).to_be_focused()
                expect(field).to_have_value(value)
            click(page, "Cancel")
            click(page, "Discard")
            expect(button(page, action)).to_be_enabled()
        compare()
        close()

    assert set(root.iterdir()) == {source, tools, layout}
    assert layout.read_text() == settings
    assert source.read_text() == SOURCE and tools.read_text() == TOOLS

    # A personalized page is read-only for text edits. Confirm that the
    # comparison never evaluates or renders even the literal around the actor.
    dynamic = SOURCE.replace(
        "        intake,",
        '        hug.text(f"Member canary {_actor}"),\n        intake,',
    )
    source.write_text(dynamic)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        page.set_viewport_size({"width": 1630, "height": 1560})
        expect(button(page, "Compare page sizes")).to_be_enabled()
        expect(button(page, "Edit button")).to_have_count(0)
        click(page, "Compare page sizes")
        expect(button(page, "Register piece")).to_have_count(2)
        snapshot = safe(page)
        assert (
            snapshot.count("Personalized text · Hidden in preview") == 2
            and "Member canary" not in snapshot
        ), snapshot
        click(page, "Close page preview")
    assert set(root.iterdir()) == {source, tools, layout}
    assert layout.read_text() == settings
    assert source.read_text() == dynamic and tools.read_text() == TOOLS


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            trial(Path(directory), browser, Path(sys.argv[1]).resolve())
            picker(Path(directory) / "archive", browser, Path(sys.argv[1]).resolve())
        finally:
            browser.close()
    print("Verified inert page comparison on protected drafts in installed web studio.")

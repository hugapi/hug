"""An independent narrow order should follow the next shared renderer."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_gallery import MODULE, READER, SOURCE
from rehearse_visual import click, exchange, safe

BASE = b"""# Keep this note.
[modules."inventory.py"]
layout="stack"

[visual."inventory.py"]
version=1
results={"inventory.py:stock"={shared={kind="list", fields=["label", "units"]}}}
"""


def trial(browser, root, studio, runtime):
    source = root / MODULE
    layout = root / "hug.layout.toml"
    source.write_bytes(SOURCE)
    layout.write_bytes(BASE)
    narrow = {"search": True, "fields": ["units", "label"]}
    for step in range(3):
        with visit(
            browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
        ) as page:
            page.set_viewport_size({"width": 1500, "height": 1460})
            click(page, "Stock Result")
            if step == 1:
                click(page, "Table")
            if step == 0:
                click(page, "Edit Wide result")
                click(page, "Table")
                click(page, "Edit Narrow result")
                click(page, "Cards")
                expect(
                    page.get_by_role("group", name="Cards · Narrow").first
                ).to_be_attached()
                click(page, "Undo")
                expect(
                    page.get_by_role("group", name="Table · Wide").first
                ).to_be_attached()
                expect(button(page, "Editing Narrow").first).to_be_attached()
                click(page, "Undo")
                expect(button(page, "Review changes")).to_be_disabled()
            else:
                click(page, "Edit Narrow result")
            switch = page.get_by_role("switch", name="Search this page")
            if step == 0:
                switch.dispatch_event("click")
                click(page, "Move units up")
                click(page, "Cards")
                click(page, "Reset kind")
            expect(switch).to_be_checked()
            expect(button(page, "Move units down")).to_be_attached()
            if step == 2:
                expect(button(page, "Review changes")).to_be_disabled()
                assert "Inherited · Shared · Table" in safe(page)
                break
            with exchange(page, "op", "adaptive_layout") as review:
                click(page, "Review changes")
            assert (
                review.value.request.post_data_json["visual"]["results"][READER][
                    "narrow"
                ]
                == narrow
            )
            with exchange(page, "op", "adaptive_layout") as saved:
                click(page, "Save changes")
            assert saved.value.json()["result"]["saved"]
            rules = tomllib.loads(layout.read_text())["visual"][MODULE]["results"][
                READER
            ]
            assert (
                rules["shared"]["kind"] == ("list" if step == 0 else "table")
                and rules["narrow"] == narrow
            )
            assert layout.read_bytes().startswith(b"# Keep this note.")
    assert source.read_bytes() == SOURCE and set(root.iterdir()) == {layout, source}
    with visit(browser, root, [runtime, "hug", "web", "--no-open", MODULE]) as page:
        expect(
            page.get_by_role("row", name="Label, Hinge Units, 12", exact=True)
        ).to_be_attached()
        effects = []
        page.on(
            "request",
            lambda r: effects.append(r.method) if r.method == "POST" else None,
        )
        for width in (390, 1200, 599):
            page.set_viewport_size({"width": width, "height": 1600})
            name = "Units, 12 Label, Hinge" if width < 600 else "Label, Hinge Units, 12"
            expect(page.get_by_role("row", name=name, exact=True)).to_be_attached()
            expect(page.get_by_role("textbox", name="Search this page")).to_have_count(
                int(width < 600)
            )
        enter(page, "Search this page", "cabinet")
        expect(
            page.get_by_role("group", name="No matches on this page.")
        ).to_be_attached()
        assert not effects
    assert source.read_bytes() == SOURCE and (root / "imports").read_text() == "I"
    assert not (root / "written").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(
            browser,
            Path(directory),
            args.studio.resolve(),
            args.app_launcher.resolve(),
        )
    print(
        "Verified inherited table, independent search and field order without additional requests."
    )

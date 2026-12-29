"""Exercise membership review and the resulting read effects in separate processes."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_organization import switch
from rehearse_refresh import LINKED, app
from rehearse_visual import click, exchange, safe

BEFORE = b"""[visual."file.py"]
version = 1
members = ["file.py:stock"]
"""
EFFECT = "Opening the app can call file.py:stock."
TRIGGER = "Refresh file.py:stock after a successful submission to file.py:register."


def trial(root, browser, studio, runtime):
    source = root / "file.py"
    layout = root / "hug.layout.toml"
    source.write_bytes(LINKED)
    layout.write_bytes(BEFORE)
    # The public reader is manual until its writer joins the interface.
    with visit(
        browser, root, [runtime, "hug", "web", "--no-open", source.name]
    ) as page:
        expect(button(page, "Stock")).to_be_enabled()
        expect(button(page, "Register")).to_have_count(0)
    assert not (root / "trace").exists()
    (root / "imported").unlink()

    def check():
        assert set(root.iterdir()) == {source, layout}
        assert layout.read_bytes() == BEFORE and source.read_bytes() == LINKED

    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", source.name]
    ) as page:
        page.set_viewport_size({"width": 1490, "height": 1500})
        for option in ("Cancel", "Use automatic"):
            expect(switch(page)).to_be_checked()
            switch(page).dispatch_event("click")
            expect(button(page, "Use automatic")).to_be_enabled()
            preview = safe(page)
            assert EFFECT in preview and TRIGGER in preview, preview
            check()
            click(page, option)
        expect(switch(page)).not_to_be_checked()
        expect(button(page, "Exclude Register")).to_be_enabled()
        with exchange(page, "op", "adaptive_layout"):
            click(page, "Review changes")
        expect(button(page, "Save changes")).to_be_enabled()
        preview = safe(page)
        assert (
            EFFECT in preview and TRIGGER in preview and "Added to this view" in preview
        ), preview
        check()
        with exchange(page, "op", "adaptive_layout") as saved:
            click(page, "Save changes")
        assert saved.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
        automatic = layout.read_bytes() if layout.exists() else None
        for label, text in (
            ("Undo", "Automatic reads for file.py:stock stop"),
            ("Redo", EFFECT),
        ):
            for accept in (False, True):
                expect(button(page, "Save changes")).to_have_count(0)
                expect(button(page, "Cancel")).to_have_count(0)
                expect(button(page, label)).to_be_enabled()
                with exchange(page, "op", "adaptive_undo") as reversal:
                    click(page, label)
                expect(button(page, label + " layout")).to_be_enabled()
                assert (
                    reversal.value.json()["result"]["membership"]["scope"] == "file.py"
                )
                notice = safe(page)
                assert text in notice and (TRIGGER in notice) == (label == "Redo"), (
                    notice
                )
                if not accept:
                    click(page, "Cancel")
                    expect(button(page, label)).to_be_enabled()
                    assert (layout.read_bytes() if layout.exists() else None) == (
                        automatic if label == "Undo" else BEFORE
                    )
                    continue
                with exchange(page, "op", "adaptive_undo"):
                    click(page, label + " layout")
                expect(
                    button(page, "Redo" if label == "Undo" else "Undo")
                ).to_be_enabled()
                if label == "Undo":
                    check()
                else:
                    assert (
                        layout.read_bytes() if layout.exists() else None
                    ) == automatic
        click(page, "Exclude Register")
        click(page, "Review changes")
        expect(button(page, "Save changes")).to_be_enabled()
        assert "Automatic reads for file.py:stock stop" in safe(page)
        click(page, "Cancel")
    assert source.read_bytes() == LINKED
    assert not (root / "imported").exists() and not (root / "trace").exists()
    app(browser, root, runtime)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(Path(folder), browser, args.studio.resolve(), args.app_launcher.resolve())
    print(
        "Verified membership review, inert cancellation, read activation, denial, single refresh and read-only retry."
    )

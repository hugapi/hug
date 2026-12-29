"""Simulate a grouped save interrupted after staging, with a live editor draft."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, click, exchange, fixture, safe

MARKER = ".guibuilder-" + "a" * 32 + ".recovery"
PRIVATE = b"# private-canary\x00\xff"
HEADING = "Keep this draft"


def exercise(browser, root, backup, launcher, scope):
    original = fixture(root)
    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    path = root / "hug.layout.toml"
    marker = root / MARKER
    with visit(browser, root, command) as editor:
        editor.set_viewport_size({"width": 1440, "height": 980})
        click(editor, "Add heading")
        enter(editor, "Heading text", HEADING)
        click(editor, "Review changes")
        expect(button(editor, "Save changes")).to_be_enabled()
        marker.mkdir()
        (marker / "review.json").write_bytes(PRIVATE)
        with exchange(editor, "op", "adaptive_layout") as denied:
            click(editor, "Save changes")
        assert "interrupted" in denied.value.text(), denied.value.text()
        assert not path.exists()
        with visit(browser, root, command) as other:
            expect(
                other.get_by_text("Review interrupted saves", exact=True)
            ).to_be_attached()
            screen = safe(other)
            assert MARKER in screen and "private-canary" not in screen
            expect(button(other, "Save changes")).to_have_count(0)
            # Simulate a manual comparison, preserving other work separately.
            hand = (
                f"# Recorded by another editor\n[{scope}]\nlayout = 'stack'\n".encode()
            )
            path.write_bytes(hand)
            marker.rename(backup / MARKER)
            with exchange(other, "op", "rescan") as refreshed:
                button(other, "Refresh from disk").click()
            assert not refreshed.value.json()["result"].get("recovery")
            expect(
                other.get_by_text("Review interrupted saves", exact=True)
            ).to_have_count(0)
        expect(button(editor, "Select " + HEADING)).to_have_count(1)
        with exchange(editor, "op", "adaptive_layout") as stale:
            click(editor, "Review changes")
        assert not stale.value.json().get("ok")
        expect(button(editor, "Select " + HEADING)).to_have_count(1)
        click(editor, "Compare draft with disk")
        expect(button(editor, "Reload from disk")).to_be_enabled()
        screen = safe(editor)
        if scope == "project":
            assert "Resolved layout" in screen
        assert "stack" in screen and HEADING in screen and "Disk" in screen
        click(editor, "Cancel")
        expect(button(editor, "Select " + HEADING)).to_have_count(1)
        assert path.read_bytes() == hand
        assert (backup / MARKER / "review.json").read_bytes() == PRIVATE
    assert (root / MODULE).read_bytes() == original
    assert not (root / "imported").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
        base = Path(temp)
        launcher = parser.parse_args().launcher.resolve()
        browser = playwright.chromium.launch()
        try:
            for index, scope in enumerate(["modules.'activities.py'", "project"]):
                backup = base / str(index)
                root = backup / "project"
                root.mkdir(parents=True)
                exercise(browser, root, backup, launcher, scope)
        finally:
            browser.close()
    print(
        "Interrupted save refused. Preserved draft, recovery bytes and concurrent edit."
    )


if __name__ == "__main__":
    main()

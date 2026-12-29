"""Verify inherited comparison, reset and stale layout history."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, click, exchange, fixture, safe

BASE = b"# Keep this project note\r\n[project]\r\nlayout = 'stack' # shared\r\n\r\n[appearance.project]\r\nversion = 1\r\nrules = {shared = {scale = 105}}\r\n"
OTHER = BASE.replace(b"stack", b"grid").replace(b"105", b"115")
TITLE = "Bench work"


def apply(page, history=None):
    op = "adaptive_undo" if history else "adaptive_layout"
    with exchange(page, "op", op) as review:
        click(page, history or "Review changes")
    receipt = review.value.json()["result"]
    assert TITLE in receipt["diff"]
    label = history + " layout" if history else "Save changes"
    expect(button(page, label)).to_be_enabled()
    with exchange(page, "op", op) as saved:
        click(page, label)
    assert saved.value.request.post_data_json["digest"] == receipt["digest"]
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()


def run(browser, root, studio):
    code = fixture(root)
    path = root / "hug.layout.toml"
    path.write_bytes(BASE)
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        page.set_viewport_size({"width": 1450, "height": 1100})
        click(page, "Add heading")
        enter(page, "Heading text", TITLE)
        path.write_bytes(OTHER)
        for decision in ["Cancel", "Reload from disk"]:
            click(page, "Compare draft with disk")
            expect(button(page, "Reload from disk")).to_be_enabled()
            text = safe(page)
            assert all(
                v in text
                for v in [
                    TITLE,
                    "Resolved layout",
                    "appearance",
                    "105",
                    "115",
                    "stack",
                    "grid",
                ]
            ), text[-1300:]
            click(page, decision)
            expect(button(page, "Select " + TITLE)).to_have_count(
                2 if decision == "Cancel" else 0
            )
            assert path.read_bytes() == OTHER
        click(page, "Add heading")
        enter(page, "Heading text", TITLE)
        apply(page)
        saved = path.read_bytes()
        assert saved.startswith(OTHER)
        apply(page, "Undo")
        assert path.read_bytes() == OTHER
        apply(page, "Redo")
        assert path.read_bytes() == saved
        click(page, "Reset content and views")
        apply(page)
        assert path.read_bytes() == OTHER, repr(path.read_bytes())
        apply(page, "Undo")
        assert path.read_bytes() == saved
        changed = saved.replace(b"115", b"110")
        path.write_bytes(changed)
        with exchange(page, "op", "adaptive_undo") as stale:
            click(page, "Redo")
        assert not stale.value.json().get("ok")
        assert path.read_bytes() == changed
    assert (root / MODULE).read_bytes() == code and not (root / "imported").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            run(browser, Path(folder), parser.parse_args().studio.resolve())
        finally:
            browser.close()
    print(
        "Verified inherited comparison, exact reset, undo/redo and stale redo refusal"
    )

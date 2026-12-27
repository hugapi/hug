"""Verify a page-only scale change from review to an independent app."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick, safe

MODULE = "desk.py"
SCOPE = "desk.py:home"
SOURCE = b"""import hug
from pathlib import Path

Path("imported").touch()

def store(note: str):
    Path("called").touch()
    return note

@hug.page("/")
def home():
    return hug.column(hug.heading("Workshop"),hug.form(store))
"""
BASE = b"""# private configuration
[appearance.project]
version=1
rules={shared={scale=100}}
[appearance."desk.py:unrelated"]
version=1
rules={wide={scale=120}}
""".replace(b"\n", b"\r\n")


def save(page, action):
    op = "page_style" if action == "Review styles" else "page_style_undo"
    with exchange(page, "op", op) as review:
        click(page, action)
    info = review.value.json()["result"]
    assert SCOPE in str(info) and "unrelated" not in str(info)
    assert "private configuration" not in str(info)
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed the page styles").dispatch_event(
        "click"
    )
    with exchange(page, "op", op) as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **review.value.request.post_data_json,
        "acknowledged": True,
        "digest": info["digest"],
    }
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Page styles")).to_be_enabled()


def trial(browser, root, studio, runtime):
    source = root / MODULE
    layout = root / "hug.layout.toml"
    source.write_bytes(SOURCE)
    layout.write_bytes(BASE)
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1530})
        click(page, "Page styles")
        pick(page, "Text size 100%", "Text size 150%")
        pick(page, "Interaction outlines Standard", "Interaction outlines Strong")
        click(page, "Try outlines")
        click(page, "Show example error")
        assert "Example error" in safe(page)
        click(page, "Compare page sizes")
        click(page, "Preview 2 style sources")
        expect(button(page, "Close")).to_be_attached()
        trace = safe(page)
        assert (
            "Text size · 150%" in trace and SCOPE in trace and "unrelated" not in trace
        ), trace
        click(page, "Close")
        click(page, "Close page preview")
        assert layout.read_bytes() == BASE
        save(page, "Review styles")
        saved = layout.read_bytes()
        assert saved.startswith(BASE)
        assert tomllib.loads(saved.decode())["appearance"][SCOPE]["rules"] == {
            "shared": {"scale": 150, "interaction": "strong"}
        }
        save(page, "Undo")
        assert layout.read_bytes() == BASE
        save(page, "Redo")
        assert layout.read_bytes() == saved
    suffix = b"  # private configuration }"
    saved = saved.rstrip(b"\r\n") + suffix + b"\r\n"
    layout.write_bytes(saved)
    with visit(browser, root, command) as page:
        click(page, "Page styles")
        expect(button(page, "Text size 150%")).to_be_attached()
        click(page, "Reset page styles")
        save(page, "Review styles")
        reset = layout.read_bytes()
        assert tomllib.loads(reset.decode())["appearance"][SCOPE]["rules"] == {}
        assert reset.startswith(BASE) and reset.endswith(suffix + b"\r\n")
        save(page, "Undo")
        assert layout.read_bytes() == saved
    assert set(root.iterdir()) == {source, layout}
    heights = []
    for state in [saved, reset]:
        layout.write_bytes(state)
        with visit(browser, root, [runtime, "hug", "web", "--no-open", MODULE]) as page:
            heading = page.get_by_role("heading", name="Workshop", exact=True)
            expect(heading).to_be_attached()
            heights.append(heading.bounding_box()["height"])
            submit = button(page, "Store")
            expect(submit).to_be_enabled()
            submit.hover()
            page.wait_for_timeout(350)
            box = submit.bounding_box()
            page.mouse.move(2, 2)
            page.wait_for_timeout(350)
            assert submit.bounding_box() == box
            assert not (root / "called").exists()
    assert heights[0] > heights[1] * 1.35, heights
    assert source.read_bytes() == SOURCE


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
            browser, Path(directory), args.studio.resolve(), args.app_launcher.resolve()
        )
    print(
        "Verified live page style, inherited reset, exact reversal, independent app size."
    )

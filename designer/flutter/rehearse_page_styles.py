"""Verify a page-only scale change from review to an independent app."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_promotion import approve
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
        for name, automatic, explicit in [
            ("Spacing", "By direction", "18 px"),
            ("Corner radius", "By control", "12 px"),
        ]:
            reset = button(page, "Reset " + name.lower())
            expect(reset).to_be_disabled()
            pick(page, f"{name} {automatic}", f"{name} {explicit}")
            expect(reset).to_be_enabled()
            expect(button(page, f"{name} {explicit}")).to_be_attached()
            reset.dispatch_event("click")
            expect(button(page, f"{name} {automatic}")).to_be_attached()
            expect(reset).to_be_disabled()
        assert layout.read_bytes() == BASE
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


def spacing(browser, root, studio, runtime):
    source = root / MODULE
    layout = root / "hug.layout.toml"
    original = (
        SOURCE.replace(
            b'hug.heading("Workshop"),hug.form(store)',
            b'hug.heading("Alpha", level=2), hug.heading("Bravo", level=2)',
        )
        + b'\nhug.site(navigation=[("Workshop", "/")], spacing="compact")\n'
    )
    source.write_bytes(original)
    settings = b'[appearance."desk.py"]\nversion=1\nrules={shared={spacing=37}}\n'
    layout.write_bytes(settings)
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1530})
        click(page, "Page styles")
        expect(button(page, "Text size 100%")).to_be_attached()
        trace = safe(page)
        assert (
            "hug.site sets Spacing to 10 px" in trace
            and "Inherits 37 px from desk.py" in trace
        ), trace
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1530})
        click(page, "Appearance and navigation")
        for name, px, owner in [
            ("Default", 37, MODULE),
            ("Comfortable", 18, "hug.site"),
            ("Default", 37, MODULE),
        ]:
            pick(page, "Spacing", name)
            click(page, "Compare page sizes")
            click(page, "Preview 2 style sources")
            expect(button(page, "Close")).to_be_attached()
            trace = safe(page)
            assert f"Spacing · {px} px" in trace and f"{owner} · shared" in trace, trace
            click(page, "Close")
            click(page, "Close page preview")
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        assert (
            review.value.request.post_data_json["operation"]["site"]["spacing"] is None
        )
        assert source.read_bytes() == original
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
    assert set(root.iterdir()) == {source, layout}
    assert layout.read_bytes() == settings
    saved = source.read_bytes()
    assert b"spacing=" not in saved
    gaps = []
    for data in (original, saved):
        source.write_bytes(data)
        with visit(browser, root, [runtime, "hug", "web", "--no-open", MODULE]) as page:
            headings = [
                page.get_by_role("heading", name=name, exact=True)
                for name in ("Alpha", "Bravo")
            ]
            for h in headings:
                expect(h).to_be_attached()
            a, b = [h.bounding_box() for h in headings]
            gaps.append(b["y"] - a["y"] - a["height"])
    assert abs(gaps[1] - gaps[0] - 27) < 1, gaps
    assert not (root / "called").exists()


def keyed(browser, root, studio, runtime):
    first = b'hug.form(store,key="first",button="Keep first")'
    second = b'hug.row(hug.form(store,key="second",button="Keep second"))'
    original = SOURCE.replace(b"hug.form(store)", first + b", " + second)
    layout = root / "hug.layout.toml"
    source = root / MODULE
    source.write_bytes(original)
    layout.write_bytes(BASE)
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1510, "height": 1750})
        click(page, "Style form · second")
        expect(button(page, "Text size 100%")).to_be_attached()
        assert SCOPE + "/second" in safe(page)
        pick(page, "Text size 100%", "Text size 150%")
        click(page, "Compare page sizes")
        expect(button(page, "Close page preview")).to_be_attached()
        click(page, "Preview 2 style sources")
        expect(button(page, "Close")).to_be_attached()
        trace = safe(page)
        assert "Text size · 150%" in trace and SCOPE + "/second · shared" in trace, (
            trace
        )
        click(page, "Close")
        assert layout.read_bytes() == BASE
        click(page, "Close page preview")
        save(page, "Review styles")
        changed = layout.read_bytes()
        assert changed.startswith(BASE) and tomllib.loads(changed.decode())[
            "appearance"
        ][SCOPE + "/second"]["rules"] == {"shared": {"scale": 150}}
        save(page, "Undo")
        assert layout.read_bytes() == BASE
        save(page, "Redo")
        assert layout.read_bytes() == changed
    with visit(browser, root, command) as page:
        click(page, "Style form · second")
        expect(button(page, "Text size 150%")).to_be_attached()
        click(page, "Reset control styles")
        save(page, "Review styles")
        reset = layout.read_bytes()
        assert (
            tomllib.loads(reset.decode())["appearance"][SCOPE + "/second"]["rules"]
            == {}
        )
    assert source.read_bytes() == original and set(root.iterdir()) == {source, layout}
    for swapped in (False, True):
        if swapped:
            source.write_bytes(
                original.replace(first + b", " + second, second + b", " + first)
            )
        sizes = []
        for rules in [changed, reset]:
            layout.write_bytes(rules)
            with visit(
                browser, root, [runtime, "hug", "web", "--no-open", MODULE]
            ) as page:
                for name in ("Keep first", "Keep second"):
                    expect(button(page, name)).to_be_enabled()
                notes = page.get_by_role("textbox", name="Note")
                expect(notes).to_have_count(2)
                heights = [notes.nth(i).bounding_box()["height"] for i in range(2)]
                sizes.append(heights[::-1] if swapped else heights)
                assert not (root / "called").exists()
        print("Swapped", swapped, "styled vs reset", sizes, flush=True)
        assert sizes[0][0] == sizes[1][0] and sizes[0][1] > sizes[1][1], sizes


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
        with tempfile.TemporaryDirectory() as folder:
            keyed(
                browser,
                Path(folder),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        with tempfile.TemporaryDirectory() as folder:
            spacing(
                browser,
                Path(folder),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        trial(
            browser, Path(directory), args.studio.resolve(), args.app_launcher.resolve()
        )
    print(
        "Verified live page style, inherited reset, exact reversal, independent app size."
    )

"""Connect, disconnect and restore a saved table from the form that writes it."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange, pick, safe


def trial(root, browser, studio, app):
    source = root / "board.py"
    fixture = (HERE.parents[1] / "examples/board/board.py").read_text()
    source.write_text(
        fixture.replace("        create_post,", '        create_post, button="Send",')
        .replace("            refresh_on=composer.success,\n", "")
        .replace("            refresh_every=30,\n", "")
        .replace(
            "    return posts.recent",
            '    with open("reads","a") as stream:\n        stream.write("r")\n    return posts.recent',
        )
        .replace(
            "    posts.add(",
            '    with open("writes","a") as stream:\n        stream.write("w")\n    posts.add(',
        )
    )
    initial = source.read_bytes()
    assert b"refresh_" not in initial
    editor = [studio, "hug", "design", "--web", "--no-open", source.name]
    with visit(browser, root, editor) as page:
        page.set_viewport_size({"width": 1280, "height": 1300})
        expect(button(page, "Open page home · board.py")).to_be_enabled()
        page.get_by_role("button", name="Choose a table to refresh").dispatch_event(
            "click"
        )
        page.get_by_role("menuitem", name="recent_posts · 0.2").dispatch_event("click")
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        assert review.value.request.post_data_json["operation"] == {
            "kind": "connect",
            "binding": "composer",
            "path": [2],
        }
        assert "refresh_on=composer.success" in review.value.json()["result"]["diff"]
        assert source.read_bytes() == initial
        approve(page)
        expect(button(page, "Edit refresh of recent_posts · 0.2")).to_be_enabled()
        saved = source.read_bytes()
        assert (
            b"refresh_on=composer.success" in saved
            and "Refresh after composer.success" in safe(page)
        )
        # A short viewport forces actual movement between the placements.
        page.set_viewport_size({"width": 560, "height": 440})
        calls = []
        page.on(
            "request",
            lambda req: calls.append(req.method) if req.method == "POST" else None,
        )
        for name in ("table recent_posts · 0.2", "form composer · 0.1"):
            click(page, "Show " + name)
            expect(
                page.get_by_role("heading", name=name, exact=True)
            ).to_be_in_viewport()
        assert calls == [] and source.read_bytes() == saved
        page.set_viewport_size({"width": 1280, "height": 1300})
        click(page, "Edit refresh of recent_posts · 0.2")
        pick(page, "Refresh after", "No connection")
        click(page, "Review Python")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        assert b"refresh_on" not in source.read_bytes()
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert source.read_bytes() == saved
    assert set(root.iterdir()) == {source}
    with visit(browser, root, [app, "hug", "web", "--no-open", source.name]) as page:
        expect(button(page, "Send")).to_be_enabled()
        enter(page, "Email", "friend@example.test")
        enter(page, "Text", "Bring a lamp")
        click(page, "Send")
        expect(page.get_by_role("group", name="Bring a lamp")).to_be_attached()
        assert (root / "reads").read_bytes() == b"rr"
        assert (root / "writes").read_bytes() == b"w"
        assert (
            "friend@example.test"
            not in page.get_by_role("group", name="Bring a lamp").aria_snapshot()
        )
    assert source.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            trial(
                Path(folder),
                browser,
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified refresh editing from the writer, inverse review, independent write and one refresh."
    )

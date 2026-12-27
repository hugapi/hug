"""Exercise omitted Python display options with exact CRLF history in Chromium."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick

SOURCE = b"""from pathlib import Path
import hug

Path('imported').touch()

def send_note(text: str):
    Path('sent').touch()

@hug.page('/')
def compose():
    return hug.column(
        hug.heading('Workshop'),  # document title
        hug.form(send_note),  # keep me
    )
""".replace(b"\n", b"\r\n")
NAMED = SOURCE.replace(b"send_note),", b'send_note, button="Post message"),')
STYLED = NAMED.replace(b"'Workshop')", b"'Workshop', level=3)")


def change(page, source, before, after, *, command="Review Python", conflict=False):
    op = "manage" if command == "Review Python" else "reverse"
    with exchange(page, "op", op) as review:
        click(page, command)
    proposal = review.value.json()["result"]
    assert proposal["diff"] and source.read_bytes() == before
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
    if conflict:
        before += b"# external change\r\n"
        source.write_bytes(before)
    with exchange(page, "op", op) as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json["digest"] == proposal["digest"]
    if conflict:
        expect(
            page.get_by_text("Check the files before another save.", exact=False).first
        ).to_be_visible()
        assert source.read_bytes() == before
        return
    expect(button(page, "Redo" if command == "Undo" else "Undo")).to_be_enabled()
    assert source.read_bytes() == after, source.read_bytes()


def caption(page):
    expect(button(page, "Open page compose · app.py")).to_be_enabled()
    click(page, "Add button caption")
    enter(page, "Button caption", "Post message")


def check_app(browser, root, launcher, level, caption):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", "app.py"]) as page:
        expect(
            page.get_by_role("heading", name="Workshop", level=level)
        ).to_be_visible()
        expect(button(page, caption)).to_be_enabled()
    assert not (root / "sent").exists()
    (root / "imported").unlink()


def run(browser, root, studio, app):
    source = root / "app.py"
    source.write_bytes(SOURCE)
    command = [studio, "hug", "design", "--web", "--no-open", "app.py"]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1450})
        caption(page)
        change(page, source, SOURCE, NAMED)
        change(page, source, NAMED, SOURCE, command="Undo")
        change(page, source, SOURCE, NAMED, command="Redo")
        click(page, "Heading level")
        pick(page, "Level", "Level 3")
        change(page, source, NAMED, STYLED)
    assert set(root.iterdir()) == {source}
    check_app(browser, root, app, 3, "Post message")
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1450})
        click(page, "Heading level")
        page.get_by_role("checkbox", name="Use default level").dispatch_event("click")
        change(page, source, STYLED, NAMED)
        click(page, "Edit button")
        page.get_by_role("checkbox", name="Use default caption").dispatch_event("click")
        change(page, source, NAMED, SOURCE)
    assert set(root.iterdir()) == {source}
    check_app(browser, root, app, 1, "Send Note")
    with visit(browser, root, command) as page:
        caption(page)
        change(page, source, SOURCE, NAMED, conflict=True)
    assert set(root.iterdir()) == {source}
    print(
        "Verified caption and heading levels, reviewed CRLF history, standalone defaults and stale refusal."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            run(
                browser,
                Path(directory),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()

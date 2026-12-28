"""Check a disposable, code-first activity journal and a studio-first SQLite rule."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_sqlite import MODULE, sketch
from rehearse_visual import click, exchange


def preview(page, *, alias=False, folded=False):
    page.set_viewport_size({"width": 1450, "height": 1500})
    click(page, "Data model")
    if alias:
        expect(page.get_by_text("via ActivityName", exact=False).first).to_be_attached()
    click(page, "Preview uniqueness")

    def choose(value):
        page.get_by_role("checkbox", name=value, exact=True).dispatch_event("click")

    def check(value):
        expect(page.get_by_text(value, exact=False).first).to_be_attached()

    check("Conflict ·")
    choose("reading")
    check("“Reading” and “reading”")
    check("Conflict ·" if folded else "Distinct keys ·")
    click(page, "Review migration impact")
    check("Blocked by a duplicate" if folded else "No duplicate in this pair")
    check("collection.plan_migration")
    click(page, "Back to examples")
    choose("Different households")
    check("Separate households ·")
    click(page, "Review migration impact")
    check("synchronized schema is unsupported")
    click(page, "Back to examples")
    choose("Same household")
    choose("Empty text")
    check("Empty text counts")
    click(page, "Close preview")
    click(page, "Close")


def run(page, *, alias, folded):
    page.set_viewport_size({"width": 1450, "height": 1540})
    box = page.get_by_role("textbox", name="Name" if alias else "Title").first
    expect(button(page, "Create Activity")).to_be_enabled()
    expect(
        page.get_by_role(
            "group", name=("Recent" if alias else "Activities") + " No entries yet."
        )
    ).to_be_attached()
    actions = []
    page.on(
        "request",
        lambda r: (
            actions.append(r.post_data_json["action"]) if r.method == "POST" else None
        ),
    )
    for value in ["Reading", "reading", "Sketch"]:
        box.dispatch_event("click")
        expect(box).to_be_focused()
        page.wait_for_timeout(120)
        page.keyboard.press("Control+a")
        page.keyboard.type(value, delay=34)
        expect(box).to_have_value(value)
        if value == "reading" and folded:
            button(page, "Create Activity").click()
            expect(
                page.get_by_text("already in use", exact=False).first
            ).to_be_attached()
            expect(box).to_have_value("reading")
        else:
            with exchange(page, "action", "read"):
                button(page, "Create Activity").click()
    assert actions == [
        "submit",
        "read",
        "submit",
        *([] if folded else ["read"]),
        "submit",
        "read",
    ], actions


def trial(browser, root, studio, app, fixture, *, alias, folded):
    module = "file.py" if alias else MODULE
    editor = [studio, "hug", "design", "--web", "--no-open"]
    if alias:
        (root / module).write_bytes(fixture.read_bytes())
    else:
        with visit(browser, root, [*editor, "."]) as page:
            sketch(page, root, unique="folded" if folded else "exact")
    before = {f: f.read_bytes() for f in root.iterdir()}
    with visit(browser, root, [*editor, module]) as page:
        preview(page, alias=alias, folded=folded)
    assert before == {f: f.read_bytes() for f in root.iterdir()}
    with visit(browser, root, [app, "hug", "web", "--no-open", module]) as page:
        run(page, alias=alias, folded=folded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with sync_playwright() as p, p.chromium.launch() as browser:
        for alias, folded in [(True, True), (False, True), (False, False)]:
            with tempfile.TemporaryDirectory() as root:
                trial(
                    browser,
                    Path(root),
                    args.studio.resolve(),
                    args.app_launcher.resolve(),
                    args.fixture,
                    alias=alias,
                    folded=folded,
                )
                print("Verified", alias, folded)

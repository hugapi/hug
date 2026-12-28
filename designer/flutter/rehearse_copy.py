"""Copy one authored writer and reader. Verify isolated refresh in the installed app."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_promotion import approve
from rehearse_table_events import INITIAL, MODULE
from rehearse_visual import click, exchange, pick

SOURCE = (
    INITIAL.split(b"@hug.page")[0]
    + b"""@hug.page("/")
def workshop():
    intake = hug.form(register, button="Register piece")
    return hug.column(
        hug.column(intake, hug.table(recent, columns=["label"], refresh_on=intake.success)),
        hug.text("End of workshop"),
    )
"""
)


def live(browser, app, source):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / MODULE).write_bytes(source)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 1300, "height": 1650})
            forms = button(page, "Register piece")
            boxes = page.get_by_role("textbox")
            expect(forms).to_have_count(2)
            expect(boxes).to_have_count(2)
            for i, value in enumerate(["clay", "oak"]):
                box = boxes.nth(i)
                box.dispatch_event("click")
                expect(box).to_be_focused()
                page.wait_for_timeout(100)
                page.keyboard.type(value, delay=36)
                expect(box).to_have_value(value)

            for i in [1, 0]:
                with exchange(page, "action", "read") as event:
                    forms.nth(i).click()
                assert event.value.request.post_data_json["id"] == (
                    "column_copy.recent" if i else "recent"
                )
                for text in [
                    "Recent Label Ready" if i else "Recent Label clay",
                    "Column Copy.Recent Label oak",
                ]:
                    expect(
                        page.get_by_role("group", name=text, exact=True)
                    ).to_be_attached()
                expect(boxes.first).to_have_value("clay")
                expect(boxes.last).to_have_value("oak")
        assert (root / "trace").read_text().splitlines() == [
            "import",
            "read",
            "read",
            "register oak",
            "read",
            "register clay",
            "read",
        ]


def trial(browser, studio, app):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / MODULE
        source.write_bytes(SOURCE)
        editor = [studio, "hug", "design", "--web", "--no-open", MODULE]
        with visit(browser, root, editor) as page:
            page.set_viewport_size({"width": 1420, "height": 1540})
            click(page, "Duplicate here · 0.0")
            with exchange(page, "op", "manage") as proposal:
                click(page, "Review Python")
            request = proposal.value.request.post_data_json
            assert request["operation"] == {
                "kind": "copy_component",
                "path": [0],
                "parent": [],
                "index": 1,
            }
            result = proposal.value.json()["result"]
            assert "additional read" in str(result["review"])
            assert "intake_copy.success" in result["diff"]
            assert source.read_bytes() == SOURCE
            approve(page)
            expect(button(page, "Undo")).to_be_enabled()
            saved = source.read_bytes()
            assert b"intake_copy.success" in saved and b"column_copy" in saved
            click(page, "Undo")
            approve(page)
            expect(button(page, "Redo")).to_be_enabled()
            assert source.read_bytes() == SOURCE
            click(page, "Redo")
            approve(page)
            expect(button(page, "Undo")).to_be_enabled()
            assert source.read_bytes() == saved
        with visit(browser, root, editor) as page:
            page.set_viewport_size({"width": 1420, "height": 1540})
            click(page, "Copy to… · 0.0")
            pick(page, "Copy to", "column 0 · At end")
            with exchange(page, "op", "manage") as proposal:
                click(page, "Review Python")
            assert proposal.value.request.post_data_json["operation"]["index"] == 3
            assert "intake_copy_2.success" in proposal.value.json()["result"]["diff"]
        assert source.read_bytes() == saved
        assert list(root.iterdir()) == [source]
        live(browser, app, saved)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with sync_playwright() as p, p.chromium.launch() as browser:
        trial(browser, args.studio.resolve(), args.app_launcher.resolve())
    print(
        "Reviewed two copy destinations, saved and reversed one, then verified independent draft and refresh state."
    )

"""Review table events in studio and exercise their effects in standalone Flutter."""

import argparse
import re
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange, pick, safe

MODULE = "shelf.py"
INITIAL = b"""from dataclasses import dataclass
from pathlib import Path

import hug


def _trace(action):
    with Path("trace").open("a") as log:
        print(action, file=log)


_trace("import")


@dataclass
class Piece:
    label: str


_latest = "Ready"


def register(material: str) -> str:
    global _latest
    _trace("register " + material)
    _latest = material
    return "Arrival saved"


def complete(product: str) -> str:
    global _latest
    _trace("complete " + product)
    _latest = product
    return "Completion saved"


def annotate(note: str) -> str:
    _trace("annotate " + note)
    return "Note saved"


def recent(cursor: str | None = None, limit: int = 20) -> hug.Page[Piece]:
    _trace("read")
    if Path("interrupt").exists():
        raise RuntimeError("reader-canary")
    return hug.Page([Piece(_latest)])


@hug.page("/")
def workshop():
    intake = hug.form(register, button="Register piece")
    finish = hug.form(complete, button="Finish piece")
    other = hug.form(annotate, button="Save note")
    return hug.column(
        hug.row(intake, finish, other),
        hug.table(
            recent,
            # Keep this note and the chosen page size.
            columns=["label"],
            page_size=4,
            refresh_on=intake.success,
        ),
    )
"""
MULTIPLE = INITIAL.replace(
    b"refresh_on=intake.success,", b"refresh_on=(intake.success, finish.success),"
)
STALE = INITIAL.replace(b"refresh_on=intake.success,", b"invalidate_on=finish.success,")


def exercise(browser, app, saved, *, stale):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / MODULE).write_bytes(saved)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 1420, "height": 1480})

            def shown(text):
                deadline = time.monotonic() + 8
                while text not in (snapshot := page.locator("body").aria_snapshot()):
                    assert time.monotonic() < deadline, (text, snapshot)
                    page.wait_for_timeout(50)

            def verify(*actions):
                observed = (root / "trace").read_text().splitlines()
                assert observed == ["import", "read", *actions], observed

            shown("Label Ready")
            verify()
            enter(page, "Note", "Side job")
            click(page, "Save note")
            shown("Note saved")
            verify("annotate Side job")
            enter(page, "Material", "Oak")
            click(page, "Register piece")
            shown("Arrival saved")
            operations = ["annotate Side job", "register Oak"]
            if stale:
                shown("Label Ready")
                verify(*operations)
                assert "New data available" not in page.locator("body").aria_snapshot()
            else:
                shown("Label Oak")
                operations.append("read")
                verify(*operations)
                (root / "interrupt").touch()
            enter(page, "Product", "Shelf")
            click(page, "Finish piece")
            shown("Completion saved")
            operations.append("complete Shelf")
            if stale:
                shown("New data available. Refresh to update.")
                verify(*operations)
            else:
                shown("Could not read entries. Try refreshing.")
                operations.append("read")
                verify(*operations)
                assert "reader-canary" not in page.locator("body").aria_snapshot()
                (root / "interrupt").unlink()
            click(page, "Refresh")
            shown("Label Shelf")
            assert "New data available" not in page.locator("body").aria_snapshot()
        verify(*operations, "read")
        assert (root / MODULE).read_bytes() == saved


def trial(root, browser, studio, app):
    source = root / MODULE
    source.write_bytes(INITIAL)
    editor = [studio, "hug", "design", "--web", "--no-open", MODULE]

    for stale, before, expected in [
        (False, INITIAL, MULTIPLE),
        (True, MULTIPLE, STALE),
    ]:
        with visit(browser, root, editor) as page:
            page.set_viewport_size({"width": 1380, "height": 1540})
            expect(button(page, "Open page workshop · shelf.py")).to_be_enabled()
            if stale:
                click(page, "Show form finish · 0.0.1")
                button(page, "Show table recent · 0.1").last.dispatch_event("click")
                expect(
                    page.get_by_role("heading", name="table recent · 0.1", exact=True)
                ).to_be_in_viewport()
            click(page, "Table events")
            intake = page.get_by_role("checkbox", name="intake.success", exact=True)
            finish = page.get_by_role("checkbox", name="finish.success", exact=True)
            expect(intake).to_be_checked()
            expect(
                page.get_by_role("checkbox", name="other.success", exact=True)
            ).not_to_be_checked()
            if stale:
                expect(finish).to_be_checked()
                page.get_by_role(
                    "checkbox", name="Mark stale", exact=True
                ).dispatch_event("click")
                pick(page, "Mark stale after", "finish.success")
                changed = "invalidate_on=finish.success,"
            else:
                expect(finish).not_to_be_checked()
                finish.dispatch_event("click")
                expect(finish).to_be_checked()
                changed = "refresh_on=(intake.success, finish.success),"
            with exchange(page, "op", "manage") as review:
                click(page, "Review Python")
            assert review.value.request.post_data_json["operation"] == {
                "kind": "set_table_events",
                "path": [1],
                "refresh": [] if stale else ["intake", "finish"],
                "invalidate": "finish" if stale else None,
            }
            assert changed in review.value.json()["result"]["diff"]
            assert source.read_bytes() == before
            approve(page)
            expect(button(page, "Undo")).to_be_enabled()
        assert source.read_bytes() == expected
        assert set(root.iterdir()) == {source}
        exercise(browser, app, source.read_bytes(), stale=stale)

    with visit(browser, root, editor) as page:
        page.set_viewport_size({"width": 1380, "height": 1540})
        expect(button(page, "Table events")).to_be_enabled()
        assert "Mark stale after finish.success" in safe(page)
        click(page, "Show form finish · 0.0.1")
        click(page, "Show table recent · 0.1")
        expect(button(page, "Edit stale notice of recent · 0.1")).to_be_enabled()
        click(page, "Edit stale notice of recent · 0.1")
        expect(
            page.get_by_role("checkbox", name="Mark stale", exact=True)
        ).to_be_checked()
        expect(
            page.get_by_role("button", name="Mark stale after")
        ).to_have_accessible_name(re.compile(r"finish\.success"))
    assert source.read_bytes() == STALE
    assert set(root.iterdir()) == {source}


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
        trial(
            Path(folder),
            browser,
            args.studio.resolve(),
            args.app_launcher.resolve(),
        )
    print(
        "Verified two linked writers, unrelated writes, read-only retry, stale notice and explicit refresh."
    )

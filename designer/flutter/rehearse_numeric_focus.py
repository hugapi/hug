"""Review one public book ID for one saved page placement at a time."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_numeric_page import FIELD, inspect, review
from rehearse_visual import click, exchange, pick

SOURCE = """from pathlib import Path
import hug

Path("loaded").touch()


def annotate(note: str) -> str:
    Path("submitted").touch()
    return note


@hug.page('/books/{book_id}')
def details(book_id: int):
    return hug.column(
        hug.heading("Reading notes"),
        hug.form(annotate, key="review"),
        hug.text(str(book_id)),
    )
"""


def verify_older(root, browser, launcher):
    module = root / "app.py"
    module.write_text(SOURCE)
    cmd = [launcher, "hug", "design", "--web", "--no-open", module.name]
    with visit(browser, root, cmd) as page:
        page.set_viewport_size({"width": 1440, "height": 1600})
        click(page, "Run from component 0.0")
        enter(page, FIELD, "7")
        with exchange(page, "op", "runreview") as event:
            click(page, "Browser")
        denied = event.value.json()
        assert not denied["ok"] and "approval" not in denied
        expect(button(page, "Trust and run")).to_have_count(0)
        assert set(root.iterdir()) == {module}
        print("Earlier CLI refused before trust or project import.")


def exercise(root, browser, launcher):
    module = root / "app.py"
    module.write_text(SOURCE)
    cmd = [launcher, "hug", "design", "--web", "--no-open", module.name]
    for part, role, label in [
        ("heading", "heading", "Reading notes"),
        ("field/note", "textbox", "Note"),
        ("action", "button", "Annotate"),
        ("result", "heading", "Submit to see a result."),
        ("form", None, "Annotate"),
    ]:
        with visit(browser, root, cmd) as page:
            page.set_viewport_size({"width": 1440, "height": 1600})
            address = "0.0" if part == "heading" else "0.1"
            name = f"Run from component {address}"
            expect(button(page, name)).to_be_enabled()
            expect(button(page, "Run from component 0.2")).to_have_count(0)
            if part not in {"form", "heading"}:
                pick(
                    page,
                    "Run focus ·",
                    {
                        "field/note": "Field · note",
                        "action": "Submit button",
                        "result": "Result",
                    }[part],
                )
                name += " · " + part.replace("/", " ")
                address += "/" + part
            cancelled = review(page, "Desktop", trigger=name, focus=address)
            click(page, "Cancel")
            approval = review(page, "Browser", trigger=name, focus=address)
            assert approval != cancelled and set(root.iterdir()) == {module}
            if part == "field/note":
                module.write_text(SOURCE.replace('key="review"', 'key="changed"'))
                with exchange(page, "op", "run") as stale:
                    click(page, "Trust and run")
                assert stale.value.status == 409 and not stale.value.json()["ok"]
                assert set(root.iterdir()) == {module}
                module.write_text(SOURCE)
                click(page, "Close")
                fresh = review(page, "Browser", trigger=name, focus=address)
                assert fresh not in (approval, cancelled)
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            data = launched.value.json()["result"]
            try:
                assert (
                    data["running"]
                    and data["route"] == "/books/{book_id}"
                    and "page_param" not in data
                )
                inspect(page, data, root, title="Reading notes", target=(role, label))
                assert not (root / "submitted").exists()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert not stopped.value.json()["result"]["running"]
        assert module.read_text() == SOURCE
        (root / "loaded").unlink()
        print("Verified /books/7", part, flush=True)


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        exercise(Path(directory), browser, Path(sys.argv[1]).resolve())
        if len(sys.argv) == 3:
            with tempfile.TemporaryDirectory() as earlier:
                verify_older(Path(earlier), browser, Path(sys.argv[2]).resolve())

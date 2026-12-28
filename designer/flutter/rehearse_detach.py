"""Exercise an independent copy of a parameterized Python display group."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_caption import change
from rehearse_detach_native import SOURCE, verify
from rehearse_promotion import approve
from rehearse_visual import click, exchange, safe


def select(page):
    page.set_viewport_size({"width": 1440, "height": 1580})
    names = button(page, "Detach section")
    expect(names).to_have_count(2)
    names.first.dispatch_event("click")
    expect(button(page, "Review Python")).to_be_enabled()
    view = safe(page)
    assert "Morning workshop" in view and "Evening workshop" not in view, view
    assert "workshop · 0.1" in view and "Still linked" in view


def trial(root, browser, studio, app):
    path = root / "app.py"
    editor = [studio, "hug", "design", "--web", "--no-open", path.name]
    overlap = SOURCE.replace(b'@hug.page("/")', b'@hug.page("/books/7")') + (
        b'\r\n@hug.get("/books/{book_id}")\r\ndef lookup(book_id: int): return book_id\r\n'
    )
    path.write_bytes(overlap)
    with visit(browser, root, editor) as page:
        select(page)
        with exchange(page, "op", "manage") as review:
            click(page, "Review Python")
        refusal = review.value.json()
        assert (
            not refusal["ok"]
            and "overlap" in str(refusal)
            and "book_id" not in str(refusal)
        ), refusal
        expect(button(page, "Save changes")).to_have_count(0)
        assert set(root.iterdir()) == {path} and path.read_bytes() == overlap
    path.write_bytes(SOURCE)
    with visit(browser, root, editor) as page:
        select(page)
        change(page, path, SOURCE, None, conflict=True)
        assert set(root.iterdir()) == {path}
    before = path.read_bytes()
    with visit(browser, root, editor) as page:
        select(page)
        for cancel in (True, False):
            with exchange(page, "op", "manage") as review:
                click(page, "Review Python")
            assert review.value.request.post_data_json["operation"] == {
                "kind": "detach_section",
                "path": [0],
            }
            result = review.value.json()
            assert result["ok"] and result["result"]["diff"], result
            expect(button(page, "Save changes")).to_be_disabled()
            assert path.read_bytes() == before
            if cancel:
                click(page, "Back")
                expect(button(page, "Review Python")).to_be_enabled()
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        saved = path.read_bytes()
        verify(saved.removesuffix(b"# external change\r\n"))
        assert saved.endswith(b"# external change\r\n")
        expect(button(page, "Edit shared section")).to_have_count(1)
        expect(button(page, "Edit text")).to_have_count(2)
        change(page, path, saved, before, command="Undo")
        change(page, path, before, saved, command="Redo")
    assert set(root.iterdir()) == {path}
    # Edit just the definition outside studio. Only the second use follows.
    edited = saved.replace(b"Check in here.", b"Meet upstairs.", 1)
    path.write_bytes(edited)
    with visit(browser, root, editor) as page:
        expect(button(page, "Detach section")).to_have_count(1)
        view = safe(page)
        assert "Check in here." in view and "Meet upstairs." in view
    assert set(root.iterdir()) == {path} and path.read_bytes() == edited
    with visit(browser, root, [app, "hug", "web", "--no-open", path.name]) as page:
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 1060})
            for title in ("Morning workshop", "Evening workshop"):
                expect(page.get_by_role("heading", name=title, level=2)).to_have_count(
                    1
                )
            view = safe(page)
            labels = [
                "Morning workshop",
                "Check in here.",
                "Evening workshop",
                "Meet upstairs.",
            ]
            positions = [view.index(text) for text in labels]
            assert positions == sorted(positions), view
    assert (root / "imported").is_file() and path.read_bytes() == edited


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(Path(tmp), browser, args.studio.resolve(), args.app_launcher.resolve())
    print(
        "Verified independent section, conflict, cancel, CRLF, undo, redo, helper change and standalone app."
    )

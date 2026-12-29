"""Move a writer and its refreshed reader to a reviewed public destination."""

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange, pick, safe


def trial(root, browser, studio, app):
    actions = root / "posts.py"
    trace = root / "trace"
    page_file = root / "app.py"
    board = Path(__file__).resolve().parents[2] / "examples/board/board.py"
    template = board.read_text().split("@hug.page")[0]
    actions.write_text(
        """from pathlib import Path

def _mark(what):
    with Path("trace").open("a") as stream:
        print(what,file=stream)
_mark("import")

"""
        + template.replace(
            "    posts.add(", '    _mark("write")\n    posts.add('
        ).replace(
            "    return posts.recent(", '    _mark("read")\n    return posts.recent('
        )
    )
    with actions.open("a") as stream:
        stream.write("""
PostID = Annotated[int, hug.Reference(posts, label="text", owner="_email")]

def choose(post: PostID) -> int:
    return post
""")
    before = actions.read_bytes()
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        page.set_viewport_size({"width": 1520, "height": 1760})

        def check(label):
            flag = page.get_by_role("checkbox", name=label, exact=True)
            flag.dispatch_event("click")
            expect(flag).to_be_checked()

        click(page, "Close canvas")
        click(page, "New page")
        enter(page, "Page heading", "Workshop")
        pick(page, "Form action", "choose · posts.py")
        with exchange(page, "op", "create") as refused:
            click(page, "Review Python")
        assert "record lookups" in str(refused.value.json()), refused.value.json()
        expect(button(page, "Save changes")).to_have_count(0)
        assert not trace.exists() and not page_file.exists()
        pick(page, "Form action", "create_post · posts.py")
        enter(page, "Button caption", "Post")
        check("Clear text")
        pick(page, "Table reader", "recent_posts · posts.py")
        check("created")
        check("text")
        check("Refresh table after success")
        click(page, "Add linked page")
        enter(page, "Destination title", "Messages")
        check("Move connected form and table")
        pick(page, "Form action", "No form")
        expect(button(page, "Keep form")).to_be_enabled()
        warning = safe(page)
        assert "/messages" in warning and "refresh after success" in warning
        click(page, "Keep form")
        # Flutter web attaches the editable value on focus. Check both
        # the inert preview before focus and the editable value after.
        expect(button(page, "Post")).to_be_disabled()
        page.get_by_role("textbox", name="Button caption").click()
        expect(page.get_by_role("textbox", name="Button caption")).to_have_value("Post")
        with exchange(page, "op", "create") as proposed:
            click(page, "Review Python")
        request = proposed.value.request.post_data_json
        assert request["include_controls"]
        assert [n["kind"] for n in request["siblings"][0]["root"]["children"]] == [
            "heading",
            "form",
            "table",
        ]
        result = proposed.value.json()["result"]
        assert "Opening /messages automatically calls" in str(result["review"])
        assert not trace.exists()
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        saved = page_file.read_bytes()
        assert b"refresh_on=create_post_form.success" in saved
        assert b'clear_on_success=["text"]' in saved, saved
        assert b"_email" not in saved
        pick(page, "Open page", "show_messages · app.py")
        expect(button(page, "Open page show_messages · app.py")).to_be_enabled()
        expect(button(page, "Undo")).to_have_count(0)
        pick(page, "Open page", "home · app.py")
        expect(button(page, "Undo")).to_be_enabled()
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert not page_file.exists()
        click(page, "Redo")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
    assert not trace.exists() and page_file.read_bytes() == saved
    command = [app, "hug", "web", "--no-open", "app.py"]
    for first in [True, False]:
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1320, "height": 1300})
            expect(button(page, "Messages")).to_be_enabled()
            if first:
                assert trace.read_text().splitlines() == ["import"]
            click(page, "Messages")
            expect(button(page, "Post")).to_be_enabled()
            if first:
                enter(page, "Email", "marin@example.test")
                enter(page, "Text", "Bring extra chair")
                with exchange(page, "action", "read"):
                    button(page, "Post").click()
            expect(
                page.get_by_role("group", name="Bring extra chair", exact=False).first
            ).to_be_attached()
            field = page.get_by_role("textbox", name="Text")
            expect(field).to_have_value("")
            expect(page.get_by_role("textbox", name="Email")).to_have_value(
                "marin@example.test" if first else ""
            )
            if not first:
                assert "marin@example.test" not in safe(page)
    assert trace.read_text().splitlines() == [
        "import",
        "read",
        "write",
        "read",
        "import",
        "read",
    ]
    assert actions.read_bytes() == before and page_file.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(Path(tmp), browser, args.studio.resolve(), args.app_launcher.resolve())
    print(
        "Verified linked controls, inert editing, exact undo/redo, first visit, one write, one refresh and restart."
    )

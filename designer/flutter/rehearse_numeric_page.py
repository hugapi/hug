"""Bind one public integer page argument through installed Chromium studio.

Pass a paired test launcher accepting 'hug design ...' as in rehearse.py.
The only Python source and every sentinel belong to a disposable project.
"""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange

TEMPLATE = "/books/{book_id}"
BOUND = "/books/7"
FIELD = "Public book_id"
SOURCE = """from pathlib import Path
import hug

Path("loaded").touch()

def _show_id(book_id):
    with Path("calls").open("a") as log:
        log.write(f"{type(book_id).__name__} {book_id}\\n")
    return str(book_id)

@hug.page('/books/{book_id}')
def details(book_id: int):
    return hug.column(hug.heading('Book details'), hug.text(_show_id(book_id)))
"""


def review(page, surface, *, malformed=False, trigger="Run app", focus=None):
    click(page, trigger)
    field = page.get_by_role("textbox", name=FIELD)
    field.click()
    expect(field).to_be_focused()
    expect(field).to_have_value("")
    for label in ("Desktop", "Browser"):
        expect(button(page, label)).to_be_disabled()
    if malformed:
        for invalid in ("7x", "07", "-1", "2147483648"):
            enter(page, FIELD, invalid)
            for label in ("Desktop", "Browser"):
                expect(button(page, label)).to_be_disabled()
            expect(button(page, "Trust and run")).to_have_count(0)
        enter(page, FIELD, "0")
        expect(button(page, "Browser")).to_be_enabled()
    enter(page, FIELD, "7")
    expect(button(page, surface)).to_be_enabled()
    with exchange(page, "op", "runreview") as response:
        click(page, surface)
    data = response.value.json()["result"]
    assert data["file"] == "app.py" and data["name"] == "details"
    assert data["kind"] == ("flutter_web" if surface == "Browser" else "flutter_native")
    assert data["route"] == BOUND and data["page_template"] == TEMPLATE
    assert data["page_parameter"] == "book_id" and data["page_param"] == "7"
    assert data["sign_in"] is False
    assert data.get("focus_node") == focus
    if focus is not None:
        info = data["page_context"]["focus"]
        if focus == "0.0":
            assert info["kind"] == "heading"
        else:
            assert (
                info["kind"] == "form"
                and info["key"] == "review"
                and info["target"] == "annotate"
            )
            _, _, suffix = focus.partition("/")
            assert info.get("part") == (suffix.split("/")[0] or None)
            assert info.get("field") == ("note" if suffix == "field/note" else None)
    expect(button(page, "Trust and run")).to_be_enabled()
    prompt = page.get_by_role("alertdialog").aria_snapshot()
    assert TEMPLATE in prompt and "book_id = 7" in prompt and BOUND in prompt
    return data["approval"]


def inspect(page, running, root, *, title="Book details", target=None):
    origin = urlsplit(running["url"])
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    assert origin.port and origin.netloc != urlsplit(page.url).netloc
    blocked = []

    def local(route):
        url = urlsplit(route.request.url)
        if url.scheme == "http" and url.netloc in (
            urlsplit(page.url).netloc,
            origin.netloc,
        ):
            route.continue_()
        else:
            blocked.append(route.request.resource_type)
            route.abort()

    page.context.route("**/*", local)
    try:
        with page.context.expect_page() as popup:
            button(page, "Open app in browser").click()
        app = popup.value
        try:
            app.wait_for_load_state()
            assert urlsplit(app.url).netloc == origin.netloc
            expect(app.get_by_role("heading", name=title, exact=True)).to_be_attached(
                timeout=14000
            )
            expect(app.get_by_text("7", exact=True).first).to_be_attached()
            if target:
                role, label = target
                if role:
                    expect(app.get_by_role(role, name=label)).to_be_focused()
                else:
                    panel = app.locator("flt-semantics:focus")
                    expect(
                        panel.get_by_role("textbox", name="Note (required)", exact=True)
                    ).to_be_attached()
                    button_in_panel = panel.get_by_role(
                        "button", name=label, exact=True
                    )
                    expect(button_in_panel).to_be_attached()
                    expect(button_in_panel).not_to_be_focused()
            assert (root / "loaded").is_file() and not blocked
        finally:
            app.close()
    finally:
        page.context.unroute("**/*", local)


def trial(browser, launcher, root):
    module = root / "app.py"
    module.write_text(SOURCE)
    command = [launcher, "hug", "design", "--web", "--no-open", module.name]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1440, "height": 1250})
        cancelled = review(page, "Desktop", malformed=True)
        click(page, "Cancel")
        expect(button(page, "Trust and run")).to_have_count(0)
        stale = review(page, "Browser")
        assert stale != cancelled and set(root.iterdir()) == {module}
        module.write_text(SOURCE.replace("Book details", "Changed on disk"))
        with exchange(page, "op", "run") as denied:
            click(page, "Trust and run")
        assert denied.value.status == 409 and not denied.value.json()["ok"]
        expect(button(page, "Check status")).to_be_enabled()
        expect(button(page, "Trust and run")).to_have_count(0)
        assert set(root.iterdir()) == {module}
        module.write_text(SOURCE)
        click(page, "Close")
        approval = review(page, "Browser")
        assert approval not in (stale, cancelled)
        assert set(root.iterdir()) == {module}
        with exchange(page, "op", "run") as launched:
            click(page, "Trust and run")
        request = launched.value.request.post_data_json
        assert request["approval"] == approval and request["trust"] is True
        running = launched.value.json()["result"]
        expect(button(page, "Stop app")).to_be_enabled()
        try:
            assert running["running"] and running["kind"] == "flutter_web"
            # The bound public ID belongs to the review, not the shared status.
            assert running["route"] == TEMPLATE and not running["sign_in"]
            assert "page_param" not in running and "page_context" not in running
            inspect(page, running, root)
        finally:
            with exchange(page, "op", "stop") as stopped:
                click(page, "Stop app")
            assert stopped.value.request.post_data_json["id"] == running["id"]
            assert stopped.value.json()["result"] == {"running": False}
    assert module.read_text() == SOURCE
    assert (root / "calls").read_text() == "int 7\n"


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        trial(browser, Path(sys.argv[1]).resolve(), Path(directory))
    print(
        "Verified numeric ID validation, cancel, stale refusal, reviewed /books/7, one typed call and stop."
    )

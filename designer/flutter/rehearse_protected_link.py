"""Check editor-only handoff to a fixed, separately authenticated page."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_page_run import deny
from rehearse_visual import click, exchange

SOURCE = """import hug
from pathlib import Path

Path("loaded").touch()

def first(request) -> str:
    Path("first").touch()
    raise PermissionError

def second(request) -> str:
    with Path("access").open("a") as log:
        log.write("denied\\n")
    raise PermissionError

@hug.page("/", provide={"_actor":first})
def inbox(*, _actor):
    return hug.column(hug.heading("Inbox"), hug.link("Staff only", "/review"))

@hug.page("/review", provide={"_actor":second})
def review(*, _actor):
    return hug.column(hug.heading("Authorized content"))
"""


def trial(browser, launcher, root):
    module = root / "desk.py"
    module.write_text(SOURCE)
    command = [launcher, "hug", "design", "--web", "--no-open", module.name]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1440, "height": 1250})
        expect(button(page, "Open page inbox · desk.py")).to_be_enabled()
        expect(button(page, "Review separate sign-in")).to_be_enabled()
        module.write_text(SOURCE.replace('"_actor":second', '"_actor":first'))
        click(page, "Review separate sign-in")
        expect(
            page.get_by_text("The protected link changed", exact=False)
        ).to_be_attached()
        click(page, "Back to link")
        module.write_text(SOURCE)
        for accept in (False, True):
            click(page, "Review separate sign-in")
            expect(
                page.get_by_text("Provider second · desk.py", exact=True)
            ).to_be_attached()
            assert "Authorized content" not in page.locator("body").aria_snapshot()
            button(page, "Run app").last.dispatch_event("click")
            with exchange(page, "op", "runreview") as reviewed:
                click(page, "Browser")
            details = reviewed.value.json()["result"]
            assert details["sign_in"] and details["route"] == "/review"
            assert details["page_context"]["actor"]["name"] == "second"
            assert "Authorized content" not in str(details)
            assert set(root.iterdir()) == {module}
            if not accept:
                click(page, "Cancel")
                click(page, "Back to link")
                expect(button(page, "Open page inbox · desk.py")).to_be_enabled()
                click(page, "Run app")
                with exchange(page, "op", "runreview") as origin:
                    click(page, "Browser")
                original = origin.value.json()["result"]
                assert (
                    original["route"] == "/"
                    and original["page_context"]["actor"]["name"] == "first"
                )
                click(page, "Cancel")
                assert set(root.iterdir()) == {module}
                continue
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            running = launched.value.json()["result"]
            try:
                deny(page, running, root)
                assert not (root / "first").exists()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert stopped.value.json()["result"] == {"running": False}
            expect(button(page, "Close")).to_be_enabled()
            click(page, "Close")
            click(page, "Back to link")
            expect(button(page, "Open page inbox · desk.py")).to_be_enabled()
    assert module.read_text() == SOURCE


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        trial(browser, Path(sys.argv[1]).resolve(), Path(directory))
    print(
        "Verified stale refusal, separate review, fresh denial, stop and return to the source."
    )

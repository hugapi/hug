"""Check same-provider navigation and independently authenticated destinations."""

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
    if request.authorization == "fictional-member":
        return "Reader"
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


SHARED = SOURCE.replace('hug.link("Staff only", "/review")', "guide()").replace(
    '@hug.page("/"',
    'def guide():\n    return hug.column(hug.link("Staff only", "/review"))\n\n@hug.page("/"',
)


PUBLIC = SHARED.replace(
    '@hug.page("/", provide={"_actor":first})', '@hug.page("/")'
).replace("def inbox(*, _actor):", "def inbox():")


def trial(browser, launcher, root, source=SOURCE):
    label = "Review protected link"
    if source != SOURCE:
        label += " · /review"
    module = root / "desk.py"
    module.write_text(source)
    command = [launcher, "hug", "design", "--web", "--no-open", module.name]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1440, "height": 1250})
        expect(button(page, "Open page inbox · desk.py")).to_be_enabled()
        expect(button(page, label)).to_be_enabled()
        module.write_text(source.replace('"_actor":second', '"_actor":first'))
        click(page, label)
        expect(
            page.get_by_text("The protected link changed", exact=False)
        ).to_be_attached()
        click(page, "Back to link")
        if source != SOURCE:
            module.write_text(
                source.replace(", guide())", ', hug.text("Removed"), guide())')
            )
            click(page, label)
            expect(
                page.get_by_text("The protected link changed", exact=False)
            ).to_be_attached()
            expect(button(page, "Back to link")).to_be_enabled()
            assert "Provider second" not in page.locator("body").aria_snapshot()
            click(page, "Back to link")
        module.write_text(source)
        for accept in (False, True):
            click(page, label)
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
                assert original["route"] == "/"
                if source == PUBLIC:
                    assert not original.get("sign_in")
                else:
                    assert original["page_context"]["actor"]["name"] == "first"
                click(page, "Cancel")
                assert set(root.iterdir()) == {module}
                continue
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            running = launched.value.json()["result"]
            try:
                deny(page, running, root, retry=True)
                assert not (root / "first").exists()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert stopped.value.json()["result"] == {"running": False}
            expect(page.get_by_text("App stopped.", exact=True).first).to_be_attached()
            button(page, "Close").click()
            click(page, "Back to link")
            expect(button(page, "Open page inbox · desk.py")).to_be_enabled()
    assert module.read_text() == source


def same_provider(browser, launcher, root):
    from rehearse_correction import sign_in

    module = root / "desk.py"
    source = (Path(__file__).parent / "fixtures" / "guarded_navigation.py").read_bytes()
    module.write_bytes(source)
    command = [launcher, "hug", "design", "--web", "--no-open", module.name]
    for design in (True, False):
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1440, "height": 1250})
            expect(button(page, "Open page desk · desk.py")).to_be_enabled()
            button(page, "Review protected link").first.dispatch_event("click")
            expect(button(page, "Design history · /history")).to_be_enabled()
            if design:
                click(page, "Design history · /history")
                expect(button(page, "Open page history · desk.py")).to_be_enabled()
                assert set(root.iterdir()) == {module}
                continue
            for index, route in enumerate(("/desk", "/history", "/desk")):
                if index:
                    expect(button(page, "Design history · /history")).to_be_enabled()
                choice = page.get_by_role(
                    "checkbox", name="Start at " + route, exact=True
                )
                if index:
                    choice.click()
                expect(choice).to_be_checked()
                button(page, "Run app").last.dispatch_event("click")
                with exchange(page, "op", "runreview") as reviewed:
                    click(page, "Browser")
                details = reviewed.value.json()["result"]
                assert details["sign_in"] and details["route"] == route
                assert details["page_context"]["actor"]["name"] == "identify"
                assert set(root.iterdir()) == {module}
                if index != 2:
                    click(page, "Cancel")
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            assert launched.value.json()["result"]["running"]
            try:
                with page.context.expect_page() as popup:
                    button(page, "Open app in browser").click()
                app = popup.value
                try:
                    sign_in(app, "fictional")
                    button(app, "View history").click()
                    button(app, "Leave page").click()
                    expect(
                        app.get_by_text("Repair history", exact=True)
                    ).to_be_attached()
                    button(app, "Back").click()
                    expect(button(app, "Save note")).to_be_enabled()
                    assert not (root / "other-provider").exists()
                    assert not (root / "called").exists()
                finally:
                    app.close()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert stopped.value.json()["result"] == {"running": False}
    assert module.read_bytes() == source


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        same = Path(directory) / "same"
        same.mkdir()
        same_provider(browser, Path(sys.argv[1]).resolve(), same)
        for name, source in (
            ("shared", SHARED),
            ("direct", SOURCE),
            ("public", PUBLIC),
        ):
            root = Path(directory) / name
            root.mkdir()
            trial(browser, Path(sys.argv[1]).resolve(), root, source)
    print(
        "Verified same-provider choices, managed navigation, shared and direct stale refusal, separate review, fresh denial, authorized retry, stop and return to the source."
    )

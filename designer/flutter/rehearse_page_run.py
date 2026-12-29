"""Open saved pages, refuse stale launches and navigate a mixed project.

Run the Playwright interpreter with this script and an absolute studio launcher
accepting 'hug design ...', as in rehearse.py. Use only disposable local apps.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange

APP = """from pathlib import Path
import hug

Path("loaded").touch()

def identify(request) -> str:
    with Path("access").open("a") as stream:
        stream.write("denied\\n")
    raise PermissionError

@hug.page("/review", provide={"_actor": identify})
def review(*, _actor):
    return hug.column(hug.heading("Authorized content"))

@hug.page("/about")
def about():
    return hug.column(hug.heading("Shipping times"))
"""

TOOL = """from pathlib import Path
Path("plain-imported").touch()

def quote(weight: float) -> float:
    return weight * 1.25
"""


def review(page, module):
    click(page, "Run from component 0.0")
    with exchange(page, "op", "runreview") as event:
        click(page, "Browser")
    data = event.value.json()["result"]
    assert data["file"] == str(module)
    assert data["name"] == "review" and data["route"] == "/review"
    assert data["focus_node"] == "0.0" and data["sign_in"] is True
    assert data["kind"] == "flutter_web"
    expect(button(page, "Trust and run")).to_be_enabled()
    context = data["page_context"]
    assert context["revision"] and context["opaque"] is False
    assert (
        context["actor"]["name"] == "identify"
        and context["actor"]["path"] == "events.py"
    )
    assert context["focus"]["kind"] == "heading"
    assert "Authorized content" not in str(context)
    text = page.locator("body").aria_snapshot()
    assert "Sign-in required. Provider identify in events.py" in text, text
    return data["approval"]


def deny(page, running, root, *, retry=False):
    origin = urlsplit(running["url"])
    assert origin.hostname == "127.0.0.1" and origin.scheme == "http"
    blocked = []

    def local(route):
        if urlsplit(route.request.url).netloc in (
            origin.netloc,
            urlsplit(page.url).netloc,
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
            entry = app.get_by_role("textbox", name="Authorization")
            expect(entry).to_be_attached(timeout=10000)
            assert not (root / "access").exists()
            entry.click()
            expect(entry).to_be_focused()
            app.keyboard.type("denial-fixture", delay=25)
            click(app, "Sign in")
            expect(
                app.get_by_text("Sign-in failed.", exact=False).first
            ).to_be_attached()
            assert "Authorized content" not in app.locator("body").aria_snapshot()
            assert (root / "access").read_text() == "denied\n"
            assert (root / "loaded").is_file() and not blocked
            if retry:
                entry.click()
                app.keyboard.type("fictional-member", delay=25)
                click(app, "Sign in")
                expect(
                    app.get_by_role("heading", name="Authorized content")
                ).to_be_attached()
                assert "Authorized content" not in page.locator("body").aria_snapshot()
                assert (root / "access").read_text() == "denied\n"
                assert not blocked
        finally:
            app.close()
    finally:
        page.context.unroute("**/*", local)


def guarded(browser, launcher, *, directory):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        folder = root / "desk" if directory else root
        if directory:
            folder.mkdir()
            (folder / "__init__.py").touch()
        module = folder / "events.py"
        module.write_text(APP)
        choice = "." if directory else module.name
        command = [launcher, "hug", "design", "--web", "--no-open", choice]
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1240, "height": 1180})
            before = set(root.rglob("*"))
            relative = module.relative_to(root)
            cancelled = review(page, relative)
            click(page, "Cancel")
            expect(button(page, "Trust and run")).to_have_count(0)
            stale = review(page, relative)
            assert cancelled != stale
            assert set(root.rglob("*")) == before
            changed = folder / "__init__.py" if directory else root / "hug.layout.toml"
            changed.write_text("# changed during review\n")
            with exchange(page, "op", "run") as rejected:
                click(page, "Trust and run")
            failure = rejected.value.json()
            assert not failure["ok"] and "Reopen" in failure["error"]
            expect(button(page, "Check status")).to_be_enabled()
            if directory:
                changed.write_bytes(b"")
            else:
                changed.unlink()
            click(page, "Check status")
            expect(button(page, "Browser")).to_be_enabled()
            click(page, "Close")
            expect(button(page, "Browser")).to_have_count(0)
            approved = review(page, relative)
            assert approved not in (stale, cancelled)
            assert set(root.rglob("*")) == before
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            running = launched.value.json()["result"]
            assert running["running"] and running["sign_in"]
            expect(button(page, "Stop app")).to_be_enabled()
            try:
                deny(page, running, root)
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert stopped.value.request.post_data_json["id"] == running["id"]
                assert stopped.value.json()["result"] == {"running": False}
            expect(button(page, "Browser")).to_be_enabled()
            assert module.read_text() == APP
    print(f"Verified {choice} cancellation, stale review, one denied sign-in and stop.")


def mixed(browser, launcher):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        module = root / "events.py"
        plain = root / "pricing.py"
        settings = root / "pricing.hug.toml"
        module.write_text(APP)
        plain.write_text(TOOL)
        with visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
        ) as page:
            expect(button(page, "Open page review · events.py")).to_be_enabled()
            button(page, "Project").click()
            enter(page, "Search names, files and descriptions", "quote")
            expect(button(page, "review events.py · PAGE")).to_have_count(0)
            button(page, "quote pricing.py").click()
            expect(button(page, "Python function pricing.py / quote")).to_be_attached()
            enter(page, "Label for weight", "Shipping weight")
            button(page, "Review changes").click()
            expect(button(page, "Save changes")).to_be_enabled()
            assert set(root.iterdir()) == {module, plain}
            button(page, "Save changes").click()
            expect(button(page, "Undo")).to_be_enabled()
            assert tomllib.loads(settings.read_text()) == {
                "quote": {"fields": {"weight": {"label": "Shipping weight"}}}
            }
            button(page, "Project").click()
            button(page, "about events.py · PAGE").click()
            expect(button(page, "Open page about · events.py")).to_be_enabled()
            expect(button(page, "Run app")).to_be_enabled()
            button(page, "Close pages").click()
            expect(button(page, "Python function events.py / about")).to_be_attached()
            assert set(root.iterdir()) == {module, plain, settings}
            assert module.read_text() == APP and plain.read_text() == TOOL
    print(
        "Verified page to function to page, reviewed presentation save and no imports."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    start = parser.parse_args().launcher.resolve()
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        try:
            guarded(chromium, start, directory=True)
            guarded(chromium, start, directory=False)
            mixed(chromium, start)
        finally:
            chromium.close()

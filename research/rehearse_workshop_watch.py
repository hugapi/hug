"""Exercise long-lived notices from two signed-in narrow Flutter web views."""

import argparse
import re
import runpy
import secrets
import tempfile
import traceback
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

MOBILE = runpy.run_path(str(Path(__file__).with_name("rehearse_workshop_webkit.py")))
SHARED = MOBILE["SHARED"]
TEAM = SHARED["TEAM"]
frames = TEAM["frames"]
click = TEAM["click"]
message = MOBILE["message"]


def action(request):
    if request.method != "POST":
        return None
    return request.post_data_json.get("action")


class Member:
    def __init__(self, browser, stack, profile, url, name, code):
        self.actions = []
        self.fail = None
        self.errors = []
        self.outbound = []
        self.base = url.partition("#")[0]
        context = stack.enter_context(
            browser.new_context(**profile, service_workers="block")
        )
        page = self.page = context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda error: self.errors.append(type(error).__name__))
        page.route("**/*", self._route)
        page.goto(url)
        field = page.locator("input[type=password]")
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type(code, delay=25)
        expect(field).to_have_value(code)
        page.keyboard.press("Enter")
        expect(page.get_by_text(f"Signed in as {name}", exact=False)).to_be_attached()
        self.toggle = page.get_by_role("checkbox", name=re.compile("Watch for changes"))
        self.banner = page.get_by_role("group", name=re.compile("New data available"))
        expect(self.toggle).not_to_be_checked()

    def _route(self, route):
        req = route.request
        if not req.url.startswith(self.base):
            self.outbound.append(req.method)
            return route.abort()
        op = action(req)
        if op:
            body = req.post_data_json
            if op == "wait_changes":
                assert set(body) == {"action", "access", "ids"} and body["ids"] == [
                    "recent"
                ]
            if op == "check_session":
                assert set(body) == {"action", "access"}
            self.actions.append(body["id"] if op == "submit" else op)
            if self.fail == op:
                self.fail = None
                return route.abort()
        route.continue_()

    def start(self, touch=False):
        expect(self.toggle).not_to_be_checked()
        expect(self.toggle).to_be_enabled()
        with self.page.expect_request(lambda req: action(req) == "wait_changes"):
            if touch:
                MOBILE["tap"](self.page, self.toggle)
            else:
                self.toggle.dispatch_event("click")
        expect(self.toggle).to_be_checked()

    def unsubscribe(self):
        expect(self.toggle).to_be_checked()
        self.toggle.dispatch_event("click")
        expect(self.toggle).not_to_be_checked()

    def row(self, number):
        expect(
            self.page.get_by_role(
                "group",
                name=re.compile(f"Recent .*Entry {number} Revision 1 .*Cabinet"),
            )
        ).to_be_attached()

    def input(self, label, value):
        field = self.page.get_by_role("textbox", name=label, exact=True)
        field.dispatch_event("click")
        expect(field).to_be_focused()
        frames(self.page)
        self.page.keyboard.press("Control+a")
        self.page.keyboard.type(value, delay=32)
        expect(field).to_have_value(value)

    def start_session(self, number):
        page = self.page
        click(page, "Choose Project")
        self.input("Search Project", "bin")
        click(page, "Search")
        click(page, "Cabinet · ID 1")
        expect(page.get_by_role("textbox", name="Search Project")).to_have_count(0)
        frames(page)
        click(page, "Task (required)")
        page.get_by_role("menuitem", name="Cut").dispatch_event("click")
        expect(page.get_by_role("button", name="Task (required) Cut")).to_be_attached()
        frames(page)
        click(page, "Start session")
        self.row(number)


def exercise(browser, stack, profile, url, codes, root):
    clients = []

    def sign_in(name):
        client = Member(browser, stack, profile, url, name, codes[name])
        clients.append(client)
        return client

    kim = sign_in("Kim")
    jo = sign_in("Jo")
    kim.input("Title (required)", "Cabinet")
    click(kim.page, "Create Project")
    message(kim.page, "Project ready.")
    kim.start(touch=True)
    jo.start()
    kim.input("Title (required)", "Unsent plan")
    draft = kim.page.get_by_role("textbox", name="Title (required)")
    expect(draft).to_be_focused()
    jo.page.bring_to_front()
    # Headless Playwright keeps both pages visible. Send visibility events
    # to Flutter while keeping browser timers active to expose late renewals.
    kim.page.evaluate("""() => {
        window.dispatchEvent(new Event("blur"));
        Object.defineProperty(document, "visibilityState", {value:"hidden",configurable:true});
        document.dispatchEvent(new Event("visibilitychange"));
    }""")
    with kim.page.expect_response(
        lambda r: action(r.request) == "wait_changes", timeout=28500
    ) as timeout:
        assert kim.actions.count("wait_changes") == 1
    assert timeout.value.json() == {"changed": []}
    kim.page.wait_for_timeout(750)
    assert kim.actions.count("wait_changes") == 1
    jo.start_session(2)
    kim.page.bring_to_front()
    kim.page.evaluate("""() => {
        delete document.visibilityState;
        document.dispatchEvent(new Event("visibilitychange"));
        window.dispatchEvent(new Event("focus"));
    }""")
    expect(kim.banner).to_be_attached()
    expect(draft).to_be_focused()
    expect(draft).to_have_value("Unsent plan")
    assert kim.actions.count("read") == 1 and jo.actions.count("read") == 2
    assert kim.actions.count("wait_changes") == 2
    assert kim.actions.count("check_changes") == 1
    assert jo.actions.count("wait_changes") >= 2
    kim.unsubscribe()
    click(kim.page, "Refresh")
    kim.row(2)
    expect(draft).to_have_value("Unsent plan")
    print("Concurrent subscriptions and retained draft passed.", flush=True)

    kim.fail = "wait_changes"
    kim.toggle.dispatch_event("click")
    expect(
        kim.page.get_by_role("group", name=re.compile("Live notices paused"))
    ).to_be_attached()
    expect(kim.toggle).not_to_be_checked()
    assert kim.fail is None
    kim.fail = "check_changes"
    click(kim.page, "Check for changes · Recent")
    message(kim.page, "Connection interrupted.")
    click(kim.page, "Create Project")
    message(kim.page, "Not sent.")
    click(kim.page, "Check connection")
    message(kim.page, "Connected. Refresh")
    click(kim.page, "Dismiss")
    expect(draft).to_have_value("Unsent plan")
    assert (
        kim.actions.count("create_project") == kim.actions.count("check_session") == 1
    )
    kim.start()
    kim.unsubscribe()
    print("Interrupted wait, failed manual check and reconnect passed.", flush=True)

    # The server may finish a wait that began before the user unsubscribed.
    # The reply must neither reopen notices nor replace the current rows.
    with kim.page.expect_response(
        lambda r: action(r.request) == "wait_changes"
    ) as late:
        click(jo.page, "Start session")
        jo.row(3)
    assert late.value.json() == {"changed": ["recent"]}
    frames(kim.page)
    expect(kim.banner).to_have_count(0)
    expect(kim.toggle).not_to_be_checked()
    kim.row(2)
    expect(draft).to_have_value("Unsent plan")
    click(kim.page, "Refresh")
    kim.row(3)
    kim.start()

    # Kim's second session is a separate browser context. Closing the first
    # while its wait is outstanding must leave both peers usable.
    kim.page.close()
    other = sign_in("Kim")
    other.row(3)
    other.start()
    jo.input("Title (required)", "Discard on denial")
    with jo.page.expect_response(
        lambda r: action(r.request) == "wait_changes", timeout=28500
    ) as rejected:
        (root / "Jo.revoked").touch()
        other.start_session(4)
    assert rejected.value.json() == {"denied": True}
    message(jo.page, "Access ended.")
    expect(jo.page.get_by_role("heading", name="Team workshop")).to_have_count(0)
    assert not jo.page.locator("input,textarea").evaluate_all(
        "(nodes,v) => nodes.some(el => el.value === v)", "Discard on denial"
    )
    other.unsubscribe()
    click(other.page, "Refresh")
    other.row(4)
    click(other.page, "Sign out")
    message(other.page, "Signed out.")
    assert all(not c.errors and not c.outbound for c in clients)
    print("Close, revocation on wake and sign-out passed.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument(
        "--engine", default="webkit", choices=["webkit", "chromium", "firefox"]
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions.")
    with (
        tempfile.TemporaryDirectory() as temp,
        sync_playwright() as driver,
        ExitStack() as stack,
    ):
        profile = driver.devices["iPhone 13"].copy()
        profile.pop("default_browser_type")
        if args.engine != "webkit":
            profile.pop("user_agent")
        if args.engine == "firefox":
            profile.pop("is_mobile")
        profile["viewport"] = {"width": 360, "height": 680}
        root = Path(temp)
        (root / "app.py").write_bytes(SHARED["SOURCE"].read_bytes())
        app = args.app.resolve()
        review = SHARED["revision"](app, root)
        codes = {name: secrets.token_hex(16) for name in ("Jo", "Kim")}
        cmd = SHARED["command"](
            app,
            root,
            "web",
            "--no-open",
            "--project-review",
            review,
            "--page",
            "/",
            "--sign-in",
            "app.py",
            WORKSHOP_JO=codes["Jo"],
            WORKSHOP_KIM=codes["Kim"],
        )
        url = stack.enter_context(SHARED["serve"](cmd))
        browser = stack.enter_context(getattr(driver, args.engine).launch())
        print(args.engine, browser.version, flush=True)
        exercise(browser, stack, profile, url, codes, root)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - suppress credentials
        trace = " > ".join(
            f"{Path(f.filename).name}:{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
        )
        raise SystemExit(f"Workshop failed ({type(exc).__name__}) at {trace}") from None

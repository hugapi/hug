"""Check touch, keyboard input and recovery against an independent desk session."""

import argparse
import ast
import re
import runpy
import secrets
import tempfile
import traceback
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

SHARED = runpy.run_path(str(Path(__file__).with_name("rehearse_workshop_studio.py")))
TEAM = SHARED["TEAM"]
frames = TEAM["frames"]


def tap(page, control):
    for _ in range(21):
        box = control.bounding_box()
        assert box
        if 0 <= box["y"] and box["y"] + box["height"] <= page.viewport_size["height"]:
            frames(page)
            if box == control.bounding_box():
                break
            continue
        page.keyboard.press("Shift+Tab" if box["y"] < 0 else "Tab")
        frames(page)
    else:
        raise AssertionError("Control could not be reached")
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    assert 0 < x < page.viewport_size["width"] and 0 < y < page.viewport_size["height"]
    page.touchscreen.tap(x, y)


def text(page, label, value):
    field = page.get_by_role("textbox", name=label, exact=True)
    tap(page, field)
    expect(field).to_be_focused()
    # No artificial wait after the browser reports focus.
    page.keyboard.type(value, delay=35)
    expect(field).to_have_value(value)


def message(page, text):
    expect(
        page.locator("flt-semantics").get_by_text(text, exact=False)
    ).to_be_attached()


def trial(driver, browser, desktop, args):
    profile = driver.devices["iPhone 13"].copy()
    profile.pop("default_browser_type")
    if args.engine != "webkit":
        profile.pop("user_agent")
    if args.engine == "firefox":
        profile.pop("is_mobile")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = SHARED["SOURCE"].read_bytes()
        (root / "app.py").write_bytes(source)
        peers = any(
            isinstance(node, ast.keyword) and node.arg == "notify_peers"
            for node in ast.walk(ast.parse(source))
        )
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
        with (
            SHARED["serve"](cmd) as url,
            browser.new_context(**profile, service_workers="block") as phone_context,
            desktop.new_context(service_workers="block") as work,
        ):
            phone = phone_context.new_page()
            desk = work.new_page()
            failures = []
            phone.on("pageerror", lambda error: failures.append(type(error).__name__))
            phone.on(
                "console",
                lambda msg: (
                    failures.append("framework")
                    if msg.type == "error" and "EXCEPTION CAUGHT" in msg.text
                    else None
                ),
            )
            exercise(url, phone, desk, codes, args.focus_only, peers)
            assert not failures


def exercise(url, phone, desk, codes, focus_only, peers):
    base = url.partition("#")[0]
    requests = []
    outbound = []
    drop = False

    def join(page, actor):
        page.set_default_timeout(8000)

        def local(route):
            nonlocal drop
            req = route.request
            if not req.url.startswith(base):
                outbound.append(req.method)
                return route.abort()
            if req.method == "POST":
                body = req.post_data_json
                action = body["action"]
                requests.append((actor, body["id"] if action == "submit" else action))
                if action == "check_session":
                    assert set(body) == {"action", "access"}
                if drop and action == "submit":
                    assert page == phone and body["id"] == "revise"
                    result = route.fetch(max_redirects=0)
                    assert result.ok and "result" in result.json()
                    drop = False
                    return route.abort()
            route.continue_()

        page.route("**/*", local)
        page.goto(url)
        field = page.locator("input[type=password]")
        expect(field).to_be_focused()
        frames(page)
        if page == phone:
            page.evaluate("""() => {
              window.touches = 0;
              document.addEventListener('pointerdown', event => {
                if (event.isTrusted && event.pointerType === 'touch') window.touches++;
              }, true);
            }""")
            tap(page, field)
        page.keyboard.type(codes[actor], delay=30)
        expect(field).to_have_value(codes[actor])
        page.keyboard.press("Enter")
        expect(page.get_by_text(f"Signed in as {actor}", exact=False)).to_be_attached()
        expect(page.get_by_role("button", name="Choose Project")).to_be_attached()

    def button(label):
        tap(phone, phone.get_by_role("button", name=label, exact=True))

    join(phone, "Kim")
    text(phone, "Title (required)", "Cabinet")
    title = phone.get_by_role("textbox", name="Title (required)")
    for _ in range(4):
        phone.keyboard.press("Tab")
        phone.keyboard.press("Shift+Tab")
    frames(phone)
    # WebKit and Chromium can have focus on the enclosing Flutter view
    # after rapid traversal. Check the draft when returning to the editor,
    # without assuming a desktop-style tab order on mobile.
    assert phone.evaluate("document.activeElement !== document.body")
    phone.keyboard.press("Escape")
    frames(phone)
    tap(phone, title)
    expect(title).to_be_focused()
    expect(title).to_have_value("Cabinet")
    if focus_only:
        assert phone.evaluate("touches") >= 3 and not outbound
        phone.keyboard.press("Tab")
        phone.keyboard.press("Shift+Tab")
        phone.close()
        assert requests == [("Kim", "open"), ("Kim", "sign_in"), ("Kim", "read")]
        print("Rapid focus, Escape and close passed.", flush=True)
        return
    join(desk, "Jo")
    print("Signed in via Enter. Retained immediate keyboard input.", flush=True)
    phone.set_viewport_size({"width": 664, "height": 390})
    frames(phone)
    expect(phone.get_by_role("textbox", name="Title (required)")).to_have_value(
        "Cabinet"
    )
    phone.set_viewport_size({"width": 390, "height": 664})
    frames(phone)
    button("Create Project")
    message(phone, "Project ready.")
    print("Touch submission passed after resize.", flush=True)
    click = TEAM["click"]
    click(desk, "Choose Project")
    TEAM["type_in"](desk, "Search Project", "bin")
    click(desk, "Search")
    click(desk, "Cabinet · ID 1")
    expect(desk.get_by_role("textbox", name="Search Project")).to_have_count(0)
    frames(desk)
    click(desk, "Task (required)")
    desk.get_by_role("menuitem", name="Cut").dispatch_event("click")
    expect(desk.get_by_role("button", name="Task (required) Cut")).to_be_attached()
    frames(desk)
    click(desk, "Start session")
    expect(
        desk.get_by_role("group", name=re.compile("Recent .*Entry 2 Revision 1"))
    ).to_be_attached()

    def row(page, revision, status, actor, note=""):
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    f"Recent .*Entry 2 Revision {revision} Project Cabinet Task Cut Status {status} .*Started By Jo Edited By {actor} Note\\s*{note}$"
                ),
            )
        ).to_be_attached()

    if peers:
        # Discovery of another member's write must not silently replace a
        # snapshot or submit the current draft.
        prior = requests.count(("Kim", "read"))
        button("Check for changes · Recent")
        expect(
            phone.get_by_role("group", name=re.compile("New data available"))
        ).to_be_attached()
        assert requests[-1] == ("Kim", "check_changes")
        assert requests.count(("Kim", "read")) == prior
        assert requests.count(("Kim", "create_project")) == 1
    button("Refresh")
    row(phone, 1, "Running", "Jo")
    button("Edit entry 2")
    click(desk, "Edit entry 2")
    click(desk, "Status (required) Running")
    desk.get_by_role("menuitem", name="Done").dispatch_event("click")
    expect(desk.get_by_role("button", name="Status (required) Done")).to_be_attached()
    frames(desk)
    TEAM["type_in"](desk, "Note (required)", "Ready")
    click(desk, "Save changes")
    row(desk, 2, "Done", "Jo", "Ready")
    button("Save changes")
    message(phone, "Refresh Recent and review")
    print("Stale refused.", flush=True)
    button("Refresh")
    row(phone, 2, "Done", "Jo", "Ready")
    button("Edit entry 2")
    button("Replace draft")
    note = phone.get_by_role("textbox", name="Note (required)", exact=True)
    tap(phone, note)
    expect(note).to_be_focused()
    frames(phone)
    phone.keyboard.press("Control+a")
    phone.keyboard.type("Complete", delay=35)
    expect(note).to_have_value("Complete")
    drop = True
    button("Save changes")
    message(phone, "Could not confirm")
    button("Save changes")
    message(phone, "Not sent.")
    button("Check connection")
    message(phone, "Connected. Refresh")
    button("Dismiss")
    button("Refresh")
    row(phone, 3, "Done", "Kim", "Complete")
    click(desk, "Refresh")
    row(desk, 3, "Done", "Kim", "Complete")
    assert (
        not drop
        and requests.count(("Kim", "revise")) == 2
        and requests.count(("Kim", "check_session")) == 1
    )
    print("Confirmed final state and no replay.", flush=True)
    button("Sign out")
    message(phone, "Signed out.")
    assert phone.evaluate("touches") >= 10
    assert not outbound


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--chromium", type=Path, required=True)
    parser.add_argument(
        "--engine", default="webkit", choices=["webkit", "chromium", "firefox"]
    )
    parser.add_argument("--focus-only", action="store_true")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    if not __debug__ or args.repeat < 1:
        parser.error("Enable assertions and run at least once.")
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=args.chromium) as desktop,
        getattr(driver, args.engine).launch() as browser,
    ):
        print(args.engine, browser.version, flush=True)
        for _ in range(args.repeat):
            trial(driver, browser, desktop, args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - suppress credentials
        trace = " > ".join(
            f"{Path(f.filename).name}:{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
        )
        raise SystemExit(f"Workshop failed ({type(exc).__name__}) at {trace}") from None

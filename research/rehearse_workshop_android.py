"""Exercise the signed-in Flutter web app from an isolated AOSP shell and Chrome."""

import argparse
import os
import re
import runpy
import secrets
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
SHARED = runpy.run_path(str(HERE / "rehearse_workshop_studio.py"))
TEAM = SHARED["TEAM"]
click, frames, type_in = TEAM["click"], TEAM["frames"], TEAM["type_in"]
MOBILE = runpy.run_path(str(HERE.parent / "flutter/mobile/check_correction.py"))
adb = MOBILE["adb"]
SHELL = "org.chromium.webview_shell"


@contextmanager
def handset(driver):
    assert os.environ.get("ANDROID_SERIAL") == "emulator-5554"
    assert not any(
        os.environ.get(name)
        for name in (
            "ADB_SERVER_SOCKET",
            "ANDROID_ADB_SERVER_ADDRESS",
            "ADB_VENDOR_KEYS",
        )
    )
    MOBILE["check_device"]()
    assert not adb("forward", "--list")
    assert SHELL not in adb("shell", "ps", "-A")
    port = None
    try:
        adb(
            "shell",
            "am",
            "start",
            "-W",
            "-n",
            SHELL + "/.WebViewBrowserActivity",
            "-d",
            "about:blank",
        )
        for _ in range(20):
            pid = adb("shell", "pidof", SHELL)
            socket = f"webview_devtools_remote_{pid}"
            if (
                pid.isdigit()
                and f"@{socket}" in adb("shell", "cat", "/proc/net/unix").split()
            ):
                port = adb("forward", "tcp:0", "localabstract:" + socket)
                break
            time.sleep(0.2)
        assert port and port.isdigit()
        with driver.chromium.connect_over_cdp(
            f"http://127.0.0.1:{port}", no_defaults=True, timeout=9000
        ) as android:
            (context,) = android.contexts
            (page,) = context.pages
            assert "Android" in page.evaluate("navigator.userAgent")
            yield page
    finally:
        if port and port.isdigit():
            adb("forward", "--remove", f"tcp:{port}")
        adb("shell", "am", "force-stop", SHELL)
        adb("shell", "wm", "user-rotation", "free")


def exercise(driver, mobile, computer, url, root, codes):
    base = url.partition("#")[0]
    bridge = driver.request.new_context()
    lose_reply = False
    actions = []

    def join(page, actor):
        page.set_default_timeout(12000)

        def relay(route):
            nonlocal lose_reply
            request = route.request
            if not request.url.startswith(base):
                route.abort()
                raise AssertionError("Unexpected outbound request")
            if request.method == "POST":
                data = request.post_data_json
                action = data["action"]
                actions.append((actor, data["id"] if action == "submit" else action))
                if action == "check_session":
                    assert set(data) == {"action", "access"}
                if lose_reply and action == "submit":
                    assert page == mobile and data["id"] == "revise"
                    result = bridge.fetch(request, max_redirects=0)
                    assert result.ok and "result" in result.json()
                    lose_reply = False
                    route.abort()
                    return
            if page == mobile:
                # Relay to the same loopback URL. No guest listener or ADB reverse.
                route.fulfill(response=bridge.fetch(request, max_redirects=0))
            else:
                route.continue_()

        page.route("**/*", relay)
        page.goto(url)
        field = page.locator("input[type=password]")
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type(codes[actor], delay=35)
        click(page, "Sign in")
        expect(page.get_by_text(f"Signed in as {actor}", exact=False)).to_be_attached()
        print(f"Signed in as {actor}.", flush=True)

    def choose(page, label, value):
        click(page, label)
        page.get_by_role("menuitem", name=value).dispatch_event("click")

    def row(page, revision, status, actor, note=""):
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    f"Recent .*Entry 2 Revision {revision} Project Cabinet Task Cut Status {status} .*Started By Jo Edited By {actor} Note\\s*{note}$"
                ),
            )
        ).to_be_attached()

    def message(page, text):
        expect(
            page.locator("flt-semantics").get_by_text(text, exact=False)
        ).to_be_attached()

    jo = mobile
    kim = computer
    join(jo, "Jo")
    join(kim, "Kim")
    type_in(kim, "Title", "Cabinet")
    click(kim, "Create Project")
    message(kim, "Project ready.")
    click(jo, "Choose Project")
    type_in(jo, "Search Project", "bin")
    click(jo, "Search")
    click(jo, "Cabinet · ID 1")
    choose(jo, "Task (required)", "Cut")
    click(jo, "Start session")
    row(jo, 1, "Running", "Jo")
    click(kim, "Refresh")
    row(kim, 1, "Running", "Jo")
    click(jo, "Edit entry 2")
    click(kim, "Edit entry 2")
    choose(kim, "Status (required) Running", "Done")
    type_in(kim, "Note (required)", "Ready")
    click(kim, "Save changes")
    row(kim, 2, "Done", "Kim", "Ready")
    click(jo, "Save changes")
    message(jo, "Refresh Recent and review")
    click(jo, "Refresh")
    row(jo, 2, "Done", "Kim", "Ready")
    click(jo, "Edit entry 2")
    click(jo, "Replace draft")
    type_in(jo, "Note (required)", "Complete")
    print("Both editors observed revision 2 after a stale correction.", flush=True)
    width = jo.evaluate("innerWidth")
    for side, angle, condition in (
        ("landscape", "1", "w => innerWidth > w"),
        ("portrait", "0", "w => innerWidth === w"),
    ):
        adb("shell", "wm", "user-rotation", "lock", angle)
        jo.wait_for_function(condition, arg=width)
        frames(jo)
        expect(jo.get_by_role("textbox", name="Note (required)")).to_have_value(
            "Complete"
        )
        print(
            f"Retained draft in {side} at {jo.evaluate('innerWidth')} logical pixels.",
            flush=True,
        )
    lose_reply = True
    click(jo, "Save changes")
    message(jo, "Could not confirm")
    click(jo, "Save changes")
    message(jo, "Not sent.")
    click(jo, "Check connection")
    message(jo, "Connected. Refresh")
    click(jo, "Dismiss")
    click(jo, "Refresh")
    row(jo, 3, "Done", "Jo", "Complete")
    click(kim, "Refresh")
    row(kim, 3, "Done", "Jo", "Complete")
    assert (
        not lose_reply
        and actions.count(("Jo", "revise")) == 2
        and actions.count(("Jo", "check_session")) == 1
        and actions.count(("Jo", "start")) == 1
        and actions.count(("Kim", "create_project")) == 1
        and actions.count(("Kim", "revise")) == 1
    )
    (root / "Kim.revoked").touch()
    click(kim, "Refresh")
    message(kim, "Access ended.")
    click(jo, "Sign out")
    message(jo, "Signed out.")
    for page in jo, kim:
        expect(page.get_by_role("heading", name="Team workshop")).to_have_count(0)
        assert not page.locator("input, textarea").evaluate_all(
            "(fields, probes) => fields.some(field => probes.includes(field.value))",
            [*codes.values(), "bin", "Complete", "Ready"],
        )
    bridge.dispose()
    print(
        "Lost acknowledgement, reconnect without replay, revision 3, revocation and sign out passed."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--chromium", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions.")
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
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
        with (
            handset(driver) as mobile,
            driver.chromium.launch(executable_path=args.chromium) as desktop,
            SHARED["serve"](cmd) as url,
        ):
            exercise(
                driver,
                mobile,
                desktop.new_page(service_workers="block"),
                url,
                root,
                codes,
            )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - suppress browser credentials
        trace = " > ".join(
            f"{Path(f.filename).name}:{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
        )
        raise SystemExit(f"Workshop failed ({type(exc).__name__}) at {trace}") from None

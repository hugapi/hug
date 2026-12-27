"""Rehearse the team workshop in two isolated narrow Chromium contexts."""

import argparse
import os
import re
import runpy
import secrets
import select
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
click, frames, type_in = (helpers[name] for name in ("click", "frames", "type_in"))


def exercise(browser, url, root, codes, *, trial=None, peers=True, watch=False):
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
    assert origin.scheme == ("https" if trial else "http")
    base = f"{origin.scheme}://{origin.netloc}/"
    outbound = []
    interrupt = []

    def check_retention(page):
        retained = page.locator("input, textarea").evaluate_all(
            "(fields, probes) => fields.some(field => probes.includes(field.value))",
            [*codes.values(), "bin"],
        )
        assert not retained, "A discarded credential or lookup remains in a web input."

    def join(width, actor):
        page = browser.new_page(
            service_workers="block",
            viewport={"width": width, "height": 844},
            extra_http_headers={"X-Hug-Trial": trial} if trial else None,
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2,
        )
        page.set_default_timeout(7000)
        actions = []

        def local_only(route):
            request = route.request
            if not request.url.startswith(base):
                outbound.append(request.method)
                route.abort()
                return
            if request.method == "POST":
                data = request.post_data_json
                action = data["action"]
                actions.append(data["id"] if action == "submit" else action)
                if interrupt and action == "submit":
                    result = route.fetch()
                    assert result.ok and "result" in result.json()
                    interrupt.pop()
                    route.abort()
                    return
            route.continue_()

        page.route("**/*", local_only)
        page.goto(url)
        field = page.locator("input[type=password]")
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type(codes[actor], delay=25)
        click(page, "Sign in")
        expect(page.get_by_text(f"Signed in as {actor}", exact=False)).to_be_attached()
        check_retention(page)
        return page, actions

    def row(page, revision, status, note=""):
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    f"Recent .*Entry 2 Revision {revision} Project Cabinet Task Cut Status {status} .*Started By Jo .*Note\\s*{note}$"
                ),
            )
        ).to_be_attached()

    def choose(page, field, value):
        click(page, field)
        page.get_by_role("menuitem", name=value).dispatch_event("click")

    kim, ka = join(390, "Kim")
    jo, ja = join(360, "Jo")

    def return_to_tab(page):
        # Headless Chromium keeps both contexts focused. Exercise Flutter's
        # actual web lifecycle handlers with synthetic focus events.
        page.evaluate("window.dispatchEvent(new Event('blur'))")
        frames(page)
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        frames(page)

    refresh = kim.get_by_role("checkbox", name=re.compile("Refresh on return"))
    if peers:
        expect(refresh).to_have_count(0)
    else:
        expect(refresh).not_to_be_checked()
        return_to_tab(kim)
        refresh.dispatch_event("click")
        expect(refresh).to_be_checked()
    type_in(kim, "Title", "Cabinet")
    click(kim, "Create Project")
    expect(
        kim.locator("flt-semantics").get_by_text("Project ready.", exact=False)
    ).to_be_attached()
    if watch:
        subscription = kim.get_by_role("checkbox", name=re.compile("Watch for changes"))
        expect(subscription).not_to_be_checked()
        subscription.dispatch_event("click")
        expect(subscription).to_be_checked()
    click(jo, "Choose Project")
    type_in(jo, "Search Project", "bin")
    click(jo, "Search")
    click(jo, "Cabinet · ID 1")
    choose(jo, "Task (required)", "Cut")
    click(jo, "Start session")
    row(jo, 1, "Running")
    if not watch:
        return_to_tab(kim)
    if peers:
        banner = re.compile("New data available. Refresh to update.")
        expect(kim.get_by_role("group", name=banner)).to_be_attached()
        if watch:
            assert ka[-1] == "wait_changes"
            subscription.dispatch_event("click")
            expect(subscription).not_to_be_checked()
        else:
            assert ka[-1] == "check_changes"
        assert ka.count("read") == 1
        click(kim, "Refresh")
    row(kim, 1, "Running")
    check_retention(jo)
    choose(kim, "Show · Recent Everyone", "Started by me")
    click(kim, "Apply filters · Recent")
    expect(kim.get_by_role("group", name="Recent No entries yet.")).to_be_attached()
    choose(kim, "Show · Recent Started by me", "Everyone")
    click(kim, "Apply filters · Recent")
    row(kim, 1, "Running")
    click(jo, "Edit entry 2")
    click(kim, "Edit entry 2")
    choose(kim, "Status (required) Running", "Done")
    click(kim, "Save changes")
    expect(
        kim.locator("flt-semantics").get_by_text("Leave a handoff note", exact=False)
    ).to_be_attached()
    # Wait for validation's focus transfer. When Chromium leaves the field
    # inactive, focus the actual text input before typing.
    note = kim.get_by_role("textbox", name="Note (required)")
    frames(kim)
    note.focus()
    expect(note).to_be_focused()
    frames(kim)
    kim.keyboard.type("Ready", delay=30)
    expect(note).to_have_value("Ready")
    click(kim, "Save changes")
    row(kim, 2, "Done", "Ready")
    type_in(jo, "Note (required)", "Draft")
    if peers:
        click(jo, "Check for changes · Recent")
        expect(jo.get_by_role("group", name=banner)).to_be_attached()
        expect(jo.get_by_role("textbox", name="Note (required)")).to_have_value("Draft")
        assert ja[-1] == "check_changes" and ja.count("read") == 2
    click(jo, "Save changes")
    expect(
        jo.locator("flt-semantics").get_by_text(
            "Refresh Recent and review", exact=False
        )
    ).to_be_attached()
    click(jo, "Refresh")
    row(jo, 2, "Done", "Ready")
    click(jo, "Edit entry 2")
    click(jo, "Replace draft")
    type_in(jo, "Note (required)", "Complete")
    # Discard the response after the server accepted the transaction.
    # The client must show uncertainty, never silently repeat the writer.
    interrupt.append(True)
    click(jo, "Save changes")
    expect(
        jo.locator("flt-semantics").get_by_text("Could not confirm", exact=False)
    ).to_be_attached()
    expect(
        jo.locator("flt-semantics").get_by_text("Connection interrupted.", exact=False)
    ).to_be_attached()
    # A blocked second save must not reach the wire, including after the
    # connection returns. The check itself must contain no draft values.
    click(jo, "Save changes")
    expect(
        jo.locator("flt-semantics").get_by_text("Not sent.", exact=False)
    ).to_be_attached()
    jo.context.set_offline(True)
    click(jo, "Check connection")
    expect(jo.get_by_role("button", name="Check connection")).to_be_enabled()
    jo.context.set_offline(False)
    with jo.expect_request(lambda r: r.method == "POST") as probe:
        click(jo, "Check connection")
    assert set(probe.value.post_data_json) == {"action", "access"}
    expect(
        jo.locator("flt-semantics").get_by_text("Connected. Refresh", exact=False)
    ).to_be_attached()
    click(jo, "Dismiss")
    click(jo, "Refresh")
    row(jo, 3, "Done", "Complete")
    (root / "Kim.revoked").touch()
    return_to_tab(kim)
    expect(
        kim.locator("flt-semantics").get_by_text("Access ended.", exact=False)
    ).to_be_attached()
    click(jo, "Sign out")
    expect(
        jo.locator("flt-semantics").get_by_text("Signed out.", exact=False)
    ).to_be_attached()
    reopened, launched = join(360, "Jo")
    row(reopened, 3, "Done", "Complete")
    assert launched == ["open", "sign_in", "read"]

    # A new server on the same port rejects the original launch secret.
    # Simulate losing a read, then seeing that rejection during the probe.
    def replaced_server(route):
        data = route.request.post_data_json
        if data["action"] == "read":
            route.abort()
        else:
            assert data["action"] == "check_session"
            assert set(data) == {"action", "access"}
            route.fulfill(status=403)

    reopened.route(base + "session", replaced_server, times=2)
    click(reopened, "Refresh")
    click(reopened, "Check connection")
    expect(
        reopened.locator("flt-semantics").get_by_text("Access ended.", exact=False)
    ).to_be_attached()
    assert not outbound and not interrupt
    for page in (kim, jo, reopened):
        check_retention(page)
        expect(page.get_by_role("heading", name="Team workshop")).to_have_count(0)
    assert ka == [
        "open",
        "sign_in",
        "read",
        "create_project",
        *(["wait_changes" if watch else "check_changes"] if peers else []),
        "read",
        "read",
        "read",
        "revise",
        "revise",
        "read",
        "check_changes" if peers else "read",
    ], ka
    assert ja == [
        "open",
        "sign_in",
        "read",
        "lookup",
        "lookup",
        "start",
        "read",
        *(["check_changes"] if peers else []),
        "revise",
        "read",
        "revise",
        "check_session",
        "check_session",
        "read",
        "sign_out",
    ], ja


def history(browser, url, code, *, require_cache=False):
    """Follow the browser's actual history, keeping each access token in memory."""
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
    host = "http://" + origin.netloc
    page = browser.new_page(service_workers="block")
    page.set_default_timeout(8000)
    page.add_init_script("""window.addEventListener('pageshow', event => {
        if (event.persisted) sessionStorage.setItem('restored', 'yes');
    });""")
    if require_cache:
        # Production uses no-store, so Chromium normally chooses a full reload.
        # Only the empty static shell in this disposable test can be restored.
        def static_shell(route):
            response = route.fetch()
            headers = response.headers
            assert headers["cache-control"] == "no-store"
            headers["cache-control"] = "private, no-cache"
            route.fulfill(response=response, headers=headers)

        page.route(host + "/", static_shell, times=1)
    page.goto(url)
    expect(page.locator("input[type=password]")).to_be_focused()
    frames(page)
    page.keyboard.type(code, delay=25)
    with page.expect_request(
        lambda r: r.url == host + "/session" and r.post_data_json["action"] == "read"
    ) as first_read:
        click(page, "Sign in")
    access = first_read.value.post_data_json["access"]
    expect(page.get_by_role("heading", name="Team workshop")).to_be_attached()
    page.goto(host + "/version.json")
    # The document has gone away. Its keepalive request should retire the
    # specific access token even if the user never navigates back.
    deadline = time.monotonic() + 5
    while True:
        result = page.request.post(
            host + "/session",
            headers={"X-Hug-Session": origin.fragment, "Origin": host},
            data={"action": "read", "id": "recent", "access": access},
        )
        if result.json().get("denied"):
            break
        if time.monotonic() >= deadline:
            raise AssertionError("An abandoned tab still had active access.")
        page.wait_for_timeout(100)
    page.go_back(wait_until="commit")
    expect(
        page.get_by_role("button", name="Sign in").or_(
            page.get_by_text("Reopen the original private link", exact=False)
        )
    ).to_be_attached(timeout=10000)
    expect(page.get_by_role("heading", name="Team workshop")).to_have_count(0)
    restored = page.evaluate("sessionStorage.getItem('restored') === 'yes'")
    print("Browser history restored cached page:", restored)
    if require_cache:
        reasons = page.evaluate(
            "JSON.stringify(performance.getEntriesByType('navigation').map(e => e.notRestoredReasons?.reasons))"
        )
        assert restored, reasons
    page.goto("about:blank")
    page.goto(url)
    expect(page.get_by_role("button", name="Sign in")).to_be_attached()
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path)
    parser.add_argument("--history-only", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--peer-notices", action="store_true")
    mode.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--exercise-bfcache",
        action="store_true",
        help="Use full Chromium and allow the empty shell to enter its history cache in a separate test.",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        root = Path(folder)
        shutil.copy(HERE.parent / "examples/workshop_team/app.py", root)
        if not (args.peer_notices or args.watch):
            source = root / "app.py"
            source.write_text(
                source.read_text().replace('            notify_peers="workshop",\n', "")
            )
        codes = {name: secrets.token_hex(16) for name in ("Kim", "Jo")}
        venv = args.venv.resolve() / "bin"
        env = {
            **os.environ,
            "HUG_PYTHON": str(venv / "python"),
            "WORKSHOP_KIM": codes["Kim"],
            "WORKSHOP_JO": codes["Jo"],
        }
        command = [venv / "hug", "web", "--sign-in", "--no-open", "app.py"]
        with subprocess.Popen(
            command, cwd=root, env=env, stdout=subprocess.PIPE, text=True
        ) as app:
            try:
                if not select.select([app.stdout], [], [], 15)[0]:
                    raise TimeoutError("Local workshop did not start.")
                with driver.chromium.launch(
                    executable_path=args.chromium,
                    ignore_default_args=["--disable-back-forward-cache"],
                ) as browser:
                    url = app.stdout.readline().strip()
                    try:
                        history(browser, url, codes["Jo"])
                        if args.exercise_bfcache:
                            history(browser, url, codes["Jo"], require_cache=True)
                        if not args.history_only:
                            exercise(
                                browser,
                                url,
                                root,
                                codes,
                                peers=args.peer_notices or args.watch,
                                watch=args.watch,
                            )
                    except (Error, AssertionError) as failure:
                        # Browser diagnostics may include private login fields.
                        report = str(failure).partition("Aria snapshot:")[0]
                        for value in [*codes.values(), urlsplit(url).fragment]:
                            if value:
                                report = report.replace(value, "[redacted]")
                        raise AssertionError(report) from None
            finally:
                app.terminate()
    if not args.history_only:
        print(
            "Verified separate member sign-ins, lookup, filters, stale and interrupted corrections, revocation and reconnect."
        )

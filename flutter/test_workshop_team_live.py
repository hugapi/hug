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
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
click, frames, type_in = (helpers[name] for name in ("click", "frames", "type_in"))


def exercise(browser, url, root, codes):
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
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
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2,
        )
        page.set_default_timeout(7000)
        actions = []

        def local_only(route):
            request = route.request
            if not request.url.startswith("http://" + origin.netloc + "/"):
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
    type_in(kim, "Title", "Cabinet")
    click(kim, "Create Project")
    expect(
        kim.locator("flt-semantics").get_by_text("Project ready.", exact=False)
    ).to_be_attached()
    click(jo, "Choose Project")
    type_in(jo, "Search Project", "bin")
    click(jo, "Search")
    click(jo, "Cabinet · ID 1")
    choose(jo, "Task (required)", "Cut")
    click(jo, "Start session")
    row(jo, 1, "Running")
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
    type_in(kim, "Note (required)", "Ready")
    click(kim, "Save changes")
    row(kim, 2, "Done", "Ready")
    type_in(jo, "Note (required)", "Draft")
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
    click(jo, "Refresh")
    row(jo, 3, "Done", "Complete")
    (root / "Kim.revoked").touch()
    click(kim, "Refresh")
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
    click(reopened, "Sign out")
    expect(
        reopened.locator("flt-semantics").get_by_text("Signed out.", exact=False)
    ).to_be_attached()
    assert not outbound and not interrupt
    for page in (kim, jo):
        check_retention(page)
        expect(page.get_by_role("heading", name="Team workshop")).to_have_count(0)
    assert ka == [
        "open",
        "sign_in",
        "read",
        "create_project",
        "read",
        "read",
        "read",
        "revise",
        "revise",
        "read",
        "read",
    ], ka
    assert ja == [
        "open",
        "sign_in",
        "read",
        "lookup",
        "lookup",
        "start",
        "read",
        "revise",
        "read",
        "revise",
        "read",
        "sign_out",
    ], ja


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        root = Path(folder)
        shutil.copy(HERE.parent / "examples/workshop_team/app.py", root)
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
                with driver.chromium.launch(executable_path=args.chromium) as browser:
                    url = app.stdout.readline().strip()
                    try:
                        exercise(browser, url, root, codes)
                    except (Error, AssertionError) as failure:
                        # Browser diagnostics may include private login fields.
                        report = str(failure).partition("Aria snapshot:")[0]
                        for value in [*codes.values(), urlsplit(url).fragment]:
                            if value:
                                report = report.replace(value, "[redacted]")
                        raise AssertionError(report) from None
            finally:
                app.terminate()
    print(
        "Verified separate member sign-ins, lookup, filters, stale and interrupted corrections, revocation and reconnect."
    )

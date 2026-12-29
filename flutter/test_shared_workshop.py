"""Exercise one protected, loopback Flutter web server from two browser profiles."""

import argparse
import re
import runpy
import select
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
SOURCE = runpy.run_path(str(HERE / "test_runtime.py"))["SHARED_WORKSHOP"]
helpers = runpy.run_path(str(HERE / "test_browser.py"))
click, frames, type_in = (helpers[name] for name in ("click", "frames", "type_in"))


def exercise(browser, url, folder):
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
    outbound = []

    def join(width, login, actor):
        page = browser.new_page(
            service_workers="block", viewport={"width": width, "height": 844}
        )
        page.set_default_timeout(10000)
        actions = []

        def local_only(route):
            request = route.request
            if not request.url.startswith("http://" + origin.netloc + "/"):
                outbound.append(request.method)
                route.abort()
                return
            if request.method == "POST":
                data = request.post_data_json
                actions.append(
                    data.get("id") if data["action"] == "submit" else data["action"]
                )
            route.continue_()

        page.route("**/*", local_only)
        page.goto(url)
        expect(page.get_by_role("button", name="Sign in")).to_be_attached()
        field = page.locator("input[type=password]")
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type(login, delay=30)
        click(page, "Sign in")
        expect(
            page.get_by_role("heading", name="Workshop for " + actor)
        ).to_be_attached()
        expect(
            page.get_by_role("group", name="Recent No entries yet.")
        ).to_be_attached()
        return page, actions

    def entry(page, revision, material, author):
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    f"Recent Entry 1 Revision {revision} Material {material} Author {author}"
                ),
            )
        ).to_be_attached()

    a, actions_a = join(390, "Test A", "Kim")
    b, actions_b = join(360, "Test B", "Jo")
    type_in(a, "Material", "Birch")
    click(a, "Record")
    entry(a, 1, "Birch", "Kim")
    type_in(b, "Material", "Draft")
    click(b, "Refresh")
    entry(b, 1, "Birch", "Kim")
    for page, value in ((a, "Elm"), (b, "Ash")):
        click(page, "Edit entry 1")
        type_in(page, "Replacement", value)
    click(b, "Correct")
    entry(b, 2, "Ash", "Jo")
    click(a, "Correct")
    expect(a.get_by_text("Refresh and review", exact=False)).to_be_attached()
    click(a, "Refresh")
    entry(a, 2, "Ash", "Jo")
    for page, field, value in ((a, "Replacement", "Elm"), (b, "Material", "Draft")):
        control = page.get_by_role("textbox", name=field)
        control.dispatch_event("click")
        expect(control).to_be_focused()
        expect(control).to_have_value(value)
    (folder / "Kim.revoked").touch()
    click(a, "Refresh")
    expect(
        a.locator("flt-semantics").get_by_text("Access ended.", exact=False)
    ).to_be_attached()
    click(b, "Refresh")
    entry(b, 2, "Ash", "Jo")
    click(b, "Sign out")
    expect(
        b.locator("flt-semantics").get_by_text("Signed out.", exact=False)
    ).to_be_attached()
    expect(b.get_by_role("heading", name="Workshop for Jo")).to_have_count(0)
    assert actions_a == [
        "open",
        "sign_in",
        "read",
        "record",
        "read",
        "correct",
        "read",
        "read",
    ], actions_a
    assert actions_b == [
        "open",
        "sign_in",
        "read",
        "read",
        "correct",
        "read",
        "read",
        "sign_out",
    ], actions_b
    assert not outbound
    a.close()
    b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--chromium", type=Path)
    parser.add_argument("--runtime", type=Path, default=HERE / "runtime.py")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        root = Path(folder)
        (root / "file.py").write_text(SOURCE, encoding="utf-8")
        command = [
            str(Path(args.python).absolute()),
            "-IB",
            args.runtime.resolve(),
            "--web",
            "--sign-in",
            "--no-open",
            "file.py",
        ]
        with subprocess.Popen(
            command, cwd=root, stdout=subprocess.PIPE, text=True
        ) as app:
            try:
                if not select.select([app.stdout], [], [], 12)[0]:
                    raise TimeoutError("Local workshop did not start.")
                with driver.chromium.launch(executable_path=args.chromium) as browser:
                    exercise(browser, app.stdout.readline().strip(), root)
            finally:
                app.terminate()
    print(
        "Two isolated browser profiles shared one workshop and rejected stale and revoked operations."
    )

"""Use a real protected Flutter app to create, retire and correct choices."""

import argparse
import os
import re
import runpy
import secrets
import select
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
click, frames, type_in = (helpers[name] for name in ("click", "frames", "type_in"))


def project(root):
    # Only the disposable variant adds archive support and call counters.
    source = (HERE.parent / "examples/workshop_team/app.py").read_text()
    for original, replacement in (
        ("    created_by: str", "    created_by: str\n    archived: bool = False"),
        (
            'hug.Reference(projects, label="title")',
            'hug.Reference(projects, label="title", archived="archived")',
        ),
        ("    sessions.add(", '    _mark("start")\n    sessions.add('),
        (
            "    return sessions.snapshots(",
            '    _mark("read")\n    return sessions.snapshots(',
        ),
    ):
        assert source.count(original) == 1
        source = source.replace(original, replacement)
    source += """
def _mark(call):
    with open("calls", "a") as output:
        print(call, file=output)
"""
    (root / "app.py").write_text(source)


def exercise(browser, width, root, venv, url, code):
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
    page = browser.new_page(
        service_workers="block",
        viewport={"width": width, "height": 844},
        is_mobile=width < 600,
        has_touch=width < 600,
    )
    page.set_default_timeout(8000)
    outbound = []
    starts = []

    def local_only(route):
        if route.request.url.startswith("http://" + origin.netloc + "/"):
            if route.request.method == "POST":
                message = route.request.post_data_json
                if message.get("action") == "submit" and message.get("id") == "start":
                    starts.append(message["values"])
            route.continue_()
        else:
            outbound.append(route.request.method)
            route.abort()

    page.route("**/*", local_only)
    page.goto(url)
    expect(page.locator("input[type=password]")).to_be_focused()
    frames(page)
    page.keyboard.type(code, delay=25)
    click(page, "Sign in")
    expect(page.get_by_text("Signed in as Jo", exact=False)).to_be_attached()
    expect(page.get_by_role("group", name="Recent No entries yet.")).to_be_attached()

    def calls():
        return (root / "calls").read_text().splitlines()

    def admin(statement):
        subprocess.run(
            [
                venv / "python",
                "-IB",
                "-c",
                "from runpy import run_path; projects = run_path('app.py')['projects']; "
                + statement,
            ],
            cwd=root,
            check=True,
        )

    def create(title):
        type_in(page, "Title", title)
        click(page, "Create Project")
        expect(
            page.locator("flt-semantics").get_by_text("Project ready.", exact=False)
        ).to_be_attached()
        click(page, "Refresh choices")
        expect(
            page.get_by_role("button", name=title + " · ID ", exact=False).first
        ).to_be_attached()

    note = page.get_by_role("textbox", name="Note", exact=True)
    click(page, "Task (required)")
    page.get_by_role("menuitem", name="Paint").dispatch_event("click")
    type_in(page, "Note", "Thin coat")
    click(page, "Choose Project")
    frames(page)
    expect(
        page.locator('[aria-label*="No choices yet."]')
        .or_(page.get_by_text("No choices yet.", exact=False))
        .first
    ).to_be_attached()
    for title in ("Drawer", "Shelf", "Door"):
        create(title)
    entries = page.get_by_role(
        "button", name=re.compile(r"^(Drawer|Door|Shelf) · ID \d+$")
    )
    expect(entries).to_have_text(["Door · ID 3", "Shelf · ID 2", "Drawer · ID 1"])
    click(page, "Drawer · ID 1")
    for command, next_choice in (
        ("projects.delete(1, 1)", "Shelf · ID 2"),
        ("projects.update(2, 1, archived=True)", "Door · ID 3"),
    ):
        admin(command)
        click(page, "Start session")
        expect(
            page.locator("flt-semantics").get_by_text(
                "Choose an available record", exact=False
            )
        ).to_be_attached()
        assert starts[-1]["note"] == "Thin coat" and starts[-1]["task"] == "Paint"
        assert calls() == ["read"]
        click(page, "Change Project")
        expect(entries.first).to_be_attached()
        expect(page.get_by_role("button", name="Drawer · ID 1")).to_have_count(0)
        if next_choice == "Door · ID 3":
            expect(entries).to_have_text([next_choice])
        click(page, next_choice)
        expect(
            page.locator("flt-semantics").get_by_text(
                "Choose an available record", exact=False
            )
        ).not_to_be_attached()
    click(page, "Start session")
    expect(
        page.get_by_role(
            "group",
            name=re.compile(
                "Recent .*Entry 4 Revision 1 Project Door Task Paint.*Note Thin coat"
            ),
            exact=False,
        )
    ).to_be_attached()
    assert [item["project"] for item in starts] == ["1", "2", "3"]
    expect(note).to_have_value("")
    assert calls() == ["read", "start", "read"]
    (root / "Jo.revoked").touch()
    click(page, "Change Project")
    expect(
        page.locator("flt-semantics").get_by_text("Access ended.", exact=False)
    ).to_be_attached()
    expect(page.get_by_text("Door", exact=False)).to_have_count(0)
    assert not outbound and calls() == ["read", "start", "read"]
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    venv = args.venv.resolve() / "bin"
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=args.chromium) as browser,
    ):
        for width in (360, 1280):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                project(root)
                env = {
                    **os.environ,
                    "HUG_PYTHON": str(venv / "python"),
                    "WORKSHOP_KIM": secrets.token_hex(16),
                    "WORKSHOP_JO": secrets.token_hex(16),
                }
                with subprocess.Popen(
                    [venv / "hug", "web", "--sign-in", "--no-open", "app.py"],
                    cwd=root,
                    env=env,
                    stdout=subprocess.PIPE,
                    text=True,
                ) as app:
                    try:
                        if not select.select([app.stdout], [], [], 15)[0]:
                            raise TimeoutError("Local workshop did not start.")
                        url = app.stdout.readline().strip()
                        try:
                            exercise(
                                browser, width, root, venv, url, env["WORKSHOP_JO"]
                            )
                        except (Error, AssertionError) as exc:
                            report = str(exc).partition("Aria snapshot:")[0]
                            for value in [
                                env["WORKSHOP_JO"],
                                env["WORKSHOP_KIM"],
                                urlsplit(url).fragment,
                            ]:
                                if value:
                                    report = report.replace(value, "[redacted]")
                            raise AssertionError(report) from None
                        print(f"Verified {width}px signed-in relationship roundtrip.")
                    finally:
                        app.terminate()

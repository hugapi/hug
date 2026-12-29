"""Reopen the fictional linked journal in isolation after local sync."""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click


def trial(browser, root, fixture, launcher, app):
    for name in ["file.py", "rehearse.py", "replica_app.py"]:
        shutil.copyfile(fixture / name, root / name)
    subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            """
from pathlib import Path
from hug import sync
import runpy
runpy.run_path("rehearse.py")["exercise"](Path.cwd(),sync.sqlite("authority.db"),("ari","sky"),runpy.run_path("file.py"))
""",
        ],
        cwd=root,
        timeout=30,
        check=True,
    )
    before = {f: f.read_bytes() for f in root.iterdir()}
    if launcher:
        with visit(
            browser,
            root,
            [launcher, "hug", "design", "--web", "--no-open", "replica_app.py"],
        ) as page:
            page.set_viewport_size({"width": 1400, "height": 1200})
            click(page, "Data model")
            click(page, "Event")
            expect(button(page, "activity → Activity")).to_be_enabled()
            expect(button(page, "person → Person")).to_be_enabled()
            expect(
                page.get_by_text("Linked offline copy", exact=False).first
            ).to_be_attached()
            assert "Blue glaze" not in page.locator("body").aria_snapshot()
            click(page, "Inspect activity impact")
            impact = page.locator("body").aria_snapshot()
            assert "capture → .add" in impact
            assert "pending parent" in impact
            assert "Blue glaze" not in impact
            click(page, "Back to model")
            click(page, "Close")
            click(page, "Data and sync")
            expect(
                page.get_by_text("Linked SQLite replica", exact=True).first
            ).to_be_attached()
            assert "capture → .add" in page.locator("body").aria_snapshot()
        assert {f: f.read_bytes() for f in root.iterdir()} == before
    with visit(
        browser, root, [app, "hug", "web", "--no-open", "replica_app.py"]
    ) as page:
        page.set_viewport_size({"width": 1400, "height": 1200})
        journal = page.get_by_role(
            "group",
            name=re.compile(
                "Entries .*Blue glaze Person ari Note.*Glazing Person sky|Entries .*Glazing Person sky Note.*Blue glaze Person ari"
            ),
        )
        expect(journal).to_be_attached()
        for field, label in [("Activity", "Blue glaze"), ("Person", "sky")]:
            click(page, "Choose " + field)
            page.get_by_role("button", name=re.compile("^" + label + " · ID ")).click()
            expect(button(page, "Change " + field)).to_be_enabled()
        enter(page, "Note", "Check kiln")
        actions = []
        page.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json.get("action"))
                if r.method == "POST"
                else None
            ),
        )
        click(page, "Capture")
        expect(
            page.get_by_role(
                "group",
                name=re.compile("Entries .*Blue glaze Person sky Note Check kiln"),
            )
        ).to_be_attached()
        assert actions == ["submit", "read"], actions
    with visit(
        browser, root, [app, "hug", "web", "--no-open", "replica_app.py"]
    ) as page:
        expect(
            page.get_by_role(
                "group",
                name=re.compile("Entries .*Blue glaze Person sky Note Check kiln"),
            )
        ).to_be_attached()
        expect(
            page.get_by_role(
                "group", name=re.compile("Entries .*Blue glaze Person ari")
            )
        ).to_be_attached()
        expect(
            page.get_by_role("group", name=re.compile("Entries .*Glazing Person sky"))
        ).to_be_attached()
    subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            """
import runpy
from hug import sync
cache=sync.replica('ari.db','journal',runpy.run_path('file.py')['model'],household='studio',subject='ari')
states=[operation['state'] for operation in cache.operations().values()]
assert states.count('pending')==1
""",
        ],
        cwd=root,
        timeout=30,
        check=True,
    )
    print("Reopened pending link and both confirmed events. One write and one refresh.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        browser = driver.chromium.launch()
        trial(browser, Path(temp), args.fixture, args.studio, args.app_launcher)
        browser.close()

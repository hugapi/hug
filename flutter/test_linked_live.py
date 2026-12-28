"""Reopen the fictional two-client cache in an installed Flutter app."""

import argparse
import runpy
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = """
import runpy
from pathlib import Path
from hug import sync
runpy.run_path("rehearse.py")["exercise"](Path.cwd(),sync.sqlite("authority.db"),("ari","sky"),runpy.run_path("file.py"))
"""


def browser(launcher, root):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with sync_playwright() as driver, driver.chromium.launch() as client:
        for first in [True, False]:
            with web["session"](
                client, [launcher, "hug", "web"], root, "replica_app.py", 390
            ) as (page, actions):

                def shown(value):
                    expect(
                        page.get_by_role("group", name=value)
                        .or_(page.get_by_text(value))
                        .first
                    ).to_be_attached()

                try:
                    for value in ("Blue glaze", "Glazing", "ari", "sky"):
                        shown(value)
                    if first:
                        for field, label in (
                            ("Activity", "Blue glaze"),
                            ("Person", "sky"),
                        ):
                            web["click"](page, "Choose " + field)
                            option = page.get_by_role("button", name=label + " · ID ")
                            expect(option).to_have_count(1)
                            option.dispatch_event("click")
                        web["type_in"](page, "Note", "Afternoon")
                        web["click"](page, "Capture")
                    shown("Afternoon")
                    expected = ["open", "read"]
                    if first:
                        expected += ["lookup", "lookup", "capture", "read"]
                    if actions != expected:
                        raise AssertionError(actions)
                except Exception:
                    print(page.locator("body").aria_snapshot(), actions)
                    raise
                print(actions)


def native(launcher, root):
    n = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        n["isolate"](root, stack)
        c = n["controls"]("org.hugapi.hug_flutter")
        for _ in range(2):
            with n["running"](launcher, "hug", "ui", "replica_app.py"):
                for expected in ("Blue glaze", "Glazing", "ari", "sky"):
                    n["wait"](
                        lambda expected=expected: any(
                            expected in (node.get_name() or "") for node in c.nodes()
                        ),
                        expected,
                    )
                c.tap("button", "Choose Activity")
                for title in ("Blue glaze", "Glazing"):
                    n["wait"](
                        lambda title=title: c.find("button", title + " · ID "), title
                    )
            n["wait"](lambda: not list(c.nodes()), "close")
        print("Both cached relationships and both picker IDs after restart.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for source in (HERE.parent / "examples/linked_journal").glob("*.py"):
            shutil.copyfile(source, root / source.name)
        subprocess.run(
            [launcher, "python", "-IB", "-c", SEED], cwd=root, check=True, timeout=20
        )
        (native if args.native else browser)(launcher, root)

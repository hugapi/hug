"""Check the installed Flutter Studio wheel with hug-tasks or after removal."""

import argparse
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
TITLE = "hug-tasks · task_plans"
EMPTY = "No extension panels installed."


def browser(cli, project, expected):
    from playwright.sync_api import expect, sync_playwright

    sys.path.insert(0, str(HERE))
    from rehearse import button, focus, visit

    with sync_playwright() as driver:
        chrome = driver.chromium.launch()
        with visit(chrome, project, [cli, "design", "--web", "--no-open", "."]) as page:
            button(page, "Close canvas").click()
            expect(button(page, "Close canvas")).to_have_count(0)
            expect(button(page, "Extension panels (F8)")).to_be_visible()
            page.keyboard.press("F8")
            text = page.locator("flt-semantics").get_by_text(expected, exact=True)
            expect(text).to_be_visible()
            expect(button(page, "Close")).to_be_visible()
            focus(page, button(page, "Close"))
            expect(button(page, "Close")).to_be_focused()
            page.keyboard.press("Escape")
            expect(text).to_have_count(0)
        chrome.close()


def desktop(cli, project, expected):
    sys.path.insert(0, str(HERE.parents[1] / "flutter"))
    from native_smoke import controls, isolate, running, wait

    with ExitStack() as stack:
        scratch = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        isolate(scratch, stack)
        os.chdir(project)
        os.environ.update(TMPDIR=str(scratch), HUG_PYTHON=str(cli.with_name("python")))
        ui = controls("com.example.hug_studio_flutter")
        with running(cli, "design", "."):
            ui.tap("button", "Close canvas")
            ui.tap("button", "Extension panels (F8)")
            wait(
                lambda: any(expected in (n.get_name() or "") for n in ui.nodes()),
                expected,
            )
            ui.tap("button", "Close")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--empty", action="store_true")
    args = parser.parse_args()
    # The Playwright driver may live outside the installed editor environment.
    os.environ["HUG_PYTHON"] = str(args.cli.absolute().with_name("python"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "check.py"
        data = b'from pathlib import Path\nPath("imported").touch()\ndef fee(n: int) -> int:\n    return n * 2\n'
        source.write_bytes(data)
        (desktop if args.desktop else browser)(
            args.cli.absolute(), root, EMPTY if args.empty else TITLE
        )
        assert list(root.iterdir()) == [source] and source.read_bytes() == data
        print("Panel check passed with unchanged project")

"""Verify the private launcher on a temporary project. Requires installed Chromium."""

import argparse
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

SOURCE = '''from pathlib import Path

Path("imported").touch()

def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    Path("called").touch()
    return weight * (4.50 if international else 1.25)
'''


@contextmanager
def launch(browser, start, root, *command, target="calculate_shipping"):
    with subprocess.Popen(
        [start, "hug", *command, "--no-open", target],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    ) as server:
        try:
            url = server.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:")
            context = browser.new_context()
            try:
                page = context.new_page()
                page.set_default_timeout(10000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if urlsplit(route.request.url).netloc == urlsplit(url).netloc
                        else route.abort()
                    ),
                )
                page.goto(url)
                yield page
            finally:
                context.close()
        finally:
            if server.poll() is None:
                server.send_signal(signal.SIGINT)
            server.wait(timeout=8)


def enter(page, label, value):
    field = page.get_by_role("textbox", name=label, exact=True)
    field.click()
    page.wait_for_timeout(250)
    page.keyboard.press("Control+a")
    page.keyboard.type(value, delay=50)
    page.wait_for_timeout(200)


def trial(browser, start, root):
    source = root / "file.py"
    source.write_text(SOURCE)
    with launch(browser, start, root, "design", "--web", "--flutter") as editor:
        enter(editor, "Button caption", "Estimate cost")
        enter(editor, "Label for weight", "Weight (kg)")
        editor.get_by_role("button", name="Review changes").click()
        save = editor.get_by_role("button", name="Save changes")
        save.wait_for()
        assert not (root / "file.hug.toml").exists()
        save.click()
        editor.wait_for_timeout(600)
        settings = (root / "file.hug.toml").read_text()
        assert "Weight (kg)" in settings and "Estimate cost" in settings
    assert source.read_text() == SOURCE and not (root / "imported").exists()
    with launch(browser, start, root, "web", "--flutter") as app:
        enter(app, "Weight (kg) (required)", "10")
        assert (root / "imported").exists() and not (root / "called").exists()
        app.get_by_role("button", name="Estimate cost").click()
        app.wait_for_timeout(600)
        visible = app.locator("body").aria_snapshot()
        assert "12.5" in visible
        assert "embrace simplicity" not in visible.lower()
        assert "hug studio" not in visible.lower()
        assert (root / "called").exists()
    with launch(browser, start, root, "web") as html:
        html.get_by_label("Weight (kg)", exact=False).first.fill("10")
        html.get_by_role("button", name="Estimate cost").click()
        html.get_by_text("12.5", exact=True).first.wait_for()
        assert "embrace simplicity" not in html.locator("body").inner_text().lower()
        assert "artwork/hug-3/" not in html.content()
    assert source.read_text() == SOURCE
    print(
        "Reviewed Flutter edit reused independently by Flutter and HTML. Source untouched."
    )


def greeting(browser, start, root):
    source = root / "file.py"
    original = (
        'from pathlib import Path\nPath("imported").touch()\n'
        "def greeting(name):\n"
        '    return f"Hello {name}"\n'
    )
    source.write_text(original)
    with launch(
        browser, start, root, "design", "--web", "--flutter", target="greeting"
    ) as editor:
        enter(editor, "Label for name", "Your name")
        editor.get_by_role("button", name="Review changes").click()
        editor.get_by_role("button", name="Save changes").click()
        editor.wait_for_timeout(600)
        assert "Your name" in (root / "file.hug.toml").read_text()
    assert not (root / "imported").exists()
    with launch(browser, start, root, "web", "--flutter", target="greeting") as app:
        enter(app, "Your name (required)", "007")
        app.get_by_role("button", name="Greeting").click()
        app.wait_for_timeout(600)
        assert "Hello 007" in app.locator("body").aria_snapshot()
    assert source.read_text() == original
    print("Untyped greeting reopened with its label and preserved 007.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            trial(browser, args.launcher.absolute(), Path(scratch))
            with tempfile.TemporaryDirectory() as fresh:
                greeting(browser, args.launcher.absolute(), Path(fresh))
        finally:
            browser.close()


if __name__ == "__main__":
    main()

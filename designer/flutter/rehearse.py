"""From an empty folder to a reviewed Python stub and an independent Flutter app."""

import argparse
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


@contextmanager
def visit(browser, root, command):
    with subprocess.Popen(
        command, cwd=root, stdout=subprocess.PIPE, text=True
    ) as server:
        try:
            url = server.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:")
            page = browser.new_page(viewport={"width": 1100, "height": 860})
            page.set_default_timeout(9000)
            blocked = []

            def only_local(route):
                if urlsplit(route.request.url).netloc == urlsplit(url).netloc:
                    route.continue_()
                else:
                    blocked.append(route.request.resource_type)
                    route.abort()

            page.route("**/*", only_local)
            page.goto(url)
            yield page
            page.close()
            assert not blocked, blocked
        finally:
            if server.poll() is None:
                server.send_signal(signal.SIGINT)
            server.wait(timeout=8)


def button(page, name):
    return page.get_by_role(
        "button", name=name, exact=name not in {"Undo", "Refresh from disk"}
    )


def enter(page, name, text):
    entry = page.get_by_role("textbox", name=name, exact=False)
    entry.click()
    # Wait for Flutter to attach the engine's text editing element.
    expect(entry).to_be_focused()
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
    )
    page.keyboard.press("Control+a")
    page.keyboard.type(text, delay=40)
    expect(entry).to_have_value(text)


def trial(browser, root, editor, app):
    source = root / "actions.py"
    settings = root / "actions.hug.toml"
    with visit(browser, root, editor) as page:
        button(page, "New function").click()
        enter(page, "Function name", "shout")
        enter(page, "Input 1 name", "words")
        button(page, "Review Python").click()
        approve = page.get_by_role("checkbox", name="I reviewed", exact=False)
        approve.wait_for()
        assert "raise NotImplementedError" in page.locator("body").aria_snapshot()
        assert not list(root.iterdir())
        expect(button(page, "Save function")).to_be_disabled()
        approve.click()
        button(page, "Save function").click()
        button(page, "Open form").wait_for()
        assert "Open actions.py at line 5" in page.locator("body").aria_snapshot()
        button(page, "Open form").click()
        expect(button(page, "Shout")).to_be_disabled()
        assert (
            source.read_text()
            == "def shout(\n    *,\n    words: str,\n):\n    raise NotImplementedError\n"
        )
        # Implement only our own freshly reviewed placeholder. Discovery must
        # never evaluate even a top-level statement in this file.
        implementation = (
            'from pathlib import Path\nPath("imported").touch()\n\n'
            + source.read_text().replace(
                "raise NotImplementedError",
                'Path("called").touch()\n    return words.upper()',
            )
        )
        source.write_text(implementation)
        with page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and response.request.post_data_json.get("op") == "open"
            )
        ):
            button(page, "Refresh from disk").click()
        expect(button(page, "Refresh from disk")).to_be_enabled()
        enter(page, "Button caption", "Uppercase")
        button(page, "Review changes").click()
        button(page, "Save changes").wait_for()
        assert not settings.exists()
        button(page, "Save changes").click()
        expect(button(page, "Undo")).to_be_enabled()
        assert 'button = "Uppercase"' in settings.read_text()
        button(page, "Undo").click()
        button(page, "Review changes").click()
        button(page, "Save changes").wait_for()
        current = "# outside edit\n" + settings.read_text()
        settings.write_text(current)
        button(page, "Save changes").click()
        expect(button(page, "Review changes")).to_be_enabled()
        assert settings.read_text() == current
    assert set(root.iterdir()) == {source, settings}
    with visit(browser, root, app) as page:
        enter(page, "Words (required)", "hello")
        assert (root / "imported").exists()
        assert not (root / "called").exists()
        button(page, "Uppercase").click()
        expect(page.get_by_text("HELLO", exact=False)).to_be_visible()
        assert (root / "called").exists()
    assert source.read_text() == implementation
    assert settings.read_text() == current
    print(
        "Verified blank project, reviewed stub, refresh, conflict and standalone result."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    start = args.launcher.resolve()
    editor = [start, "hug", "design", "--web", "--flutter", "--no-open", "."]
    app = [start, "hug", "web", "--flutter", "--no-open", "."]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            trial(browser, Path(tmp), editor, app)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

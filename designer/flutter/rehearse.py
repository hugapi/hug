"""From an empty folder to a reviewed Python stub and an independent Flutter app."""

import argparse
import re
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


def focus(page, target, *, reverse=False):
    for _ in range(85):
        if target.and_(page.locator(":focus")).count():
            return
        page.keyboard.press("Shift+Tab" if reverse else "Tab")
        page.evaluate(
            "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
        )
    raise AssertionError(f"Could not Tab to {target}")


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
        expect(page.locator('link[rel="icon"]')).to_have_attribute(
            "href", "assets/icon.png"
        )
        for name in ("icon.png", "logo.png"):
            response = page.request.get(page.url.split("#")[0] + "assets/" + name)
            assert response.headers["content-type"] == "image/png"
            assert (
                response.body()
                == (
                    Path(__file__).resolve().parents[1] / "hug_studio" / name
                ).read_bytes()
            )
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
        expect(
            page.locator("flt-semantics").get_by_text("HELLO", exact=True)
        ).to_be_visible()
        assert (root / "called").exists()
    assert source.read_text() == implementation
    assert settings.read_text() == current
    print(
        "Verified blank project, reviewed stub, refresh, conflict and standalone result."
    )


def greeting(browser, root, launcher):
    """Only an explicitly chosen, ordinary parameter receives raw text."""
    source = root / "file.py"
    original = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def greeting(name):
    return f"Hello {name}!"
"""
    source.write_bytes(original)
    with visit(
        browser,
        root,
        [launcher, "hug", "design", "--web", "--no-open", "greeting"],
    ) as page:
        expect(page.get_by_role("textbox", name="Name (required)")).to_be_disabled()
        expect(page.get_by_text("raw text", exact=False)).to_be_visible()
        enter(page, "Label for name", "Who")
        button(page, "Review changes").click()
        button(page, "Save changes").click()
        expect(button(page, "Undo")).to_be_enabled()
    assert source.read_bytes() == original and not (root / "imported").exists()
    assert (
        source.with_suffix(".hug.toml").read_text()
        == '[greeting.fields.name]\nlabel = "Who"\n'
    )
    with visit(
        browser, root, [launcher, "hug", "web", "--flutter", "--no-open", "greeting"]
    ) as page:
        enter(page, "Who (required)", "007")
        button(page, "Greeting").click()
        expect(
            page.locator("flt-semantics").get_by_text("Hello 007!", exact=True)
        ).to_be_visible()
    print("Verified named raw text, reviewed label, and leading zeroes.")


def managed(browser, root, launcher):
    """Cancel before import. Then authorize one launch and stop it."""
    app = root / "app.py"
    original = (
        b'from pathlib import Path\nPath("opened").touch()\n'
        b"def double(x: int) -> int:\n    return 2 * x\n"
    )
    app.write_bytes(original)
    with visit(
        browser,
        root,
        [launcher, "hug", "design", "--web", "--no-open", "app.py:double"],
    ) as page:
        for accept in (False, True):
            button(page, "Run app").click()
            button(page, "Browser").click()
            button(page, "Trust and run").wait_for()
            assert not (root / "opened").exists()
            if not accept:
                button(page, "Cancel").click()
                continue
            button(page, "Trust and run").click()
            button(page, "Stop app").wait_for()
            assert (root / "opened").is_file()
            button(page, "Stop app").click()
            button(page, "Browser").wait_for()
        assert app.read_bytes() == original
    print("Verified cancellation before import, reviewed browser launch and stop.")


def example(browser, root, launcher):
    """Distinguish the author's expectation from the explicitly disclosed result."""
    source = root / "file.py"
    source.write_text(
        'from pathlib import Path\nimport hug\nPath("opened").touch()\n'
        '@hug.example(weight=10).named("Parcel").returns(12.5)\n'
        "def shipping(weight: float) -> float:\n    return 1.25 * weight\n"
    )
    before = source.read_bytes()
    with visit(
        browser,
        root,
        [launcher, "hug", "design", "--web", "--no-open", "file.py:shipping"],
    ) as page:
        button(page, "Examples").click()
        button(page, "Load").click()
        expect(page.get_by_text("Expected · simulated", exact=False)).to_be_attached()
        button(page, "Review test").click()
        button(page, "Cancel").click()
        assert not (root / "opened").exists()
        button(page, "Review test").click()
        page.get_by_role("checkbox", name="Show the permitted actual result").click()
        button(page, "Trust and test once").click()
        expect(page.get_by_text("Passed · Actual", exact=False).first).to_be_attached()
        assert "12.5" in page.locator("body").aria_snapshot()
    assert source.read_bytes() == before
    print("Verified inert example loading, test review and disclosed result.")


def board(browser, root, launcher, app_launcher):
    """Create a real linked page, refuse a conflict, reverse a change and run it independently."""
    actions = root / "posts.py"
    app = root / "app.py"
    marker = root / "imported"
    source = Path(__file__).resolve().parents[2] / "examples/board/board.py"
    actions.write_bytes(
        b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
        + source.read_bytes().split(b"@hug.page")[0]
    )

    def host(browser, studio=True):
        return visit(
            browser,
            root,
            [launcher, "hug", "design", "--web", "--no-open", "."]
            if studio
            else [app_launcher, "hug", "web", "--flutter", "--no-open", "app.py"],
        )

    def click(name, role="button"):
        p.get_by_role(role, name=name, exact=True).click()

    def choose(name, role="button"):
        p.get_by_role(role, name=name).first.dispatch_event("click")

    def edit(name, value):
        el = p.get_by_role("textbox", name=name).first
        expect(el).to_be_enabled()
        el.dispatch_event("click")
        expect(el).to_be_focused()
        p.evaluate(
            "()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))"
        )
        p.keyboard.press("Control+a")
        p.keyboard.type(value, delay=35)
        expect(el).to_have_value(value)

    with host(browser) as p:
        # The default canvas contains both inferred actions in one preview.
        for action in ("Create Post", "Recent Posts"):
            preview = button(p, f"Select {action}")
            expect(preview).to_have_count(1)
            expect(
                preview.get_by_role("button", name=action, exact=True)
            ).to_be_disabled()
        assert set(root.iterdir()) == {actions}
        click("Close canvas")
        click("New page")
        edit("Page heading", "Community board")

        def pick(field, option):
            choose(field)
            item = p.get_by_role("menuitem", name=option, exact=True)
            expect(item).to_be_attached()
            item.dispatch_event("click")

        def check(label):
            el = p.get_by_role("checkbox", name=label, exact=True)
            expect(el).to_be_attached()
            el.dispatch_event("click")
            expect(el).to_be_checked()

        pick("Form action", "create_post · posts.py")
        edit("Button caption", "Post")
        check("Clear text")
        pick("Focus after success", "text")
        pick("Table reader", "recent_posts · posts.py")
        check("created")
        check("text")
        check("Refresh table after success")
        pick("Table reader", "recent_posts · posts.py")
        pick("Form action", "create_post · posts.py")
        click("Review Python")
        expect(p.get_by_role("button", name="Save changes")).to_be_disabled()
        snap = p.locator("body").aria_snapshot()
        assert "from posts import create_post, recent_posts" in snap
        assert "refresh_on=create_post_form.success" in snap
        assert "clear_on_success" in snap
        assert "No access provider" in snap
        assert not marker.exists() and not app.exists()
        choose("Preview home")
        expect(p.get_by_role("button", name="Post", exact=True)).to_be_disabled()
        expect(
            p.get_by_text("Public columns · created, text", exact=False)
        ).to_be_attached()
        assert "Public columns · created, text" in p.locator("body").aria_snapshot()
        check("I reviewed the Python, access and effects.")
        click("Save changes")
        expect(p.get_by_role("button", name="Undo", exact=True)).to_be_attached()
        assert app.exists() and not marker.exists()
        original = app.read_text()
        assert 'clear_on_success=["text"]' in original
        assert 'columns=["created", "text"]' in original
        assert "refresh_on=create_post_form.success" in original
        p.set_viewport_size({"width": 375, "height": 850})
        click("Edit text")
        expect(p.get_by_role("heading", name="Edit text")).to_be_attached()
        edit("Text", "Community notices")
        click("Review Python")
        check("I reviewed the Python, access and effects.")
        # Hand edits should survive both a rejected approval and reviewed undo.
        changed = (
            ("# Edited in Python\n" + original)
            .replace('"Community board"', "(('Community board'))")
            .replace("\n", "\r\n")
            .encode()
        )
        assert changed.count(b"'Community board'") == 1
        app.write_bytes(changed)
        click("Save changes")
        expect(
            p.get_by_text("The source or settings changed", exact=False).first
        ).to_be_attached()
        assert app.read_bytes() == changed
        click("Reload from disk")
        click("Discard")
        click("Edit text")
        edit("Text", "Community notices")
        click("Review Python")
        check("I reviewed the Python, access and effects.")
        click("Save changes")
        expect(p.get_by_role("button", name="Undo", exact=True)).to_be_attached()
        assert app.read_bytes() == changed.replace(
            b"'Community board'", b'"Community notices"'
        )
        click("Undo")
        check("I reviewed the Python, access and effects.")
        click("Save changes")
        expect(p.get_by_role("button", name="Redo", exact=True)).to_be_attached()
        assert app.read_bytes() == changed
        assert not marker.exists()
    assert not marker.exists()
    assert sorted(f.name for f in root.iterdir()) == ["app.py", "posts.py"]
    before = {f.name: f.read_bytes() for f in root.glob("*.py")}
    assert before["app.py"].startswith(b"# Edited in Python")
    message = "Bring extra chair"
    with host(browser, False) as p:
        expect(p.get_by_role("textbox", name="Text").first).to_be_attached()
        assert marker.exists()
        edit("Text", message)
        click("Post")
        expect(p.get_by_role("textbox", name="Text").first).to_have_value(message)
        edit("Email", "marin@example.test")
        click("Post")
        expect(p.get_by_role("group", name=re.compile(".*" + message))).to_be_attached()
        expect(p.get_by_role("textbox", name="Text")).to_be_focused()
        expect(p.get_by_role("textbox", name="Text")).to_have_value("")
    with host(browser, False) as p:
        expect(p.get_by_role("group", name=re.compile(".*" + message))).to_be_attached()
        assert "marin@example.test" not in p.locator("body").aria_snapshot()
    assert before == {f.name: f.read_bytes() for f in root.glob("*.py")}
    print(
        "Verified linked board, conflict, undo, validation, refresh and independent restart."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument(
        "--app-launcher",
        type=Path,
        help="Also rehearse the board using a separate app-only environment.",
    )
    args = parser.parse_args()
    start = args.launcher.resolve()
    editor = [start, "hug", "design", "--web", "--no-open", "."]
    app = [start, "hug", "web", "--flutter", "--no-open", "."]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            if args.app_launcher:
                with tempfile.TemporaryDirectory() as project:
                    board(browser, Path(project), start, args.app_launcher.resolve())
            trial(browser, Path(tmp), editor, app)
            with tempfile.TemporaryDirectory() as empty:
                greeting(browser, Path(empty), start)
            with tempfile.TemporaryDirectory() as isolated:
                managed(browser, Path(isolated), start)
            with tempfile.TemporaryDirectory() as cases:
                example(browser, Path(cases), start)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

"""Edit the fictional team page in installed Flutter studio, then run without studio."""

import argparse
import ast
import json
import os
import re
import runpy
import secrets
import select
import signal
import subprocess
import tempfile
import traceback
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TEAM = runpy.run_path(str(ROOT / "flutter/test_workshop_team_live.py"))
click = TEAM["click"]
SOURCE = ROOT / "examples/workshop_team/app.py"
COLUMNS = [
    "entry",
    "revision",
    "project",
    "task",
    "status",
    "completed",
    "started",
    "started_by",
    "edited_by",
    "note",
]


def command(env, root, *args, **variables):
    return {
        "args": [env / "bin/hug", *args],
        "cwd": root,
        "env": {
            **{
                k: os.environ[k]
                for k in ("HOME", "PATH", "LANG", "TMPDIR")
                if k in os.environ
            },
            "HUG_PYTHON": str(env / "bin/python"),
            **variables,
        },
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
    }


@contextmanager
def serve(cmd):
    with subprocess.Popen(**cmd) as process:
        try:
            if not select.select([process.stdout], [], [], 15)[0]:
                raise TimeoutError
            url = process.stdout.readline().strip()
            address = urlsplit(url)
            assert (
                address.hostname == "127.0.0.1"
                and address.scheme == "http"
                and address.fragment
            )
            yield url
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise


def go(page, url):
    blocked = []

    def local(route):
        if route.request.url.startswith(url.partition("#")[0]):
            return route.continue_()
        blocked.append(route.request.method)
        return route.abort()

    page.route("**/*", local)
    page.goto(url)
    return blocked


@contextmanager
def studio(browser, editor, root):
    with serve(
        command(editor, root, "design", "--web", "--no-open", "app.py:workshop")
    ) as url:
        page = browser.new_page(
            service_workers="block", viewport={"width": 1500, "height": 2200}
        )
        page.set_default_timeout(9000)
        blocked = go(page, url)
        yield page
        page.close()
        assert not blocked


def exchange(page, operation):
    return page.expect_response(
        lambda r: (
            r.request.method == "POST"
            and r.request.post_data_json.get("op") == operation
        )
    )


def ask(page, source):
    click(page, "Run app")
    with exchange(page, "runreview") as pending:
        click(page, "Browser")
    info = pending.value.json()["result"]
    assert info["route"] == "/" and info["name"] == "workshop"
    assert info["kind"] == "flutter_web" and info["sign_in"]
    expect(page.get_by_role("button", name="Trust and run")).to_be_enabled()
    assert set(source.parent.iterdir()) == {source}


def managed(browser, editor, root, saved):
    # This sibling copy gets its own empty database. Never supply the
    # standalone app's member codes to the editor or its managed child.
    root.mkdir()
    source = root / "app.py"
    source.write_bytes(saved)
    layout = root / "hug.layout.toml"
    for path, change in (
        (source, saved + b"\n# External change\n"),
        (
            layout,
            b'[appearance."app.py:workshop"]\nversion = 1\nrules = { shared = { spacing = 6 } }\n',
        ),
    ):
        with studio(browser, editor, root) as page:
            ask(page, source)
            click(page, "Cancel")
            ask(page, source)
            path.write_bytes(change)
            with exchange(page, "run") as stale:
                click(page, "Trust and run")
            assert "result" not in stale.value.json()
            assert set(root.iterdir()) == {source, path}
        if path == layout:
            layout.unlink()
        else:
            source.write_bytes(saved)
        print(
            f"Studio refused stale managed Run after {path.name} changed.", flush=True
        )

    with studio(browser, editor, root) as page:
        ask(page, source)
        with exchange(page, "run") as approved:
            click(page, "Trust and run")
        active = approved.value.json()["result"]
        assert active["running"] and active["kind"] == "flutter_web"
        address = active["url"]
        assert urlsplit(address).hostname == "127.0.0.1"
        child = browser.new_page(service_workers="block")
        blocked = go(child, address)
        expect(child.get_by_role("button", name="Sign in")).to_be_enabled(timeout=9000)
        expect(child.get_by_role("heading", name="Team workshop")).to_have_count(0)
        child.close()
        assert not blocked
        click(page, "Stop app")
        expect(page.get_by_role("button", name="Browser", exact=True)).to_be_enabled()
        assert source.read_bytes() == saved
    print("Fresh studio review launched the protected page and stopped it.", flush=True)


def save_columns(browser, editor, source):
    before = source.read_bytes()
    root = source.parent

    def pristine():
        assert set(root.iterdir()) == {source} and source.read_bytes() == before

    with studio(browser, editor, root) as page:
        click(page, "Table settings")
        click(page, "Move completed up")
        TEAM["type_in"](page, "Rows per page", "4")
        pristine()

        with exchange(page, "manage") as review:
            click(page, "Review Python")
        plan = review.value.request.post_data_json
        assert plan["operation"]["kind"] == "set_table_options"
        assert plan["operation"]["columns"] == COLUMNS
        assert plan["operation"]["page_size"] == 4
        result = review.value.json()["result"]
        assert result["actor"]["name"] == "identify" and "completed" in result["diff"]
        pristine()
        expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
        page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
        with exchange(page, "manage") as saved:
            click(page, "Save changes")
        assert saved.value.request.post_data_json == {
            **plan,
            "mode": "save",
            "digest": result["digest"],
            "acknowledged": True,
        }
        expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    expected = ast.parse(before)
    (table,) = (
        call
        for call in ast.walk(expected)
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "hug.table"
    )
    for arg in table.keywords:
        if arg.arg == "columns":
            arg.value = ast.parse(repr(COLUMNS), mode="eval").body
        if arg.arg == "page_size":
            arg.value = ast.Constant(4)
    assert ast.dump(expected) == ast.dump(ast.parse(source.read_bytes()))
    assert set(root.iterdir()) == {source}
    print(
        "Reviewed actor and reordering in installed studio. Only column order and page size changed.",
        flush=True,
    )


def revision(app, root):
    result = subprocess.run(
        **command(app, root, "library", "app", "--project", "--root", ".", "--json"),
        timeout=8,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["module_capability"] == "page"
    return data["module_review"]


def reopened(browser, url, code):
    page = browser.new_page(
        service_workers="block", viewport={"width": 390, "height": 844}
    )
    blocked = go(page, url)
    expect(page.locator("input[type=password]")).to_be_focused()
    TEAM["frames"](page)
    page.keyboard.type(code, delay=25)
    with page.expect_response(
        lambda r: (
            r.request.method == "POST"
            and r.request.post_data_json["action"] == "sign_in"
        )
    ) as login:
        click(page, "Sign in")
    table = login.value.json()["root"]["children"][4]
    assert table["columns"] == [field.replace("_", " ").title() for field in COLUMNS]
    saved = re.compile(
        r"Recent .*Entry 2 Revision 3 .*Status Done Completed .*Started .*Started By Jo Edited By Jo Note Complete$"
    )
    expect(page.get_by_role("group", name=saved)).to_be_attached()
    click(page, "Sign out")
    expect(
        page.locator("flt-semantics").get_by_text("Signed out.", exact=False)
    ).to_be_attached()
    page.close()
    assert not blocked


def grow_workshop(app, root):
    """Build in one empty folder using the shipped definitions verbatim."""
    assert not list(root.iterdir())
    source = root / "app.py"

    def run(*args):
        return subprocess.run(
            **command(app, root, *args), check=True, timeout=10
        ).stdout

    source.write_text("def create_project(title: str):\n    return title\n")
    assert "Desk" in run("run", "create_project", "Desk")
    template = SOURCE.read_text()
    imports = template[: template.index("def identify(")]
    project = template[template.index("@dataclass") : template.index("db = ")]
    source.write_text(
        imports
        + project
        + """_projects = []

def create_project(project: Project):
    _projects.append(project)

def recent() -> list[Project]:
    return _projects
"""
    )
    run("check", "--strict", "app.py")
    run(
        "run", "create_project", "--project.title", "Desk", "--project.created-by", "Jo"
    )
    # Replace the list with linked collections, add writes, then protect the
    # page before its first launch.
    for boundary in ("def create_project(", "@hug.page(", None):
        source.write_text(
            template[: template.index(boundary)] if boundary else template
        )
        run("check", "app.py")
    assert source.read_bytes() == SOURCE.read_bytes()
    assert set(root.iterdir()) == {source}
    print(
        "Blank folder to plain function, record list, linked storage, rules and protected page."
    )
    return source


def trial(browser, editor, app, root):
    source = grow_workshop(app, root)
    old = revision(app, root)
    save_columns(browser, editor, source)
    approved = revision(app, root)
    assert old != approved

    def request(review, **kw):
        return command(
            app,
            root,
            "web",
            "--no-open",
            "--project-review",
            review,
            "--page",
            "/",
            "--sign-in",
            "app.py",
            **kw,
        )

    def stale(review):
        run = subprocess.run(**request(review), timeout=8, check=False)
        assert run.returncode == 2 and not run.stdout and "changed" in run.stderr
        assert set(root.iterdir()) == {source}

    stale(old)
    saved = source.read_bytes()
    source.write_bytes(
        saved.replace(
            b"def identify(request) -> str:",
            b"def identify(request) -> str:\n    raise PermissionError",
        )
    )
    assert revision(app, root) != approved
    stale(approved)
    source.write_bytes(saved)
    assert revision(app, root) == approved
    print(
        "Refused both pre-edit approval and stale provider approval before opening storage.",
        flush=True,
    )
    codes = {name: secrets.token_hex(16) for name in ("Jo", "Kim")}
    login = {f"WORKSHOP_{name.upper()}": code for name, code in codes.items()}
    with serve(request(approved, **login)) as url:
        TEAM["exercise"](browser, url, root, codes)
    with serve(request(approved, **login)) as url:
        reopened(browser, url, codes["Jo"])
    assert source.read_bytes() == saved
    print(
        "Standalone signed-in workshop passed concurrent correction, revocation and reconnect.",
        flush=True,
    )
    managed(browser, editor, root / "reopened", saved)
    choices = b'Literal["Cut", "Sand", "Paint"]'
    assert saved.count(choices) == 1
    source.write_bytes(
        saved.replace(choices, b'Literal["Cut", "Sand", "Paint", "Polish"]')
    )
    revised = revision(app, root)
    assert revised != approved
    with serve(request(revised, **login)) as url:
        reopened(browser, url, codes["Jo"])
    print("Added Polish and reopened the corrected row at revision 3.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", type=Path, required=True)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--chromium", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions.")
    try:
        with (
            tempfile.TemporaryDirectory() as temp,
            sync_playwright() as driver,
            driver.chromium.launch(executable_path=args.chromium) as browser,
        ):
            trial(browser, args.editor.resolve(), args.app.resolve(), Path(temp))
    except Exception as exc:  # noqa: BLE001 - keep credentials out of diagnostics
        frames = traceback.extract_tb(exc.__traceback__)
        trace = " > ".join(f"{Path(f.filename).name}:{f.lineno}" for f in frames)
        raise SystemExit(f"Workshop failed ({type(exc).__name__}) at {trace}") from None

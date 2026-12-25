"""Scripted local parity rehearsal. Use only a trusted local wheel directory."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from contextlib import ExitStack
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "acceptance"))
from test_board_watch import DRAFT, EMAIL, ENTRY, POSTS, RETRY, author_board
from test_runtime import server

# Standard WSGI adapter for a dynamically allocated local port, outside the app.
WSGI = """
import os
from wsgiref.simple_server import WSGIRequestHandler, make_server
from django.core.wsgi import get_wsgi_application
os.environ["DJANGO_SETTINGS_MODULE"] = "settings"
class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass
with make_server("127.0.0.1", 0, get_wsgi_application(), handler_class=Quiet) as local:
    print(f"http://127.0.0.1:{local.server_port}/", flush=True)
    local.serve_forever()
"""
ARMS = {
    "hug": ("hug",),
    "designer": ("hug", "hug_designer"),
    "django": ("django", "asgiref", "sqlparse"),
}
DJANGO = HERE / "django_board"
DJANGO_FILES = (
    "manage.py",
    "settings.py",
    "posts/__init__.py",
    "posts/models.py",
    "posts/forms.py",
    "posts/views.py",
    "posts/templates/index.html",
    "posts/templates/rows.html",
    "posts/management/__init__.py",
    "posts/management/commands/__init__.py",
    "posts/management/commands/recent_posts.py",
)


def require(value, problem):
    if not value:
        raise ValueError(problem)


def call(directory, *args):
    env = os.environ.copy()
    if Path(args[0]).name == "hug":
        env["HUG_PYTHON"] = str(Path(args[0]).with_name("python"))
    return subprocess.run(
        args,
        cwd=directory,
        env=env,
        check=True,
        text=True,
        capture_output=True,
        timeout=60,
    ).stdout


def install(directory, arm, wheels, result):
    start = perf_counter()
    call(directory, sys.executable, "-I", "-m", "venv", "env")
    python = directory / "env/bin/python"
    ready = perf_counter()
    call(
        directory,
        python,
        "-I",
        "-m",
        "pip",
        "install",
        "--no-index",
        "--no-cache-dir",
        "--disable-pip-version-check",
        *(wheels[name] for name in ARMS[arm]),
    )
    call(directory, python, "-I", "-m", "pip", "check")
    result.update(venv_s=ready - start, install_s=perf_counter() - ready)
    return python


def files(django):
    if django:
        return {k: (DJANGO / k).read_bytes() for k in DJANGO_FILES}
    return {"posts.py": POSTS, "app.py": ENTRY}


def assemble(root, python, arm, browser, result):
    source = files(arm == "django")
    start = perf_counter()
    for name, data in source.items():
        if arm == "designer" and name == "app.py":
            author_board(root, browser, python.with_name("hug"), python)
        else:
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
    written = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file()
    }
    require(source == written, "Unexpected application source after assembly.")
    prepared = perf_counter()
    if arm == "django":
        call(root, python, "-BE", "manage.py", "migrate", "--run-syncdb", "--noinput")
    schema = perf_counter() - prepared if arm == "django" else 0
    lines = Counter()
    for name, text in source.items():
        key = "config" if name == "settings.py" else Path(name).suffix
        lines[key] += sum(bool(line.strip()) for line in text.splitlines())
    result.update(
        assembly_s=prepared - start,
        schema_s=schema,
        files=len(source),
        nonblank=lines,
    )


def serve(root, python, django):
    if django:
        return server(root, python, "-BE", "-c", WSGI)
    return server(root, python.with_name("hug"), "dev", "app.py", python=python)


def read(root, python, django, *args):
    command = (
        [python, "-BE", "manage.py"] if django else [python.with_name("hug"), "run"]
    )
    raw = call(root, *command, "recent_posts", *args)
    require(EMAIL not in raw, "Private email in reader output.")
    result = json.loads(raw)
    for row in result["items"]:
        require(
            set(row) == {"text", "created"} and "+00:00" in row["created"],
            "Reader projection.",
        )
    return result


def visit(stack, browser, url, scripts=True):
    p = stack.enter_context(browser.new_page(java_script_enabled=scripts))
    p.set_default_timeout(6000)
    require(p.goto(url.geturl()).status == 200, "Page unavailable.")
    return p


def submit(p, text, status=303, caption="Share a post"):
    p.get_by_label("Text").fill(text)
    with p.expect_response(lambda r: r.request.method == "POST") as sent:
        p.get_by_role("button", name=caption, exact=True).press("Enter")
    require(sent.value.status == status, "Submission status.")


def validate(p, scripts):
    expect(p.locator('[aria-invalid="true"]')).to_have_count(0)
    email, text = p.get_by_label("Email"), p.get_by_label("Text")
    email.fill("invalid")
    text.fill("   ")
    if scripts:
        for field in (email, text):
            expect(field).to_have_attribute("aria-invalid", "true")
    submit(p, "   ", 400)
    summary = p.get_by_role("region", name="Check your submission")
    expect(summary.get_by_role("link")).to_have_count(2)
    expect(summary).to_be_focused()
    expect(email).to_have_value("invalid")
    expect(text).to_have_value("   ")


def params(p):
    return p.locator('form input[type="hidden"]').evaluate_all(
        "fields => Object.fromEntries(fields.map(f => [f.name, f.value]))"
    )


def first(root, python, django, writer, reader, result, start):
    with ExitStack() as stack:
        url = stack.enter_context(serve(root, python, django))
        p = visit(stack, writer, url)
        expect(p.get_by_label("Email")).to_be_editable()
        expect(p.get_by_label("Text")).to_be_editable()
        result["interface_s"] = perf_counter() - start
        bad = {k: ("wrong" if "csrf" in k else v) for k, v in params(p).items()}
        response = p.request.post(
            url.geturl(), form=bad | {"email": EMAIL, "text": "denied"}
        )
        require(response.status == 403, "Missing rejection of invalid CSRF token.")
        validate(p, True)
        validate(visit(stack, reader, url, False), False)
        require(not read(root, python, django)["items"], "A denied post was stored.")
        p.get_by_label("Email").fill(EMAIL)
        submit(p, "First note")
        expect(p.locator("tbody")).to_contain_text("First note")
        expect(p.get_by_label("Email")).to_have_value(EMAIL)
        expect(p.get_by_label("Text")).to_have_value("")
        expect(p.get_by_label("Text")).to_be_focused()
        expect(p.locator('[aria-invalid="true"]')).to_have_count(0)
        expect(p.get_by_role("region", name="Check your submission")).to_have_count(0)
        require(
            EMAIL not in p.locator("tbody").inner_html(), "Private address in table."
        )
        p.reload()
        expect(p.locator("tbody tr")).to_have_count(1)


def check_pages(root, python, django, writer, reader, result, start):
    with ExitStack() as stack:
        url = stack.enter_context(serve(root, python, django))
        p = visit(stack, writer, url)
        expect(p.locator("tbody tr")).to_have_count(1)
        expect(p.locator("tbody")).to_contain_text("First note")
        require(EMAIL not in p.content(), "Private address after restart.")
        result["persistent_s"] = perf_counter() - start
        fields = params(p)
        for number in range(1, 21):
            data = fields | {"email": EMAIL, "text": f"Note {number}"}
            added = p.request.post(url.geturl(), form=data, max_redirects=0)
            require(added.status == 303, "Seed failed.")
        page1 = read(root, python, django)
        page2 = read(root, python, django, "--cursor", str(page1["next_cursor"]))
        names = [f"Note {n}" for n in range(20, 0, -1)]
        require([r["text"] for r in page1["items"]] == names, "Reader latest page.")
        require(
            [r["text"] for r in page2["items"]] == ["First note"], "Reader older page."
        )
        newest = visit(stack, reader, url)
        older = visit(stack, writer, url)
        plain = visit(stack, reader, url, False)
        expect(newest.locator("tbody td:last-child")).to_have_text(names)
        older.get_by_role("link", name="Older").press("Enter")
        expect(older.locator("tbody td:last-child")).to_have_text(["First note"])
        position = older.url
        for view in (newest, older, plain):
            view.get_by_label("Text").fill(DRAFT)
        p.get_by_label("Email").fill(EMAIL)

        def poll(response):
            headers = response.request.headers
            return "x-board" in headers or "x-hug-table" in headers

        before = perf_counter()
        with (
            newest.expect_response(poll, timeout=45000) as latest,
            older.expect_response(poll, timeout=45000) as history,
        ):
            submit(p, "Incoming note")
            expect(p.locator("tbody")).to_contain_text("Incoming note")
            with plain.context.expect_page() as extra:
                plain.get_by_role("link", name="Check updates in a new tab").press(
                    "Enter"
                )
            expect(extra.value.locator("tbody")).to_contain_text("Incoming note")
            extra.value.close()
        result["watch_s"] = perf_counter() - before
        for response in (latest.value, history.value):
            require(
                response.status == 200
                and response.request.method == "GET"
                and EMAIL not in response.text()
                and "<form" not in response.text(),
                "Unexpected live response.",
            )
        expect(newest.locator("tbody td:last-child")).to_have_text(
            ["Incoming note", *names[:-1]]
        )
        expect(older.locator("tbody td:last-child")).to_have_text(["First note"])
        require(older.url == position, "Lost position.")
        for view in (newest, older, plain):
            require(EMAIL not in view.content(), "Email visible to reader.")
            expect(view.get_by_label("Text")).to_have_value(DRAFT)
            if view != plain:
                expect(view.get_by_label("Text")).to_be_focused()
        older.get_by_role("link", name="Newest").press("Enter")
        expect(older.locator("tbody")).to_contain_text("Incoming note")
        expect(older.get_by_label("Text")).to_have_value(DRAFT)


def retry(root, python, django, writer):
    # Inject only after the regular application passes, in the disposable trial.
    path = root / ("posts/models.py" if django else "posts.py")
    original = path.read_bytes()
    if django:
        before = b"    posts = Post.objects"
        require(original.count(before) == 1, "Unrecognized reference reader.")
        changed = original.replace(
            before,
            b"""    from pathlib import Path
    from django.db import DatabaseError
    flag = Path("fail-once")
    if flag.exists():
        flag.unlink()
        raise DatabaseError("observer-only failure")
    posts = Post.objects""",
        )
    else:
        require(original == POSTS, "Unexpected Hug reader.")
        changed = RETRY
    path.write_bytes(changed)
    with ExitStack() as stack:
        url = stack.enter_context(serve(root, python, django))
        p = visit(stack, writer, url)
        p.get_by_label("Email").fill(EMAIL)
        marker = root / "fail-once"
        marker.touch()
        writes = []
        p.on("request", lambda r: writes.append(1) if r.method == "POST" else None)
        submit(p, "Saved once")
        saved = p.locator('p[role="status"]' if django else "[data-success]")
        expect(saved).to_have_text("Saved.")
        expect(saved).to_be_visible()
        expect(p.get_by_role("link", name="Retry")).to_be_visible()
        require(
            not marker.exists() and "observer-only failure" not in p.content(),
            "Failure switch.",
        )
        p.get_by_label("Text").fill(DRAFT)
        p.get_by_role("link", name="Retry").press("Enter")
        expect(p.locator("tbody")).to_contain_text("Saved once")
        expect(p.get_by_label("Text")).to_have_value(DRAFT)
        items = read(root, python, django)["items"]
        require(
            writes == [1] and [r["text"] for r in items].count("Saved once") == 1,
            "Duplicate post.",
        )
    path.write_bytes(original)


def trial(directory, arm, wheels, writer, reader):
    result = {"arm": arm, "load_start": os.getloadavg()}
    python = install(directory, arm, wheels, result)
    django = arm == "django"
    root = directory / "project"
    root.mkdir()
    start = perf_counter()
    assemble(root, python, arm, writer, result)
    first(root, python, django, writer, reader, result, start)
    check_pages(root, python, django, writer, reader, result, start)
    retry(root, python, django, writer)
    result["elapsed_s"] = perf_counter() - start
    result["load_end"] = os.getloadavg()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("--arms", nargs="+", choices=tuple(ARMS), default=list(ARMS))
    parser.add_argument("--batches", type=int, default=1)
    args = parser.parse_args()
    if args.batches < 1 or len(set(args.arms)) != len(args.arms):
        parser.error("Choose distinct arms and at least one batch.")
    wheels = {}
    for arm in args.arms:
        for name in ARMS[arm]:
            (wheel,) = args.wheelhouse.resolve().glob(name + "-*.whl")
            wheels[name] = wheel
    with (
        sync_playwright() as pw,
        pw.chromium.launch() as writer,
        pw.chromium.launch() as reader,
    ):
        print(
            json.dumps(
                {
                    "python": platform.python_version(),
                    "system": platform.platform(),
                    "playwright": version("playwright"),
                    "chromium": writer.version,
                    "affinity": sorted(os.sched_getaffinity(0)),
                    "driver_sha256": hashlib.sha256(
                        Path(__file__).read_bytes()
                    ).hexdigest(),
                    "sources": {
                        key: hashlib.sha256(text).hexdigest()
                        for key, text in (files(True) | files(False)).items()
                    },
                    "wheels": {
                        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in wheels.values()
                    },
                }
            ),
            flush=True,
        )
        for i in range(args.batches):
            n = i % len(args.arms)
            order = args.arms[n:] + args.arms[:n]
            if (i // len(order)) % 2:
                order.reverse()
            for arm in order:
                with tempfile.TemporaryDirectory() as folder:
                    try:
                        data = trial(Path(folder), arm, wheels, writer, reader)
                    except (Error, AssertionError) as error:
                        # Browser traces can include private session URLs.
                        trace = [
                            f"{frame.name}:{frame.lineno}"
                            for frame in traceback.extract_tb(error.__traceback__)
                            if frame.filename == __file__
                        ]
                        raise SystemExit(
                            f"Trial {i + 1}, {arm}. {type(error).__name__} in {', '.join(trace)}"
                        ) from None
                    print(json.dumps({"batch": i + 1, **data}), flush=True)


if __name__ == "__main__":
    main()

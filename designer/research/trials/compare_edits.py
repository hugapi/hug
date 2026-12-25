"""Apply the ten study cards to three local, prewritten board references."""

import argparse
import difflib
import hashlib
import json
import os
import sys
import tempfile
import traceback
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

from playwright.sync_api import Error, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from equivalent import (
    ARMS,
    EMAIL,
    call,
    files,
    install,
    params,
    read,
    require,
    serve,
    server,
    submit,
    visit,
)
from test_board_maintenance import LAYOUT, STEPS, TABLE, Maintenance, edit

INDEX = "posts/templates/index.html"
ROWS = "posts/templates/rows.html"
INTERVAL = "  setInterval(() => refresh(location.href, false), 15000);\n"
# Each replacement must have exactly one preimage in the trusted reference.
DJANGO_STEPS = [
    ("posts/forms.py", ('"rows": 3', '"rows": 5')),
    ("posts/views.py", ("cursor, limit=20", "cursor, limit=10")),
    (INDEX, ("Neighborhood board", "Dispatches")),
    (INDEX, ("Share a post", "Share")),
    (
        ROWS,
        ("<th>Created</th><th>Text</th>", "<th>Text</th><th>Created</th>"),
        (
            "<td>{{ item.created }}</td><td>{{ item.text }}</td>",
            "<td>{{ item.text }}</td><td>{{ item.created }}</td>",
        ),
    ),
    (INDEX, ("30000", "15000")),
    (INDEX, ("  <form action", "  <p>Please use fictional data.</p>\n  <form action")),
    ("posts/forms.py", ('"rows": 5', '"rows": 7')),
    ("posts/management/commands/recent_posts.py", ("default=20", "default=5")),
    (INDEX, (INTERVAL, "")),
]


def write_files(root, data):
    for path, text in data.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode())


def checkpoint(directory, python, django, current, browser, step):
    """Check the same behavior, in a new worker with a new SQLite database."""
    write_files(directory, current)
    if django:
        call(
            directory,
            python,
            "-BE",
            "manage.py",
            "migrate",
            "--run-syncdb",
            "--noinput",
        )
    with ExitStack() as stack:
        url = stack.enter_context(serve(directory, python, django))
        seed = visit(stack, browser, url)
        valid = params(seed)
        for i in range(20):
            data = valid | {"email": EMAIL, "text": f"Note {i}"}
            require(
                seed.request.post(url.geturl(), form=data, max_redirects=0).status
                == 303,
                "Seed rejected.",
            )
        p = visit(stack, browser, url)
        require(EMAIL not in p.content(), "Private email exposed.")
        expect(p.locator("h1")).to_have_text(
            "Neighborhood board" if step == 2 else "Dispatches"
        )
        expect(p.locator("th")).to_have_text(
            ["Created", "Text"] if step == 2 else ["Text", "Created"]
        )
        text = p.get_by_label("Text")
        expect(text).to_have_attribute("rows", "7" if step == 10 else "5")
        interval = {2: 30, 5: 30, 6: 15, 10: None}[step]
        if django:
            code = p.content()
            if interval:
                require(
                    f"refresh(location.href, false), {interval}000)" in code,
                    "Wrong timer.",
                )
            else:
                require("setInterval(" not in code, "Polling still active.")
        else:
            seconds = p.locator("[data-hug-table]").get_attribute("data-seconds")
            require(
                seconds == (str(interval) if interval else None),
                "Wrong polling interval.",
            )
        if step == 10:
            require(
                p.content().index(LAYOUT[7]) < p.content().index("<form"),
                "Reminder location.",
            )
            peer = visit(stack, browser, url)
            peer.get_by_label("Text").fill("Draft")
        caption = "Share a post" if step == 2 else "Share"
        p.get_by_label("Email").fill("bad")
        submit(p, "   ", 400, caption)
        expect(
            p.get_by_role("region", name="Check your submission").get_by_role("link")
        ).to_have_count(2)
        p.get_by_label("Email").fill(EMAIL)
        message = "Newest <b>note</b>"
        submit(p, message, 303, caption)
        expect(p.locator("tbody")).to_contain_text(message)
        expect(p.locator("tbody b")).to_have_count(0)
        expect(p.get_by_label("Email")).to_have_value(EMAIL)
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(p.locator('[aria-invalid="true"]')).to_have_count(0)
        if step == 10:
            expect(peer.locator("tbody")).not_to_contain_text(message)
            peer.get_by_role("link", name="Refresh", exact=True).press("Enter")
            expect(peer.locator("tbody")).to_contain_text(message)
            expect(peer.get_by_label("Text")).to_have_value("Draft")
        sequence = [message, *(f"Note {i}" for i in range(19, -1, -1))]
        column = "last-child" if step == 2 else "first-child"
        for offset in (0, 10, 20):
            if offset:
                p.get_by_role("link", name="Older", exact=True).press("Enter")
            expect(p.locator("tbody td:" + column)).to_have_text(
                sequence[offset : offset + 10]
            )
            require(
                EMAIL not in p.locator("tbody").inner_html(), "Private email in table."
            )
        rows = read(directory, python, django)["items"]
        require(
            [x["text"] for x in rows] == sequence[: 5 if step == 10 else 20],
            "Reader order or limit.",
        )


def change_set(django, step):
    if django:
        return DJANGO_STEPS[step - 1]
    return ("posts.py" if step in (1, 8, 9) else "app.py", STEPS[step - 1])


def trial(arm, python, browser, root):
    django = arm == "django"
    original = {p: text.decode() for p, text in files(django).items()}
    current = original.copy()
    write_files(root, current)
    cumulative = 0
    records = []
    with ExitStack() as stack:
        page = None
        if arm == "designer":
            # Reuse the exact keyboard and review flows from the board acceptance test.
            workflows = Maintenance()
            url = stack.enter_context(
                server(
                    root,
                    python.with_name("hug"),
                    "design",
                    "app.py:home",
                    "--no-open",
                    python=python,
                )
            )
            page = visit(stack, browser, url)
            expect(page.locator("#function")).to_have_text("home")
        for step in range(1, 11):
            module, *changes = change_set(django, step)
            for old, new in changes:
                current[module] = edit(current[module], old, new)
            start = perf_counter()
            if page:
                if step in LAYOUT:
                    workflows.layout(page, step)
                elif step in TABLE:
                    workflows.table_options(page, step)
                else:
                    workflows.write(root / module, *changes[0], page)
            else:
                value = (root / module).read_bytes().decode()
                for old, new in changes:
                    value = edit(value, old, new)
                (root / module).write_bytes(value.encode())
            changed = perf_counter()
            actual = {
                p.relative_to(root).as_posix(): p.read_bytes().decode()
                for p in root.rglob("*")
                if p.is_file()
            }
            require(actual == current, "Edits changed unintended files.")
            if django:
                call(root, python, "-BE", "manage.py", "check")
            else:
                call(root, python.with_name("hug"), "check", "--strict", module)
            checked = perf_counter()
            if step in TABLE:
                with tempfile.TemporaryDirectory() as folder:
                    checkpoint(Path(folder), python, django, current, browser, step)
            end = perf_counter()
            cumulative += end - start
            lines = [
                line[0]
                for path in original
                for line in difflib.ndiff(
                    original[path].splitlines(), current[path].splitlines()
                )
            ]
            records.append(
                {
                    "step": step,
                    "apply_s": changed - start,
                    "check_s": checked - changed,
                    "verify_s": end - checked,
                    "total_s": end - start,
                    "cumulative_s": cumulative,
                    "added": lines.count("+"),
                    "removed": lines.count("-"),
                }
            )
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("--batches", type=int, default=1)
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("Choose a positive batch count.")
    wheels = {}
    for names in ARMS.values():
        for name in names:
            (wheel,) = args.wheelhouse.resolve().glob(name + "-*.whl")
            wheels[name] = wheel
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as pw,
        pw.chromium.launch() as browser,
    ):
        workers = {}
        for arm in ARMS:
            path = Path(folder) / arm
            path.mkdir()
            workers[arm] = install(path, arm, wheels, {})
        print(
            json.dumps(
                {
                    "wheels": {
                        w.name: hashlib.sha256(w.read_bytes()).hexdigest()
                        for w in wheels.values()
                    },
                    "driver_sha256": hashlib.sha256(
                        Path(__file__).read_bytes()
                    ).hexdigest(),
                    "affinity": sorted(os.sched_getaffinity(0)),
                    "chromium": browser.version,
                }
            ),
            flush=True,
        )
        for i in range(args.batches):
            names = list(ARMS)
            offset = i % len(names)
            order = names[offset:] + names[:offset]
            if i // len(names) % 2:
                order.reverse()
            for arm in order:
                with tempfile.TemporaryDirectory() as scratch:
                    try:
                        steps = trial(arm, workers[arm], browser, Path(scratch))
                    except (Error, AssertionError) as error:
                        # A browser error can contain the private editor session URL.
                        trace = [
                            f"{x.name}:{x.lineno}"
                            for x in traceback.extract_tb(error.__traceback__)
                            if x.filename == __file__
                        ]
                        raise SystemExit(
                            f"Batch {i + 1}, {arm}. {type(error).__name__} in {', '.join(trace)}"
                        ) from None
                    print(
                        json.dumps({"batch": i + 1, "arm": arm, "steps": steps}),
                        flush=True,
                    )


if __name__ == "__main__":
    main()

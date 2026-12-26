"""Observe repeated edits, project changes, tab cleanup and idle intervals on Linux."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import Error, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from browser import (
    VIEWPORT,
    check_canvas,
    open_project_picker,
    project,
    selected,
    time_step,
)
from session import sampler, wheel_hash
from startup import DESIGNER, HUG, NAME, TESTS, fingerprint, generate, server


def emit(**row):
    print(json.dumps(row), flush=True)


def choose(page, name, names, *, start=False):
    if start:
        if open_project_picker(page) != 1:
            raise ValueError("Expected one active sidebar preview.")
    else:
        page.locator("#project").click()
    page.get_by_role("searchbox", name="Search files and functions").fill(name)
    page.locator(".target").click()
    selected(page, names[0].capitalize(), first=names[0])
    check_canvas(page, names)


def exercise(args, root, context):
    # Maintain the same dedicated editor process, context and main tab.
    script = root / generate(root, 100)
    source, names = project(args.fields)
    script.write_bytes(source)
    other = min(p for p in root.rglob("*.py") if p != script)
    other.write_bytes(
        b'open("imported", "w").close()\ndef short_quote(units: int): return units\n'
    )
    digest = fingerprint(root)
    ops, errors = Counter(), []

    def observe(request):
        if not request.url.startswith(f"http://{url.netloc}/"):
            errors.append("nonlocal request")
        elif request.method == "POST":
            ops[request.post_data_json["op"]] += 1

    def opened():
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("script error"))
        page.set_default_timeout(15000)
        page.goto(url.geturl())
        if url.fragment in page.url:
            raise ValueError("The private link remained in the address bar.")
        choose(page, NAME, names, start=True)
        return page

    with server(root, HUG, "design", ".", "--no-open", python=sys.executable) as url:
        context.on("request", observe)
        p = opened()
        sample = sampler(p)
        emit(tree_sha256=digest, start=sample("start", collect=True))
        start = perf_counter_ns()
        for i in range(1, args.cycles + 1):
            times = {}
            label = f"Weight (kg) {i}"
            with time_step(times, "edit"):
                p.locator("#prop-label").fill(label)
                p.keyboard.press("Tab")
                selected(p, label)
            for phase, keys, expected in (
                ("undo", "Control+z", "Weight"),
                ("redo", "Control+Shift+z", label),
                ("restore", "Control+z", "Weight"),
            ):
                with time_step(times, phase):
                    p.keyboard.press(keys)
                    selected(p, expected)
            with time_step(times, "navigate"):
                choose(p, "short_quote", ["units"])
                choose(p, NAME, names)
            with time_step(times, "extra_tab"):
                opened().close()
                p.bring_to_front()
                selected(p)
            active = sample("active", i)
            delay = start + int(i * args.interval * 1e9) - perf_counter_ns()
            if delay > 0:
                # Idle time is the experimental condition. Keep browser events active.
                p.wait_for_timeout(delay / 1e6)
            idle = sample("idle", i, collect=i % args.collect == 0 or i == args.cycles)
            check_canvas(p, names)
            if (
                errors
                or len(context.pages) != 1
                or fingerprint(root) != digest
                or ops["preview"] != 4 * i
                or ops["save"]
                or ops["run"]
                or ops["project_tree"] != 1 + i
                # Each tab previews one form before selecting shipping.
                or ops["open"] != 2 + 4 * i
            ):
                raise ValueError(
                    f"Unexpected work, browser state or project change at cycle {i}."
                )
            emit(
                cycle=i,
                elapsed_ns=perf_counter_ns() - start,
                idle_budget_ns=delay,
                actions_ns=times,
                active=active,
                idle=idle,
                operations=ops,
            )
    if fingerprint(root) != digest:
        raise ValueError("Project changed on shutdown.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fields", type=int, default=200)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--interval", type=int, default=3, help="Seconds per cycle")
    parser.add_argument(
        "--collect", type=int, default=5, help="Collect garbage every N cycles"
    )
    args = parser.parse_args()
    if min(vars(args).values()) < 1 or args.fields < 2:
        parser.error("Use positive counts and at least two fields.")
    try:
        with (
            tempfile.TemporaryDirectory() as folder,
            sync_playwright() as pw,
            pw.chromium.launch() as browser,
            browser.new_context(viewport=VIEWPORT) as context,
        ):
            emit(
                workload=vars(args),
                affinity=sorted(os.sched_getaffinity(0)),
                python=platform.python_version(),
                system=platform.platform(),
                chromium=browser.version,
                playwright=version("playwright"),
                wheels={pkg: wheel_hash(pkg) for pkg in ("hug", "hug-studio")},
                sha256={
                    x.name: hashlib.sha256(x.read_bytes()).hexdigest()
                    for x in (
                        HUG,
                        DESIGNER,
                        Path(__file__),
                        HERE / "session.py",
                        HERE / "browser.py",
                        HERE / "startup.py",
                        TESTS / "test_runtime.py",
                    )
                },
            )
            exercise(args, Path(folder), context)
        emit(complete=True)
    except Error as error:
        raise SystemExit(f"{type(error).__name__} in retention run.") from None

"""Time explicit project refreshes while a shipping form holds unsaved work."""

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
from browser import VIEWPORT, check_canvas, open_project_picker, selected, time_step
from session import sampler, wheel_hash
from startup import (
    DESIGNER,
    HUG,
    NAME,
    TESTS,
    api,
    fingerprint,
    generate,
    server,
    summarize,
)

OTHER = "priority_shipping"
ADDED = b"""open("new-import", "w").close()
def priority_shipping(urgent: bool):
    raise AssertionError("The editor called the shipping service")
"""
CHANGED = ADDED.replace(b"urgent: bool", b"count: int")
LABEL = "Packed weight"


def search(page, name, count):
    box = page.get_by_role("searchbox", name="Search files and functions")
    box.fill(name)
    page.wait_for_function(
        """([name,count]) => {
            const rows=document.querySelectorAll("dialog[open] .target");
            return rows.length===count && (!count || rows[0].textContent.includes(name));
        }""",
        arg=[name, count],
    )


def refresh(page, row, phase, summary, badge):
    with time_step(row, phase):
        page.get_by_role("button", name="Refresh list").press("Enter")
        page.wait_for_function(
            """([summary,badge]) => {
                const dialog=document.querySelector("dialog[open]");
                const result=dialog?.querySelector('[role="status"]')?.textContent;
                const input=dialog?.querySelector('input[type="search"]');
                const rows=dialog?.querySelectorAll('.target');
                return result?.includes(summary) && input===document.activeElement &&
                    input.value==="priority_shipping" && (badge ?
                    rows.length===1 && rows[0].textContent.includes(badge) : !rows.length);
            }""",
            arg=[summary, badge],
        )


def cycle(page, root, path, original):
    extra = root / "extra.py"
    broken = root / "zzz.py"
    row = {}
    page.locator("#project").click()
    search(page, OTHER, 0)
    extra.write_bytes(ADDED)
    refresh(page, row, "add", "1 added · 0 updated · 0 removed", "New")

    # The parser must keep the previous complete catalog on failure.
    extra.write_bytes(CHANGED)
    broken.write_bytes(b"def unfinished(  # private-canary\n")
    refresh(page, row, "reject", "previous list is unchanged", "New")
    if "private-canary" in page.get_by_role("dialog").text_content():
        raise ValueError("The picker disclosed unrelated source.")

    broken.unlink()
    path.write_bytes(original.replace(NAME.encode(), b"_shipping"))
    refresh(page, row, "repair", "0 added · 1 updated · 1 removed", "Updated")
    if (
        "Your draft is still in this tab"
        not in page.get_by_role("dialog").text_content()
    ):
        raise ValueError("Missing draft warning.")

    extra.unlink()
    path.write_bytes(original)
    refresh(page, row, "restore", "1 added · 0 updated · 1 removed", "")
    with time_step(row, "find"):
        search(page, NAME, 1)
    with time_step(row, "resume"):
        page.locator("dialog[open] .target").click()
        page.wait_for_function("() => !document.querySelector('dialog[open]')")
        selected(page, LABEL)
    if (
        path.read_bytes() != original
        or (root / "imported").exists()
        or (root / "new-import").exists()
    ):
        raise ValueError("Unexpected import or source modification.")
    return row


def trial(root, args, browser):
    path = root / generate(root, args.files)
    digest = fingerprint(root)
    original = path.read_bytes()
    errors, responses, operations = [], [], Counter()

    def observe(request):
        if not request.url.startswith(f"http://{url.netloc}/"):
            errors.append("nonlocal request")
        elif request.method == "POST":
            operations[request.post_data_json["op"]] += 1

    def response(reply):
        req = reply.request
        if req.method == "POST" and req.post_data_json["op"] == "rescan":
            responses.append(reply.status)

    rows, memory = [], []
    with browser.new_context(viewport=VIEWPORT) as context:
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("request", observe)
        page.on("response", response)
        page.on("pageerror", lambda _: errors.append("script error"))
        start = perf_counter_ns()
        with server(
            root, HUG, "design", ".", "--no-open", python=sys.executable
        ) as url:
            page.goto(url.geturl())
            previews = open_project_picker(page)
            page.wait_for_function(
                "n=>document.querySelectorAll('dialog[open] .target').length===n",
                arg=min(100, args.files),
            )
            if not url.fragment or url.fragment in page.url:
                raise ValueError("The private link remained visible.")
            search(page, NAME, 1)
            page.locator(".target").click()
            selected(page)
            initial = perf_counter_ns() - start
            check_canvas(page, ["weight", "international"])
            first = api(url, "project")["targets"]
            if len(first) != args.files or sum(t["name"] == NAME for t in first) != 1:
                raise ValueError("Incorrect initial project size or selected name.")
            page.locator("#prop-label").fill(LABEL)
            selected(page, LABEL)
            sample = sampler(page)
            memory.append(sample("draft", collect=True))
            warmup = int(args.cycles > 1)
            for i in range(1 - warmup, args.cycles + 1):
                row = cycle(page, root, path, original)
                if responses != [200, 409, 200, 200] or errors:
                    raise ValueError(
                        f"Unexpected browser or refresh outcome at cycle {i}."
                    )
                responses.clear()
                if i > 0:
                    rows.append(row)
                    if i % 10 == 0 or i == args.cycles:
                        memory.append(sample("resume", i, collect=i == args.cycles))
            check_canvas(page, ["weight", "international"])
            last = api(url, "project")["targets"]
            if (
                len(last) != len(first) + 1
                or last[:-1] != first
                or not last[-1]["removed"]
                or last[-1]["name"] != OTHER
            ):
                raise ValueError(
                    "Expected the original targets and one retired identifier."
                )
    operations.pop("status", None)
    if errors or operations != Counter(
        project_tree=1,
        historyinfo=1,
        project=1,
        open=previews + 1,
        preview=1,
        rescan=4 * (args.cycles + warmup),
    ):
        raise ValueError("Unexpected browser work.")
    if fingerprint(root) != digest:
        raise ValueError("Unexpected write or import after all refreshes.")
    return {
        "tree_sha256": digest,
        "initial_ns": initial,
        "samples_ns": rows,
        "milliseconds": summarize(rows),
        "memory": memory,
        "operations": operations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=100)
    parser.add_argument("--cycles", type=int, default=1)
    args = parser.parse_args()
    if args.files < 2 or args.cycles < 1:
        parser.error("Use at least two modules and one cycle.")
    if not HUG.is_file() or not DESIGNER.is_file():
        parser.error("Install both release wheels in the driver environment.")
    env = {
        "python": platform.python_version(),
        "system": platform.platform(),
        "playwright": version("playwright"),
        "viewport": VIEWPORT,
        "wheel_sha256": {n: wheel_hash(n) for n in ("hug", "hug-studio")},
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                HUG,
                DESIGNER,
                Path(__file__),
                HERE / "browser.py",
                HERE / "session.py",
                HERE / "startup.py",
                TESTS / "test_runtime.py",
            )
        },
    }
    if hasattr(os, "sched_getaffinity"):
        env["affinity"] = sorted(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        env["load_start"] = os.getloadavg()
    try:
        with (
            tempfile.TemporaryDirectory(prefix="directory refresh ") as directory,
            sync_playwright() as pw,
            pw.chromium.launch() as browser,
        ):
            env["chromium"] = browser.version
            report = trial(Path(directory), args, browser)
    except Error as error:
        raise SystemExit(f"{type(error).__name__} during project refresh.") from None
    if hasattr(os, "getloadavg"):
        env["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": env,
                "workload": vars(args),
                "smoke": args.cycles < 100,
                **report,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

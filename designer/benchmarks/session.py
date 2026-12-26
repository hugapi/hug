"""Exercise one long browser session with a real installed editor and disk watcher."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import tomllib
from collections import Counter, defaultdict
from importlib.metadata import distribution, version
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import Error, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from browser import VIEWPORT, check_canvas, open_project_picker, selected, time_step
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

HISTORY_LIMIT = 150


def tree_memory(root):
    """Sum Linux resident pages for one live process tree at this instant."""
    pending, seen = [root], set()
    total = 0
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        path = Path("/proc") / str(pid)
        try:
            rows = (path / "status").read_bytes().splitlines()
            total += sum(
                int(row.split()[1]) * 1024 for row in rows if row.startswith(b"VmRSS:")
            )
            for children in (path / "task").glob("*/children"):
                pending.extend(map(int, children.read_bytes().split()))
        except FileNotFoundError:
            if pid == root:
                raise
    return total


def sampler(page):
    context = page.context
    renderer = context.new_cdp_session(page)
    linux = Path("/proc/thread-self/children")
    if linux.exists():
        # On Unix the CLI and Python launcher both exec the installed editor.
        children = map(int, linux.read_text().split())
        (editor,) = [
            pid for pid in children if Path(f"/proc/{pid}/exe").samefile(DESIGNER)
        ]
        browser = context.browser.new_browser_cdp_session()
        info = browser.send("SystemInfo.getProcessInfo")["processInfo"]
        (chromium,) = [p["id"] for p in info if p["type"] == "browser"]
        browser.detach()

    def sample(phase, index=0, *, collect=False):
        if collect:
            renderer.send("HeapProfiler.collectGarbage")
        counts = renderer.send("Memory.getDOMCounters")
        counts["heap_bytes"] = renderer.send("Runtime.getHeapUsage")["usedSize"]
        counts["elements"] = page.evaluate(
            """() => [document, document.querySelector("#preview").contentDocument]
                 .map(doc => doc.querySelectorAll("*").length)"""
        )
        if linux.exists():
            counts["editor_rss_bytes"] = tree_memory(editor)
            counts["chromium_rss_bytes"] = tree_memory(chromium)
        return {"phase": phase, "index": index, "forced_gc": collect, **counts}

    return sample


def label(index):
    return f"Weight (kg) {index}" if index else "Weight"


def history(page, args, record):
    depth = min(HISTORY_LIMIT, args.edits)
    for phase, keys, first, step, count in (
        ("edit", None, 1, 1, args.edits),
        ("undo", "Control+z", args.edits - 1, -1, depth),
        ("redo", "Control+Shift+z", args.edits - depth + 1, 1, depth),
    ):
        for index in range(count):
            current = label(first + step * index)
            row = {}
            with time_step(row, phase):
                if keys:
                    page.keyboard.press(keys)
                else:
                    page.locator("#prop-label").fill(current)
                    page.keyboard.press("Tab")  # End the property edit group.
                selected(page, current)
            record(phase, row, count)
        if keys and not page.locator("#" + phase).is_disabled():
            raise ValueError(f"Unexpected {phase} history depth.")


def save(page, settings, current):
    page.keyboard.press("Control+s")
    page.wait_for_function(
        """label => document.querySelector("dialog[open] #body pre")
            ?.textContent.includes('label = "' + label + '"')""",
        arg=current,
    )
    if settings.exists():
        raise ValueError("Premature settings write.")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_function(
        """() => !document.querySelector("dialog[open]") &&
            document.querySelector("#status").textContent === "Saved" """
    )
    if tomllib.loads(settings.read_text(encoding="utf-8")) != {
        NAME: {"fields": {"weight": {"label": current}}}
    }:
        raise ValueError("Saved label does not match the last redo.")


def watch(page, script, source, names, count, record):
    """A changed default is visible in Properties. The added field verifies the iframe."""
    page.locator('#tree [data-key="international"]').click()
    selected(page, "International")
    changed = source.replace(
        b"international: bool = False",
        b"international: bool = True, express: bool = False",
    )
    if changed == source:
        raise ValueError("Expected the ordinary shipping signature.")
    pending = script.with_suffix(".pending")
    for step in range(count + 2):
        phase = "broken" if step == 0 else "repair" if step == 1 else "reload"
        extra = bool(step % 2)
        new = changed if extra else source
        if step == 0:
            new = b"def calculate_shipping(:\n"
        pending.write_bytes(new)
        row = {}
        with time_step(row, phase):
            pending.replace(script)
            if step == 0:
                page.wait_for_function(
                    """() => !document.querySelector("#notice").hidden &&
                        document.querySelector("#problem").textContent.includes("Preview out of date") &&
                        document.querySelector("#run").disabled"""
                )
            else:
                page.wait_for_function(
                    """([value, extra]) => document.querySelector("#notice").hidden &&
                        document.querySelector("#status").textContent === "Reloaded from disk" &&
                        Array.from(document.querySelectorAll("#properties .row")).some(row =>
                            row.firstElementChild?.textContent === "Default" &&
                            row.querySelector("code")?.textContent === value) &&
                        Boolean(document.querySelector("#preview").contentDocument
                          ?.querySelector('[name="express"]')) === extra""",
                    arg=[str(extra), extra],
                )
                selected(page, "International")
        check_canvas(page, [*names[:2], "express", *names[2:]] if extra else names)
        if script.read_bytes() != new:
            raise ValueError("The external edit changed unexpectedly.")
        record(phase, row, count if phase == "reload" else 1)


def exercise(browser, root, args):
    script = root / generate(root, args.files)
    settings = script.with_suffix(".hug.toml")
    names = [
        "weight",
        "international",
        *(f"item_{i:04}" for i in range(args.fields - 2)),
    ]
    parameters = "".join(f', {name}: str = ""' for name in names[2:])
    source = script.read_bytes().replace(
        b"False):", b"False" + parameters.encode() + b"):"
    )
    script.write_bytes(source)
    digest = fingerprint(root)
    operations, errors = Counter(), []
    rows, memory = defaultdict(list), []

    def observe(request):
        if not request.url.startswith(f"http://{url.netloc}/"):
            errors.append("external request")
        elif request.method == "POST":
            operations[request.post_data_json["op"]] += 1

    def record(phase, row, total):
        sequence = rows[phase]
        sequence.append(row)
        if len(sequence) % args.every == 0 or len(sequence) == total:
            memory.append(sample(phase, len(sequence)))

    with (
        server(root, HUG, "design", ".", "--no-open", python=sys.executable) as url,
        browser.new_context(viewport=VIEWPORT) as context,
    ):
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("request", observe)
        page.on("pageerror", lambda _: errors.append("script error"))
        page.goto(url.geturl())
        initial = 0
        if args.files > 1:
            initial = open_project_picker(page)
            page.get_by_role("searchbox", name="Search files and functions").fill(NAME)
            page.get_by_role("dialog").get_by_role("button", name=NAME).click()
        selected(page)
        check_canvas(page, names)
        if operations["project_tree"] != 1 or operations["open"] != initial + 1:
            raise ValueError(f"Unexpected startup work {operations}.")
        # Inspect the catalog only after the UI has naturally opened it.
        targets = api(url, "project")["targets"]
        matches = [t for t in targets if t["name"] == NAME]
        if (
            len(targets) != args.files
            or len(matches) != 1
            or root / matches[0]["file"] != script
        ):
            raise ValueError("Incorrect project size or target.")
        sample = sampler(page)
        memory.append(sample("start", collect=True))
        start = perf_counter_ns()
        history(page, args, record)
        check_canvas(page, names)
        if fingerprint(root) != digest:
            raise ValueError("Editing modified the project before save.")
        save(page, settings, label(args.edits))
        saved = settings.read_bytes()
        memory.append(sample("save"))
        watch(page, script, source, names, args.reloads, record)
        elapsed = perf_counter_ns() - start
        memory.append(sample("end", collect=True))
    if errors:
        raise ValueError(f"Browser reported {errors[0]}.")
    if (
        operations["preview"] != args.edits + 2 * min(args.edits, HISTORY_LIMIT)
        or operations["save"] != 1
    ):
        raise ValueError(f"Unexpected editor work {operations}.")
    if settings.read_bytes() != saved:
        raise ValueError("The disk watcher changed saved settings.")
    # Restore only the harness's two verified changes before checking every file.
    settings.replace(root.parent / "approved.toml")
    script.write_bytes(source)
    if fingerprint(root) != digest:
        raise ValueError("Unexpected import, invocation or project modification.")
    return {
        "tree_sha256": digest,
        "operations": operations,
        "elapsed_ns": elapsed,
        "samples_ns": {key: [row[key] for row in seq] for key, seq in rows.items()},
        "milliseconds": {key: summarize(seq)[key] for key, seq in rows.items()},
        "memory": memory,
    }


def wheel_hash(name):
    record = distribution(name).read_text("direct_url.json")
    if record:
        return (
            json.loads(record).get("archive_info", {}).get("hashes", {}).get("sha256")
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=100)
    parser.add_argument("--fields", type=int, default=2)
    parser.add_argument("--edits", type=int, default=8)
    parser.add_argument("--reloads", type=int, default=2)
    parser.add_argument(
        "--every", type=int, default=10, help="Memory sampling interval in actions"
    )
    args = parser.parse_args()
    if min(vars(args).values()) < 1 or args.fields < 2:
        parser.error("Choose positive counts and at least two fields.")
    if not (HUG.is_file() and DESIGNER.is_file()):
        parser.error("Install both release wheels in the driver environment.")
    environment = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "viewport": VIEWPORT,
        "versions": {
            name: version(name) for name in ("hug", "hug-studio", "playwright")
        },
        "wheel_sha256": {name: wheel_hash(name) for name in ("hug", "hug-studio")},
        "sha256": {
            file.name: hashlib.sha256(file.read_bytes()).hexdigest()
            for file in (
                HUG,
                DESIGNER,
                Path(__file__),
                HERE / "browser.py",
                HERE / "startup.py",
                TESTS / "test_runtime.py",
            )
        },
    }
    if hasattr(os, "sched_getaffinity"):
        environment["affinity"] = sorted(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        environment["load_start"] = os.getloadavg()
    try:
        with (
            tempfile.TemporaryDirectory(prefix="hug studio session ") as folder,
            sync_playwright() as playwright,
            playwright.chromium.launch() as browser,
        ):
            root = Path(folder) / "project"
            root.mkdir()
            environment["chromium"] = browser.version
            result = exercise(browser, root, args)
    except Error as error:
        # Never include a browser trace or private session URL in the report.
        raise SystemExit(
            f"{type(error).__name__} while checking the browser session."
        ) from None
    if hasattr(os, "getloadavg"):
        environment["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {"environment": environment, "workload": vars(args), **result}, indent=2
        )
    )


if __name__ == "__main__":
    main()

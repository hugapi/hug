"""Isolate loopback preview and layout replay costs from browser rendering."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import VIEWPORT, check_canvas, project, selected, time_step
from playwright.sync_api import sync_playwright
from startup import DESIGNER, HUG, NAME, api, server


def page(count):
    """One outer column, its heading and groups of at most ten nodes."""
    rows = [
        'open("imported", "w").close()',
        "import hug",
        '@hug.page("/")',
        "def inventory():",
        "    return hug.column(",
        '        hug.heading("Stock"),',
    ]
    for n in range(2, count, 10):
        rows += [
            "        hug.column(",
            f'            hug.heading("Group {n}", level=2),',
        ]
        rows += [
            f'            hug.text("SKU {i}"),'
            for i in range(n + 2, min(n + 10, count))
        ]
        rows += ["        ),"]
    return ("\n".join(rows) + "\n    )\n").encode()


def probe(count, depth):
    """Time a form when depth is zero, otherwise replay a page draft."""
    samples = []
    source = page(count) if depth else project(count)[0]
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = root / "file.py"
        path.write_bytes(source)
        name = "file.py:inventory" if depth else NAME
        with server(
            root, HUG, "design", name, "--no-open", python=sys.executable
        ) as url:
            opened = api(url, "open", target=0)
            for i in range(11):
                label = f"Stock {i:02}"
                if depth:
                    edits = [
                        {"op": "text", "path": [0], "value": f"Initial {j}"}
                        for j in range(depth - 1)
                    ]
                    edits.append({"op": "text", "path": [0], "value": label})
                    op, args = "layout", {"mode": "preview", "edits": edits}
                else:
                    op, args = (
                        "preview",
                        {"overrides": {"fields": {"weight": {"label": label}}}},
                    )
                t = perf_counter_ns()
                reply = api(url, op, target=0, revision=opened["revision"], **args)
                elapsed = perf_counter_ns() - t
                html = reply["html"]
                if label not in html or "<form" in html or "<script" in html:
                    raise ValueError("Incorrect or active preview.")
                if depth and html.count("data-hug-node=") != count:
                    raise ValueError("Lost page components.")
                if i:
                    samples.append(elapsed)
        if list(root.iterdir()) != [path] or path.read_bytes() != source:
            raise ValueError("Source changed or project executed.")
    return {
        "count": count,
        "depth": depth,
        "ns": samples,
        "html_bytes": len(html.encode()),
        "fixture_sha256": hashlib.sha256(source).hexdigest(),
    }


def rendered(count):
    source, names = project(count)
    timings = []
    failures = []
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        root = Path(directory)
        file = root / "file.py"
        file.write_bytes(source)
        with server(
            root, HUG, "design", NAME, "--no-open", python=sys.executable
        ) as url:
            browser = pw.chromium.launch()
            p = browser.new_page(viewport=VIEWPORT)

            def check_request(request):
                if not request.url.startswith(f"http://{url.netloc}/"):
                    failures.append("nonlocal request")

            p.on("request", check_request)
            p.on("pageerror", lambda _: failures.append("script error"))
            with time_step({}, "profiling"):
                p.goto(url.geturl())
                selected(p)
                check_canvas(p, names)
                p.evaluate("""() => {
                    const tree = document.querySelector("#tree");
                    const frame = document.querySelector("#preview");
                    document.addEventListener("input", event => {
                        if (event.target.id === "prop-label")
                            window.trace = {at: performance.now(), rows: 0};
                    }, true);
                    new MutationObserver(entries => {
                        if (!window.trace) return;
                        trace.tree = performance.now() - trace.at;
                        for (const change of entries) {
                            if (change.target === tree) trace.rows += change.addedNodes.length;
                        }
                    }).observe(tree, {childList: true, subtree: true, characterData: true});
                    new MutationObserver(() => {
                        if (window.trace) trace.source = performance.now() - trace.at;
                    }).observe(frame, {attributes: true, attributeFilter: ["srcdoc"]});
                    frame.addEventListener("load", () => {
                        if (window.trace) trace.load = performance.now() - trace.at;
                    });
                }""")
                cdp = p.context.new_cdp_session(p)
                cdp.send("Performance.enable")

                def metrics():
                    return {
                        m["name"]: m["value"]
                        for m in cdp.send("Performance.getMetrics")["metrics"]
                    }

                for i in range(11):
                    label = f"Stock {i:02}"
                    before = metrics()
                    row = {}
                    with time_step(row, "elapsed_ns"):
                        p.locator("#prop-label").fill(label)
                        p.keyboard.press("Tab")
                        selected(p, label)
                    after = metrics()
                    for k in (
                        "ScriptDuration",
                        "LayoutDuration",
                        "RecalcStyleDuration",
                        "TaskDuration",
                    ):
                        row[k] = (after[k] - before[k]) * 1000
                    row.update(p.evaluate("() => window.trace"))
                    del row["at"]
                    if not 0 < row["tree"] <= row["source"] <= row["load"]:
                        raise ValueError("Unexpected redraw sequence.")
                    if i:
                        timings.append(row)
                check_canvas(p, names)
            browser.close()
        if list(root.iterdir()) != [file] or file.read_bytes() != source:
            raise ValueError("Source changed or project executed.")
    if failures:
        raise ValueError(f"Browser reported {failures[0]}.")
    return {"count": count, "browser": timings}


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "sha256": {
                    x.name: hashlib.sha256(x.read_bytes()).hexdigest()
                    for x in (DESIGNER, HUG, Path(__file__))
                },
                "affinity": sorted(os.sched_getaffinity(0)),
            }
        ),
        flush=True,
    )
    for count in [200, 1000]:
        for depth in (0, 1, 8, 32):
            print(json.dumps(probe(count, depth)), flush=True)
        print(json.dumps(rendered(count)), flush=True)

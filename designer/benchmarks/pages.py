"""Measure browser editing, preserving a board's Python on large page layouts."""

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
from browser import VIEWPORT, time_step
from session import sampler, wheel_hash
from startup import DESIGNER, HUG, TESTS, server, summarize
from test_layout_runtime import BOARD


def fixture(count, saved=False):
    """A copy of the board with a directory of local groups, ten nodes each."""
    source = BOARD.decode().replace("\r\n", "\n")
    base, end = source.rsplit("    )\n", 1)
    if end:
        raise ValueError("Check the board fixture before benchmarking.")
    if saved:
        base = base.replace('"Post board"', '"District notices"').replace(
            'focus_on_success="text",',
            'focus_on_success="text",\n        button="Publish note",',
        )
    rows = [
        'open("imported", "w").close()',
        base.rstrip(),
        '        hug.heading("Community groups", level=2),',
        '        hug.text("Plan a visit before posting a question."),',
        '        hug.text("Bring a water bottle and gloves."),',
        '        hug.row(hug.text("Open every weekend"), hug.text("All ages")),',
    ]
    for i in range(1, count // 10):
        final = saved and i == count // 10 - 1
        name = f"Garden {i}" + (" volunteers" if final else "")
        last = [f"Meet at gate {i}", "Ask for the host"]
        if final:
            last = ["Ask for the steward", f"Meet at gate {i}"]
        rows += [
            "        hug.column(",
            f'            hug.heading("{name}", level=3),',
            f'            hug.text("Plot {i} beside the path"),',
            '            hug.row(hug.text("Saturday"), hug.text("09:00"), hug.text("Free")),',
            '            hug.text("Rain or shine"),',
            f'            hug.text("{last[0]}"),',
            f'            hug.text("{last[1]}"),',
            "        ),",
        ]
    return ("\n".join(rows) + "\n    )\n").encode()


def layer(p, key):
    return p.locator(f'#tree [data-key="{key}"]')


def selected(page, key, label, prop="text"):
    page.wait_for_function(
        """([key, label, prop]) => {
            const input = document.querySelector('#prop-' + prop);
            const row = document.querySelector('#tree [aria-current="true"]');
            const doc = document.querySelector('#preview')?.contentDocument;
            const node = doc?.querySelector('[data-selected]');
            const rect = node?.getBoundingClientRect();
            const title = prop === 'button' ? node?.querySelector('.submit-caption') : node;
            return input?.value === label && !input.disabled && !input.readOnly &&
                input.offsetWidth && row?.dataset.key === key && node?.dataset.key === key &&
                row.textContent.trim() === (label || 'create_post') &&
                title.textContent.trim() === (label || 'Create Post') &&
                rect.height && rect.bottom > 0 && rect.top < doc.documentElement.clientHeight;
        }""",
        arg=[key, label, prop],
    )


def ready(page, saved):
    page.wait_for_function(
        """label => {
            const doc = document.querySelector('#preview')?.contentDocument;
            return document.querySelector('#function')?.textContent === 'home' &&
                doc?.querySelector('[data-selected]')?.dataset.key === '0' &&
                doc?.querySelector('h1')?.textContent.trim() === label;
        }""",
        arg="District notices" if saved else "Post board",
    )


def check_canvas(page, count, saved):
    group = count // 10 - 1
    last = f"0.{group + 6}"
    expected = [
        "District notices" if saved else "Post board",
        "Publish note" if saved else "Create Post",
        "Recent Posts",
        f"Garden {group}" + (" volunteers" if saved else ""),
        *(
            ["Ask for the steward", f"Meet at gate {group}"]
            if saved
            else [f"Meet at gate {group}", "Ask for the host"]
        ),
    ]
    found = page.evaluate(
        """([count, keys]) => {
            const doc = document.querySelector('#preview').contentDocument;
            if (doc.querySelector('form,script,button:enabled,[href]')) return null;
            const addresses = [...doc.querySelectorAll('[data-hug-node]')].map(n=>n.dataset.key);
            if (addresses.length !== count || new Set(addresses).size !== count) return null;
            const rows = document.querySelectorAll('#tree [data-key]');
            if (rows.length !== count || addresses.some((key,i)=>key !== rows[i].dataset.key))
                return null;
            return keys.map(key => {
                const node = doc.querySelector('[data-hug-node="' + key + '"]');
                return (node.querySelector('.submit-caption, h2') ?? node).textContent.trim();
            });
        }""",
        arg=[count, ["0.0", "0.1", "0.2", last + ".0", last + ".4", last + ".5"]],
    )
    if found != expected:
        raise ValueError("Lost a page component, its order or the inert preview.")


def check_disk(path, expected):
    if list(path.parent.iterdir()) != [path] or path.read_bytes() != expected:
        raise ValueError("Unexpected Python changes or board execution.")


def edit(page, count, path, row):
    group = count // 10 - 1
    last = f"0.{group + 6}"
    with time_step(row, "enable"):
        page.get_by_role("button", name="Edit layout").click()
        page.wait_for_function(
            "() => document.querySelector('#properties').textContent.includes('Insert into column')"
        )
    for phase, key, prop, before, after in (
        ("title", "0.0", "text", "Post board", "District notices"),
        ("button", "0.1", "button", "", "Publish note"),
        ("group", last + ".0", "text", f"Garden {group}", f"Garden {group} volunteers"),
        ("last", last + ".5", "text", "Ask for the host", "Ask for the steward"),
    ):
        with time_step(row, "select_" + phase):
            layer(page, key).click()
            selected(page, key, before, prop)
        with time_step(row, "edit_" + phase):
            page.locator("#prop-" + prop).fill(after)
            selected(page, key, after, prop)
    with time_step(row, "drag"):
        layer(page, last + ".5").drag_to(layer(page, last + ".4"))
        selected(page, last + ".4", "Ask for the steward")
    for phase, cmd, position in (
        ("undo", "Control+z", ".5"),
        ("redo", "Control+Shift+z", ".4"),
    ):
        with time_step(row, phase):
            page.keyboard.press(cmd)
            selected(page, last + position, "Ask for the steward")
    check_canvas(page, count, True)
    with time_step(row, "review"):
        page.keyboard.press("Control+s")
        page.wait_for_function(
            """labels => {
                const diff=document.querySelector("dialog[open] #body pre")?.textContent;
                return labels.every(label=>diff?.includes(label));
            }""",
            arg=[
                "District notices",
                'button="Publish note"',
                f"Garden {group} volunteers",
                "Ask for the steward",
            ],
        )
    check_disk(path, fixture(count))
    with time_step(row, "save"):
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_function(
            """() => !document.querySelector("dialog[open]") &&
                      document.querySelector("#status").textContent === "Saved" """
        )
        ready(page, True)
    check_canvas(page, count, True)


def trial(browser, count):
    row, memory = {}, []
    requests, depths, failures = Counter(), [], []
    with tempfile.TemporaryDirectory(prefix="local board ") as folder:
        root = Path(folder)
        path = root / "board.py"
        path.write_bytes(fixture(count))

        def observe(request):
            if not request.url.startswith(f"http://{url.netloc}/"):
                failures.append("nonlocal request")
            elif request.method == "POST":
                data = request.post_data_json
                if data["op"] == "layout":
                    requests[data["mode"]] += 1
                    depths.append(len(data["edits"]))
                else:
                    requests[data["op"]] += 1

        for step in ("launch", "reopen"):
            with browser.new_context(viewport=VIEWPORT) as context:
                page = context.new_page()
                page.set_default_timeout(10000)
                page.on("request", observe)
                page.on("pageerror", lambda _: failures.append("script error"))
                start = perf_counter_ns()
                with server(
                    root,
                    HUG,
                    "design",
                    "board.py:home",
                    "--no-open",
                    python=sys.executable,
                ) as url:
                    with time_step(row, step, start):
                        page.goto(url.geturl())
                        ready(page, step == "reopen")
                    if not url.fragment or url.fragment in page.url:
                        raise ValueError("Private editor session did not initialize.")
                    check_canvas(page, count, step == "reopen")
                    sample = sampler(page)
                    memory.append(sample(step))
                    if step == "launch":
                        edit(page, count, path, row)
                        memory.append(sample("saved"))
                    check_disk(path, fixture(count, True))
            if failures:
                raise ValueError(f"Browser reported {failures[0]}.")
            check_disk(path, fixture(count, True))
    requests.pop("status", None)
    # Each draft operation replays the full edit list. The final two
    # requests review and save the same five edits.
    if requests != Counter(
        project_tree=2, historyinfo=2, project=2, open=2, preview=7, review=1, save=1
    ) or depths != [1, 2, 3, 4, 5, 4, 5, 5, 5]:
        raise ValueError("Unexpected number or depth of layout requests.")
    return row, memory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1, help="Trials per size")
    parser.add_argument("--nodes", type=int, nargs="+", default=[200, 1000])
    args = parser.parse_args()
    if (
        args.samples < 1
        or any(n < 20 or n % 10 for n in args.nodes)
        or len(set(args.nodes)) != len(args.nodes)
    ):
        parser.error(
            "Choose positive samples and distinct multiples of ten, at least 20 nodes."
        )
    if not (HUG.is_file() and DESIGNER.is_file()):
        parser.error("Install the two release wheels in the driver environment.")
    if (
        not hasattr(os, "sched_getaffinity")
        or not Path("/proc/thread-self/children").exists()
    ):
        parser.error("Use Linux with readable process information.")
    environment = {
        "workload": vars(args),
        "python": platform.python_version(),
        "system": platform.platform(),
        "playwright": version("playwright"),
        "viewport": VIEWPORT,
        "affinity": sorted(os.sched_getaffinity(0)),
        "load_start": os.getloadavg(),
        "wheel_sha256": {name: wheel_hash(name) for name in ("hug", "hug-studio")},
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                DESIGNER,
                HUG,
                Path(__file__),
                HERE / "browser.py",
                HERE / "session.py",
                HERE / "startup.py",
                TESTS / "test_runtime.py",
                TESTS / "test_layout_runtime.py",
            )
        },
        "fixture_sha256": {
            n: hashlib.sha256(fixture(n)).hexdigest() for n in args.nodes
        },
    }
    timings = {n: [] for n in args.nodes}
    memory = {n: [] for n in args.nodes}
    with sync_playwright() as pw, pw.chromium.launch() as browser:
        environment["chromium"] = browser.version
        for i in range(-1 if args.samples > 1 else 0, args.samples):
            for n in args.nodes if i % 2 == 0 else reversed(args.nodes):
                try:
                    row, samples = trial(browser, n)
                except Error as exc:
                    raise SystemExit(
                        f"Trial {i + 1}, {n} nodes. {type(exc).__name__}."
                    ) from None
                except (ValueError, RuntimeError) as exc:
                    raise SystemExit(f"Trial {i + 1}, {n} nodes. {exc}") from None
                if i >= 0:
                    timings[n].append(row)
                    memory[n].append(samples)
    environment["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": environment,
                "smoke": args.samples < 100,
                "milliseconds": {n: summarize(rows) for n, rows in timings.items()},
                "samples_ns": timings,
                "memory": memory,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

"""Time fresh hug studio processes in a running headless Chromium browser."""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import tomllib
from collections import Counter
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import Error, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from startup import DESIGNER, HUG, NAME, TESTS, server, summarize
from test_runtime import TRIPWIRE

VIEWPORT = {"width": 1440, "height": 940}
LABEL = "Weight (kg)"


def project(fields):
    middle = [f"extra_{i:04}" for i in range(fields - 2)]
    parameters = "".join(f"{name}: str, " for name in middle)
    source = TRIPWIRE.replace(
        b"international:", parameters.encode() + b"international:"
    )
    return source, ["weight", *middle, "international"]


@contextmanager
def time_step(row, step, start=None):
    if start is None:
        start = perf_counter_ns()
    try:
        yield
    except Error as exc:
        # Browser exceptions can contain the private session URL.
        raise RuntimeError(f"{type(exc).__name__} during {step}") from None
    row[step] = perf_counter_ns() - start


def open_project_picker(page):
    """Reach the full picker via the same controls as a project author."""
    page.locator("#project-browser:visible, #overview:visible").first.wait_for()
    if page.locator("#project-browser").is_visible():
        page.get_by_role("button", name="Edit project").click()

    # Count actual initial previews. Small fixtures show several forms,
    # whereas a sidebar opens only its active form. Let each load finish
    # before timing further navigation or checking the exact request count.
    cards = page.locator("#overview article")
    cards.first.wait_for()
    initial = cards.count()
    page.wait_for_function(
        """n => {
            const frames = document.querySelectorAll('#overview article iframe');
            return frames.length === n && Array.from(frames).every(
                f => f.contentDocument?.querySelector('button.edit-layer')
            );
        }""",
        arg=initial,
    )
    page.locator("#project").click()
    return initial


def selected(page, label="Weight", first="weight"):
    # Wait for the actual iframe document, including an undo to the old label.
    page.wait_for_function(
        r"""([label, first]) => {
            const input = document.querySelector("#prop-label");
            const row = document.querySelector('#tree [aria-current="true"]');
            const frame = document.querySelector("#preview");
            const doc = frame?.contentDocument;
            const node = doc?.querySelector("[data-selected]");
            const caption = node?.querySelector("label")?.textContent.trim();
            const bounds = node?.getBoundingClientRect();
            return input?.value === label && !input.disabled && !input.readOnly &&
                input.offsetWidth && frame.offsetWidth && node?.dataset.key === row?.dataset.key &&
                row?.textContent.trim() === label && caption?.replace(/ \(required\)$/, "") === label &&
                doc.querySelector(".preview-fields > div")?.dataset.key === first &&
                bounds.height && bounds.bottom > 0 && bounds.top < doc.documentElement.clientHeight;
        }""",
        arg=[label, first],
    )


def check_canvas(page, names):
    actual = page.evaluate(
        """() => {
            const doc = document.querySelector("#preview").contentDocument;
            if (doc.querySelector("form, button:enabled")) return null;
            return Array.from(doc.querySelectorAll(".preview-fields [name]"), n => n.name);
        }"""
    )
    if actual != names:
        raise ValueError(
            "Expected an inert preview with all and only public inputs in order."
        )


def edit(page, names, settings, row, drag_from):
    tree = page.locator("#tree")
    weight = tree.locator('[data-key="weight"]')
    with time_step(row, "first_tab"):
        page.keyboard.press("Tab")
        page.wait_for_function("() => document.activeElement.matches('.skip')")
    check_canvas(page, names)
    with time_step(row, "select_last"):
        tree.locator('[data-key="international"]').click()
        selected(page, "International")
    with time_step(row, "select_first"):
        weight.click()
        selected(page)
    surface = page.frame_locator("#preview") if drag_from == "canvas" else tree
    with time_step(row, "drag"):
        surface.locator('[data-key="weight"]').drag_to(
            surface.locator(f'[data-key="{names[1]}"]')
        )
        selected(page, first=names[1])
    check_canvas(page, [names[1], "weight", *names[2:]])
    with time_step(row, "undo_drag"):
        page.keyboard.press("Control+z")
        selected(page)
    with time_step(row, "edit_preview"):
        page.locator("#prop-label").fill(LABEL)
        selected(page, LABEL)
    with time_step(row, "undo"):
        page.keyboard.press("Control+z")
        selected(page)
    with time_step(row, "redo"):
        page.keyboard.press("Control+Shift+z")
        selected(page, LABEL)
    with time_step(row, "review"):
        page.keyboard.press("Control+s")
        page.wait_for_function(
            """label => document.querySelector("dialog[open] #body pre")
                       ?.textContent.includes('label = "' + label + '"')""",
            arg=LABEL,
        )
    if settings.exists():
        raise ValueError("The editor wrote settings before approval.")
    with time_step(row, "save"):
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_function(
            """() => !document.querySelector("dialog[open]") &&
                      document.querySelector("#status").textContent === "Saved" """
        )
    check_canvas(page, names)


def trial(browser, fields, drag_from):
    source, names = project(fields)
    row = {}
    operations = Counter()
    errors = []
    with tempfile.TemporaryDirectory(prefix="hug studio browser ") as folder:
        root = Path(folder)
        script, settings = root / "file.py", root / "file.hug.toml"
        script.write_bytes(source)

        def observe(request):
            if not request.url.startswith(f"http://{url.netloc}/"):
                errors.append("external request")
            elif request.method == "POST":
                operations[request.post_data_json["op"]] += 1

        for step in ("launch", "reopen"):
            with browser.new_context(viewport=VIEWPORT) as context:
                page = context.new_page()
                page.set_default_timeout(10000)
                page.on("request", observe)
                page.on("pageerror", lambda _: errors.append("script error"))
                start = perf_counter_ns()
                with server(
                    root, HUG, "design", NAME, "--no-open", python=sys.executable
                ) as url:
                    with time_step(row, step, start):
                        page.goto(url.geturl())
                        selected(page, LABEL if step == "reopen" else "Weight")
                    if not url.fragment or url.fragment in page.url:
                        raise ValueError(
                            "Private session did not initialize correctly."
                        )
                    if step == "launch":
                        edit(page, names, settings, row, drag_from)
                    else:
                        check_canvas(page, names)
            if errors:
                raise ValueError(f"Browser reported {errors[0]}.")
            if (
                set(root.iterdir()) != {script, settings}
                or script.read_bytes() != source
            ):
                raise ValueError(
                    "Unexpected import, invocation or project modification."
                )
            if tomllib.loads(settings.read_text(encoding="utf-8")) != {
                NAME: {"fields": {"weight": {"label": LABEL}}}
            }:
                raise ValueError("Expected exactly one saved label change.")
    operations.pop("status", None)  # Periodic disk checks depend on elapsed time.
    if operations != Counter(
        project_tree=2, historyinfo=2, project=2, open=2, preview=5, review=1, save=1
    ):
        raise ValueError(f"Unexpected API work {operations}")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1, help="Trials per size")
    parser.add_argument("--fields", type=int, nargs="+", default=[2, 100, 1000])
    parser.add_argument("--drag-from", choices=("layers", "canvas"), default="layers")
    args = parser.parse_args()
    if (
        args.samples < 1
        or min(args.fields) < 2
        or len(set(args.fields)) != len(args.fields)
    ):
        parser.error(
            "Choose positive samples and distinct sizes of at least two fields."
        )
    if not DESIGNER.is_file() or not HUG.is_file():
        parser.error("Install both release wheels in the driver's environment.")
    environment = {
        "system": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "versions": {
            name: version(name) for name in ("hug", "hug-studio", "playwright")
        },
        "viewport": VIEWPORT,
        "drag_from": args.drag_from,
        "sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (
                HUG,
                DESIGNER,
                Path(__file__),
                HERE / "startup.py",
                TESTS / "test_runtime.py",
            )
        },
    }
    if hasattr(os, "sched_getaffinity"):
        environment["affinity"] = sorted(os.sched_getaffinity(0))
    if hasattr(os, "getloadavg"):
        environment["load_start"] = os.getloadavg()
    samples = {count: [] for count in args.fields}
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        environment["chromium"] = browser.version
        for index in range(-1 if args.samples > 1 else 0, args.samples):
            for count in samples if index % 2 == 0 else reversed(samples):
                try:
                    row = trial(browser, count, args.drag_from)
                except (ValueError, RuntimeError) as exc:
                    raise SystemExit(
                        f"Trial {index + 1}, {count} fields. {exc}"
                    ) from None
                if index >= 0:
                    samples[count].append(row)
    if hasattr(os, "getloadavg"):
        environment["load_end"] = os.getloadavg()
    print(
        json.dumps(
            {
                "environment": environment,
                "smoke": args.samples < 100,
                "milliseconds": {
                    count: summarize(rows) for count, rows in samples.items()
                },
                "samples_ns": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

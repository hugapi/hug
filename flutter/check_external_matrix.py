"""Exercise only the reviewed ecosystem manifest through installed Flutter widgets.

Run with system Python (GI) for native and a Playwright environment for web:
python -IB flutter/check_external_matrix.py native /path/to/env/bin/hug NEW_OUTPUT
Use a fresh directory for each host. The installed wheels must be trusted.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent / "benchmarks" / "ecosystem"
sys.path[:0] = [str(HERE), str(SUITE)]
from audit import DIGEST, semantic_match, targets
from native_smoke import controls, isolate, running, wait
from test_browser import click, frames, session
from transports import arguments


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def result_metrics(name, notice, expected):
    header, display = notice.split("\n", 1)
    truncated = header == "Result (truncated)"
    # Compare the rendered Python display. Only pretty-printed containers
    # need decoding for comparison with the audit's structured projections.
    value = display
    if display.startswith(("[\n", "{\n")):
        try:
            value = json.loads(display)
        except ValueError:
            pass
    return {
        "display": display,
        "truncated": truncated,
        "result_match": str(value).rstrip() == expected,
        "semantic_match": semantic_match(name, value, expected, truncated),
    }


def notice(texts):
    return next(
        (
            s
            for s in texts
            if s.startswith(("Error: ", "Result\n", "Result (truncated)\n"))
        ),
        None,
    )


class Native:
    def __init__(self, process, ui):
        from gi.repository import Atspi

        self.api = Atspi
        self.process = process
        self.ui = ui

    def nodes(self):
        if self.process.poll() is not None:
            raise RuntimeError("Native launcher exited")
        return list(self.ui.nodes())

    def texts(self):
        return [
            self.api.Text.get_text(n, 0, -1)
            for n in self.nodes()
            if n.get_role_name() == "text" and not n.get_name()
        ]

    def find(self, role, label):
        return next(
            (
                n
                for n in self.nodes()
                if n.get_role_name() == role and n.get_name() == label
            ),
            None,
        )

    def opened(self, name):
        wait(lambda: name in self.texts(), name)

    def tap(self, label, role="button"):
        node = wait(lambda: self.find(role, label), label)
        for i in range(node.get_n_actions()):
            if node.get_action_name(i) == "Tap" and node.do_action(i):
                return
        raise RuntimeError(f"Cannot tap {label}")

    def enter(self, key, value):
        if not self.find("text", key):
            self.ui.tap("panel", "More options (")
            wait(lambda: self.find("text", key), key)

        def focused():
            node = self.find("text", key)
            if node and node.get_state_set().contains(self.api.StateType.FOCUSED):
                return node
            return None

        if not focused():
            self.tap(key, "text")
        node = wait(focused, key)
        if not self.api.EditableText.set_text_contents(node, value):
            raise RuntimeError(f"Cannot edit {key}")
        self.verify(key, value)

    def verify(self, key, value):
        wait(
            lambda: (
                (n := self.find("text", key))
                and self.api.Text.get_text(n, 0, -1) == value
            ),
            f"Draft {key}",
        )

    def warning(self, name):
        wait(lambda: self.find("panel", f"Run {name}?"), "Confirm target")
        return wait(
            lambda: next((t for t in self.texts() if "account’s access" in t), None),
            "Trust notice",
        )

    def cancelled(self):
        wait(
            lambda: (
                not self.find("button", "Import and run") and self.find("button", "Run")
            ),
            "Cancel",
        )

    def screenshot(self, path):
        time.sleep(0.35)
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", path], check=True, timeout=10
        )


class Web:
    def __init__(self, page, actions):
        self.page = page
        self.actions = actions
        page.set_default_timeout(7000)

    def opened(self, name):
        self.page.get_by_role("heading", name=name, exact=True).wait_for(
            state="attached"
        )

    def texts(self):
        return self.page.get_by_role("group").evaluate_all(
            "nodes => nodes.map(n => n.getAttribute('aria-label') || '')"
        )

    def tap(self, label):
        click(self.page, label)

    def field(self, key):
        return self.page.get_by_role("textbox", name=key, exact=True)

    def enter(self, key, value):
        from playwright.sync_api import expect

        field = self.field(key)
        if not field.count():
            self.page.get_by_role(
                "button", name=re.compile(r"^More options \(")
            ).dispatch_event("click")
        field.dispatch_event("click")
        expect(field).to_be_focused()
        frames(self.page)
        self.page.keyboard.press("Control+a")
        self.page.keyboard.insert_text(value)
        expect(field).to_have_value(value)
        frames(self.page)

    def verify(self, key, value):
        from playwright.sync_api import expect

        # Flutter populates the DOM editing client only while focused.
        field = self.field(key)
        field.dispatch_event("click")
        expect(field).to_be_focused()
        frames(self.page)
        expect(field).to_have_value(value)

    def warning(self, name):
        dialog = self.page.get_by_role("alertdialog")
        dialog.get_by_text(f"Run {name}?", exact=True).wait_for(state="attached")
        return (
            dialog.get_by_role(
                "group", name=re.compile("account’s access")
            ).get_attribute("aria-label")
            or ""
        )

    def cancelled(self):
        self.page.get_by_role("button", name="Import and run", exact=True).wait_for(
            state="detached"
        )
        if self.actions != ["open", "describe"]:
            raise RuntimeError(f"Unexpected actions on cancellation {self.actions}")

    def screenshot(self, path):
        frames(self.page)
        self.page.screenshot(path=path)


def capture(ui, row, folder, stage):
    path = folder / f"{row['target']}-{stage}.png"
    ui.screenshot(path)
    if not path.read_bytes().startswith(b"\x89PNG"):
        raise RuntimeError("Invalid screenshot")
    row["screenshots"][stage] = {"file": path.name, "sha256": digest(path)}


def journey(ui, row, folder, started):
    name = row["target"]
    ui.opened(name)
    row["opened_s"] = round(time.monotonic() - started, 3)
    if row["reason"]:
        row.update(
            status="unavailable", diagnostic=row["reason"], widget_text=ui.texts()
        )
        return
    for key, value in row["inputs"].items():
        ui.enter(key, value)
        row["edited"].append(key)
    for attempt in range(2):
        ui.tap("Run")
        warning = ui.warning(name)
        if "account’s access" not in warning or not warning.endswith(
            "Origin  ·  " + row["origin"]
        ):
            raise RuntimeError(f"Unexpected origin or warning {warning}")
        if not attempt:
            row["warning"] = warning
            capture(ui, row, folder, "confirm")
            ui.tap("Cancel")
            ui.cancelled()
            for key, value in row["inputs"].items():
                ui.verify(key, value)
            if notice(ui.texts()):
                raise RuntimeError("Unexpected reply after cancellation")
            row["cancel_preserved"] = True
    before = time.monotonic()
    ui.tap("Import and run")
    row["confirmed"] = True
    reply = wait(lambda: notice(ui.texts()), "No rendered result or error")
    row["submit_s"] = round(time.monotonic() - before, 3)
    if reply.startswith("Error: "):
        row.update(status="error", diagnostic=reply)
    else:
        row.update(status="result", **result_metrics(name, reply, row["expected"]))


@contextmanager
def launch(hug, folder, name, driver, row):
    if row["host"] == "native":
        wait(lambda: not list(driver.nodes()), "Previous window still registered")
        with running(hug, "ui", name) as app:
            yield Native(app, driver)
    else:
        with session(driver, [hug, "web"], folder, name, 1280) as (page, actions):
            row["actions"] = actions
            row["page_errors"] = []
            page.on("pageerror", lambda error: row["page_errors"].append(str(error)))
            yield Web(page, actions)
            if (
                actions != ["open", "describe"] + (["run"] if row["confirmed"] else [])
                or row["page_errors"]
            ):
                raise RuntimeError("Unexpected browser actions or page errors")


def measure(hug, folder, driver, row, output):
    name = row["target"]
    inspected = subprocess.run(
        [hug, "inspect", name, "--json"],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    if inspected.returncode:
        row.update(reason=inspected.stderr.strip() or "Static inspection failed")
    else:
        form = json.loads(inspected.stdout)
        if form["target"] != name or not form["external"]:
            raise ValueError("Unexpected selection")
        row.update(reason=form["reason"], origin=form["origin"])
        if not row["reason"]:
            row["inputs"] = arguments(form["parameters"], row["values"])
    started = time.monotonic()
    # Capture the installed launcher's own diagnostics even when no widget opens.
    with tempfile.TemporaryFile() as log:
        old = os.dup(2)
        try:
            os.dup2(log.fileno(), 2)
            with launch(hug, folder, name, driver, row) as ui:
                try:
                    journey(ui, row, output, started)
                finally:
                    if "opened_s" in row:
                        capture(ui, row, output, "final")
        finally:
            os.dup2(old, 2)
            os.close(old)
            log.seek(0)
            row["stderr"] = log.read().decode(errors="replace")[-2000:]
            row["elapsed_s"] = round(time.monotonic() - started, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=["native", "web"])
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    hug = args.hug.absolute()
    output = args.output.resolve()
    manifest = targets()
    expected = json.loads((SUITE / "expected.json").read_text())
    output.mkdir()
    failures = 0
    with tempfile.TemporaryDirectory(dir="/tmp") as folder, ExitStack() as stack:
        if args.host == "native":
            isolate(folder, stack, width=1366, height=850)
            driver = controls("org.hugapi.hug_flutter")
        else:
            from playwright.sync_api import sync_playwright

            cache = os.getenv(
                "PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")
            )
            os.chdir(folder)
            os.environ.clear()
            os.environ.update(
                HOME=folder, PATH="/usr/bin:/bin", PLAYWRIGHT_BROWSERS_PATH=cache
            )
            driver = stack.enter_context(
                stack.enter_context(sync_playwright()).chromium.launch()
            )
        python = hug.with_name("python")
        os.environ.update(HUG_PYTHON=str(python), PYTHONDONTWRITEBYTECODE="1")
        info = {
            "manifest": DIGEST,
            "projections": digest(SUITE / "expected.json"),
            "hug": digest(hug),
            "python": subprocess.check_output([python, "-V"], text=True).strip(),
            "host": args.host,
        }
        if args.host == "web":
            info["chromium"] = driver.version
        (output / "build.json").write_text(json.dumps(info, indent=2))
        for package, cases in manifest.items():
            for name, values in cases.items():
                row = {
                    "host": args.host,
                    "package": package,
                    "target": name,
                    "values": values,
                    "expected": expected[name],
                    "edited": [],
                    "cancel_preserved": False,
                    "confirmed": False,
                    "screenshots": {},
                    "semantic_match": None,
                    "result_match": None,
                }
                try:
                    measure(hug, folder, driver, row, output)
                except Exception as exc:  # noqa: BLE001 - retain every host failure
                    row.update(status="driver_error", diagnostic=str(exc)[:1000])
                    if "opened_s" not in row and "hug: " in row.get("stderr", ""):
                        row.update(
                            status="launch_refusal", diagnostic=row["stderr"].strip()
                        )
                (output / f"{name}.json").write_text(
                    json.dumps(row, indent=2, ensure_ascii=False) + "\n"
                )
                print(name, row["status"], row.get("diagnostic", "")[:120], flush=True)
                failures += row["status"] == "driver_error"
    if failures:
        raise SystemExit(
            f"{failures} incomplete widget journeys. Check the row diagnostics."
        )


if __name__ == "__main__":
    main()

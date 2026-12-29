"""Exercise the built Flutter preview with installed Hug, Playwright and Chromium.

Run python -I flutter/test_browser.py [--launcher /path/to/start]
from the checkout. Without a launcher, install Hug in the driver environment.
"""

import argparse
import re
import select
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

RUNTIME = Path(__file__).with_name("runtime.py").resolve()
PROJECT = """\
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

import hug


def record(equipment: Annotated[str, hug.NonEmpty()],
           event: Literal["Return", "Repair"] = "Return", notes: str = ""):
    with closing(sqlite3.connect("workshop.db")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, stamp, item, event, notes)")
        db.execute("INSERT INTO log VALUES(NULL,?,?,?,?)",
                   (datetime.now(UTC).isoformat(), equipment, event, notes))


def correct(entry: int, replacement: Annotated[str, hug.NonEmpty()]):
    if Path("workshop.db").exists():
        with closing(sqlite3.connect("workshop.db")) as db, db:
            if db.execute("UPDATE log SET notes=? WHERE id=?", (replacement, entry)).rowcount:
                return
    raise hug.InputError("entry", "Choose a saved entry.")


def history():
    if not Path("workshop.db").exists():
        return []
    with closing(sqlite3.connect("workshop.db")) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM log ORDER BY id DESC LIMIT 10")]


@hug.page("/")
def workshop():
    add = hug.form(record, clear_on_success=["equipment", "notes"], focus_on_success="equipment")
    edit = hug.form(correct, clear_on_success=["replacement"], focus_on_success="entry")
    return hug.column(add, edit, hug.table(history,
        columns=["id", "stamp", "item", "event", "notes"], refresh_on=edit.success))
"""


@contextmanager
def session(
    browser, command, folder, target="logbook.py", width=375, *, check_startup=False
):
    actions = []
    unexpected = []

    def restrict(route):
        req = route.request
        if not req.url.startswith(origin):
            unexpected.append(req.method)
            route.abort()
            return
        if req.method == "POST":
            data = req.post_data_json
            actions.append(
                data.get("id") if data["action"] == "submit" else data["action"]
            )
        route.continue_()

    args = [*command, "--no-open", target]
    with subprocess.Popen(args, cwd=folder, stdout=subprocess.PIPE, text=True) as app:
        try:
            if not select.select([app.stdout], [], [], 12)[0]:
                raise TimeoutError("Flutter preview did not start")
            url = app.stdout.readline().strip()
            origin, _, token = url.partition("#")
            if not re.fullmatch(r"http://127\.0\.0\.1:\d+/", origin) or not token:
                raise RuntimeError("Expected local Flutter preview")
            page = browser.new_page(
                service_workers="block", viewport={"width": width, "height": 812}
            )
            page.route("**/*", restrict)
            if check_startup:
                # Capture before Flutter's first frame removes the temporary status.
                page.add_init_script("""
                    window.addEventListener("flutter-first-frame", () => {
                      const status = document.querySelector('[role="status"]');
                      window.openingVisible = status?.checkVisibility()
                        && status.textContent === "Opening application…";
                    }, {capture: true, once: true});
                """)
            page.goto(url)
            yield page, actions
            page.close()
            if unexpected:
                raise RuntimeError("Unexpected outbound request")
        finally:
            app.kill()


def click(page, label):
    page.get_by_role("button", name=label, exact=True).dispatch_event("click")


def frames(page):
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )


def type_in(page, name, value):
    from playwright.sync_api import expect

    field = page.get_by_role("textbox", name=name)
    field.dispatch_event("click")
    expect(field).to_be_focused()
    # Flutter attaches its editing client in the frame after DOM focus.
    frames(page)
    page.keyboard.press("Control+a")
    page.keyboard.type(value, delay=30)
    expect(field).to_have_value(value)


def exercise(browser, command, folder):
    from playwright.sync_api import expect

    def history(note):
        expect(page.get_by_role("group", name="History")).to_have_accessible_name(
            re.compile(
                r"History Id 1 Stamp [^ ]+ Item Drill Event Repair Notes " + note + "$"
            )
        )

    with session(browser, command, folder, check_startup=True) as (page, actions):
        expect(
            page.get_by_role("group", name="History No entries yet.")
        ).to_be_attached()
        if not page.evaluate("window.openingVisible"):
            raise AssertionError("Missing startup status before the first frame")
        expect(page.get_by_text("Opening application…", exact=True)).to_have_count(0)
        type_in(page, "Notes", "Loose grip")
        click(page, "Event Return")
        page.get_by_role("menuitem", name="Repair").dispatch_event("click")
        click(page, "Record")
        expect(
            page.locator("flt-semantics").get_by_text(
                "equipment must be more than whitespace."
            )
        ).to_be_attached()
        if Path(folder, "workshop.db").exists():
            raise RuntimeError("Invalid entry created a database")
        type_in(page, "Equipment", "Drill")
        click(page, "Record")
        expect(
            page.locator("flt-semantics").get_by_text("Saved.", exact=True)
        ).to_be_attached()
        for name in ("Equipment", "Notes"):
            expect(page.get_by_role("textbox", name=name)).to_have_value("")
        expect(page.get_by_role("textbox", name="Equipment")).to_be_focused()
        # Only the correction form is linked, so refresh explicitly after adding.
        click(page, "Refresh")
        history("Loose grip")
        type_in(page, "Equipment", "Draft")
        type_in(page, "Entry", "99")
        type_in(page, "Replacement", "Fixed grip")
        click(page, "Correct")
        expect(
            page.locator("flt-semantics").get_by_text("Choose a saved entry.")
        ).to_be_attached()
        history("Loose grip")
        type_in(page, "Entry", "1")
        click(page, "Correct")
        history("Fixed grip")
        expect(page.get_by_role("textbox", name="Equipment")).to_have_value("Draft")
        expect(page.get_by_role("textbox", name="Replacement")).to_have_value("")
        expect(page.get_by_role("textbox", name="Entry")).to_be_focused()
        expect(page.get_by_role("textbox", name="", exact=True)).to_have_count(0)
        if actions != [
            "open",
            "read",
            "record",
            "record",
            "read",
            "correct",
            "correct",
            "read",
        ]:
            raise RuntimeError(f"Unexpected actions {actions}")

    with session(browser, command, folder) as (page, actions):
        history("Fixed grip")
        if actions != ["open", "read"]:
            raise RuntimeError("Unexpected action after reopening")


def compact(browser, command, folder):
    from playwright.sync_api import expect

    Path(folder, "file.py").write_text(
        '''def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)


def sum(number1: int, number2: int):
    """Adds 2 numbers together"""
    return number1 + number2
''',
        encoding="utf-8",
    )

    def layout(across):
        left = page.get_by_role("heading", name="Calculate Shipping")
        right = page.get_by_role("heading", name="Sum")
        expect(left).to_be_attached()
        expect(right).to_be_attached()
        frames(page)
        a, b = left.bounding_box(), right.bounding_box()
        if not a or not b:
            raise AssertionError("Both form headings need visible bounds")
        if across:
            if b["x"] < a["x"] + a["width"]:
                raise AssertionError("Expected adjacent forms")
        elif abs(a["x"] - b["x"]) > 2 or b["y"] < a["y"] + a["height"]:
            raise AssertionError("Expected stacked forms")

    def results(shipping):
        expect(
            page.locator("flt-semantics").get_by_text(shipping, exact=True)
        ).to_be_attached()
        expect(
            page.locator("flt-semantics").get_by_text("20", exact=True)
        ).to_be_attached()
        for label, value in (("Weight", "10"), ("Number1", "12"), ("Number2", "8")):
            expect(
                page.get_by_role("textbox", name=f"{label} (required)", exact=True)
            ).to_have_value(value)

    with session(browser, command, folder, ".", 1100) as (page, actions):
        layout(True)
        type_in(page, "Weight", "10")
        click(page, "Calculate Shipping")
        expect(
            page.locator("flt-semantics").get_by_text("12.5", exact=True)
        ).to_be_attached()
        type_in(page, "Number1", "12")
        type_in(page, "Number2", "8")
        click(page, "Sum")
        results("12.5")
        page.set_viewport_size({"width": 360, "height": 812})
        layout(False)
        results("12.5")
        international = page.get_by_role("checkbox", name="International")
        international.dispatch_event("click")
        expect(international).to_be_checked()
        click(page, "Calculate Shipping")
        results("45.0")
        page.set_viewport_size({"width": 1100, "height": 812})
        layout(True)
        results("45.0")
        expect(international).to_be_checked()
        if actions != ["open", "calculate_shipping", "sum", "calculate_shipping"]:
            raise RuntimeError(f"Unexpected actions {actions}")


def nullable(browser, command, folder):
    from playwright.sync_api import expect

    Path(folder, "tools.py").write_text(
        """def describe(notes: str | None = None, urgent: bool | None = False):
    return f"Notes {notes!r} and urgent {urgent!r}"
""",
        encoding="utf-8",
    )

    def submit(notes, urgent):
        click(page, "Describe")
        expect(
            page.locator("flt-semantics").get_by_text(
                f"Notes {notes!r} and urgent {urgent!r}", exact=True
            )
        ).to_be_attached()

    with session(browser, command, folder, "describe") as (page, actions):
        notes = page.get_by_role("checkbox", name="Use null for Notes")
        urgent = page.get_by_role("checkbox", name="Use null for Urgent")
        entry = page.get_by_role("textbox", name="Notes")
        expect(notes).to_be_checked()
        expect(entry).to_be_disabled()
        expect(urgent).not_to_be_checked()
        submit(None, False)
        notes.dispatch_event("click")
        expect(notes).not_to_be_checked()
        expect(entry).to_be_editable()
        expect(entry).to_have_value("")
        submit("", False)
        type_in(page, "Notes", "Draft")
        notes.dispatch_event("click")
        expect(notes).to_be_checked()
        urgent.dispatch_event("click")
        expect(urgent).to_be_checked()
        expect(page.get_by_role("checkbox", name="Urgent", exact=True)).to_be_disabled()
        submit(None, None)
        notes.dispatch_event("click")
        expect(entry).to_have_value("Draft")
        submit("Draft", None)
        if actions != ["open", *["describe"] * 4]:
            raise RuntimeError(f"Unexpected actions {actions}")


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path)
    launcher = parser.parse_args().launcher
    command = (
        [launcher.resolve(), "hug", "web", "--flutter"]
        if launcher
        else [sys.executable, "-IB", RUNTIME, "--web"]
    )
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        Path(folder, "logbook.py").write_text(PROJECT, encoding="utf-8")
        with driver.chromium.launch() as browser:
            exercise(browser, command, folder)
            with tempfile.TemporaryDirectory() as tools:
                compact(browser, command, tools)
            with tempfile.TemporaryDirectory() as notes:
                nullable(browser, command, notes)
    print("Chromium verified the logbook, responsive forms and nullable inputs.")

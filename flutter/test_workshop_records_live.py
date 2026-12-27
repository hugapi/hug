"""Check the installed workshop example in Chromium or private Linux AT-SPI.

Use Playwright Python with --chromium PATH or system Python with --native.
Pass --venv PATH for the environment with the installed hug and renderer.
"""

import argparse
import runpy
import subprocess
import tempfile
from contextlib import ExitStack, chdir
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "examples/workshop_records/file.py"
LAYOUT = """\
[visual."file.py"]
version = 1
forms = { "file.py:record" = { confirmation = "Record this task?", clear_on_success = ["task.title", "task.notes"], focus_on_success = "task.title" } }
"""
TITLE = "Task · Title"
NOTES = "Task · Notes"
MINUTES = "Task · Minutes"
STATION = "Task · Station (required)"
PROMPT = "Record this task?"
TASK = "Rebuild hinge"
DRAFT = "Check springs"


def exercise(click, enter, choose, visible, focus, value):
    visible("No entries yet.")
    enter(TITLE, TASK)
    choose()
    enter(MINUTES, "-1")
    enter(NOTES, DRAFT)
    click("Record")
    visible(PROMPT)
    click("Cancel")
    value(NOTES, DRAFT)
    value(TITLE, TASK)

    click("Record")
    visible(PROMPT)
    click("Confirm")
    focus(MINUTES)
    value(NOTES, DRAFT)
    value(TITLE, TASK)
    value(MINUTES, "-1")

    enter(MINUTES, "15")
    click("Record")
    visible(PROMPT)
    click("Confirm")
    focus(TITLE)
    value(TITLE, "")
    value(NOTES, "")
    value(MINUTES, "15")
    visible(TASK)
    visible(DRAFT)


def browser_check(root, hug, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
    ):
        for restart in (False, True):
            with web["session"](browser, [hug, "web"], root, ".", 375) as (
                page,
                actions,
            ):

                def visible(text):
                    expect(
                        page.get_by_role("group", name=text)
                        .or_(page.get_by_text(text, exact=False))
                        .first
                    ).to_be_attached()

                def activate(label):
                    # Flutter populates the browser editing client on focus.
                    field = page.get_by_role("textbox", name=label)
                    expect(field).to_be_enabled()
                    if not field.evaluate("(e) => document.activeElement === e"):
                        field.dispatch_event("click")
                    expect(field).to_be_focused()
                    web["frames"](page)
                    return field

                def enter(label, text):
                    field = activate(label)
                    page.keyboard.press("Control+a")
                    page.keyboard.type(text, delay=35)
                    expect(field).to_have_value(text)

                def choose():
                    web["click"](page, STATION)
                    page.get_by_role("menuitem", name="Lathe").dispatch_event("click")

                def check(label):
                    return expect(page.get_by_role("textbox", name=label))

                try:
                    if restart:
                        visible(TASK)
                        visible(DRAFT)
                    else:
                        exercise(
                            lambda name: web["click"](page, name),
                            enter,
                            choose,
                            visible,
                            lambda name: check(name).to_be_focused(),
                            lambda name, text: expect(activate(name)).to_have_value(
                                text
                            ),
                        )
                except Exception:
                    print(page.locator("body").aria_snapshot(), actions)
                    raise
                expected = ["open", "read"]
                if not restart:
                    expected.extend(["record", "record", "read"])
                if actions != expected:
                    raise AssertionError(f"Unexpected actions {actions}")


def native_check(native, hug):
    controls = native["controls"]("org.hugapi.hug_flutter")
    from gi.repository import Atspi

    wait = native["wait"]

    def visible(text):
        wait(
            lambda: any(text in (n.get_name() or "") for n in controls.nodes()),
            text,
        )

    def focus(label):
        wait(lambda: controls.focused(label), f"Focus {label}")

    def value(label, text):
        wait(lambda: controls.value(label) == text, f"Expected {text!r} for {label}")

    def enter(label, text):
        wait(lambda: controls.find("text", label), label)
        if not controls.focused(label):
            controls.tap("text", label)
        focus(label)
        if not Atspi.EditableText.set_text_contents(controls.find("text", label), text):
            raise AssertionError(f"Cannot set {label}")
        value(label, text)

    def click(name):
        controls.tap("button", name)

    def choose():
        click(STATION)
        click("Lathe")

    for restart in (False, True):
        with native["running"](hug, "ui", "."):
            try:
                if restart:
                    visible(TASK)
                    visible(DRAFT)
                else:
                    exercise(click, enter, choose, visible, focus, value)
            except Exception:
                for node in controls.nodes():
                    if node.get_name():
                        print(
                            node.get_role_name(),
                            node.get_name(),
                            [f.value_nick for f in node.get_state_set().get_states()],
                        )
                raise
        wait(lambda: not list(controls.nodes()), "Close workshop")


def check_storage(root, python):
    # Independently inspect the collection after both app processes close.
    subprocess.run(
        [
            python,
            "-IB",
            "-c",
            """
import runpy
(task,) = runpy.run_path("file.py")["_tasks"].recent().items
assert (task.title,task.station,task.minutes,task.notes,task.remind) == (
    "Rebuild hinge","Lathe",15,"Check springs",False
)
assert task.created.tzinfo is not None
""",
        ],
        cwd=root,
        check=True,
        timeout=15,
    )


def stale(root, hug, mode):
    marker = root / "opened"
    (root / "file.py").write_text(
        'from pathlib import Path\nPath("opened").touch()\n'
        + SOURCE.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / "hug.layout.toml").write_text(
        LAYOUT.replace("task.notes", "task.retired"), encoding="utf-8"
    )
    result = subprocess.run(
        [hug, mode, *(["--no-open"] if mode == "web" else []), "."],
        check=False,
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if (
        result.returncode != 2
        or marker.exists()
        or "layout" not in result.stderr.lower()
    ):
        raise AssertionError(
            f"Expected pre-import refusal, got {result.returncode}: {result.stderr}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    commands = args.venv.resolve(strict=True) / "bin"
    hug = commands / "hug"
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(exist_ok=True, parents=True)
    with (
        tempfile.TemporaryDirectory(dir=scratch, prefix="ws-") as folder,
        ExitStack() as stack,
    ):
        scratch = Path(folder)
        if args.native:
            native = runpy.run_path(str(HERE / "native_smoke.py"))
            native["isolate"](scratch, stack)

        def run(folder):
            (folder / "hug.layout.toml").write_text(LAYOUT, encoding="utf-8")
            if args.native:
                with chdir(folder):
                    native_check(native, hug)
            else:
                browser_check(folder, hug, args.chromium)

        root = scratch / "workshop"
        root.mkdir()
        app = root / "file.py"
        app.write_bytes(SOURCE.read_bytes())
        run(root)
        if app.read_bytes() != SOURCE.read_bytes():
            raise AssertionError("Source changed")
        check_storage(root, commands / "python")
        # Repeat with counters in a fresh disposable copy. Instrument only
        # the two handlers, after the unmodified application has passed.
        other = scratch / "counters"
        other.mkdir()
        (other / "file.py").write_text(
            "from pathlib import Path\n"
            + SOURCE.read_text(encoding="utf-8")
            .replace(
                "    _tasks.add(task)",
                '    with Path("calls").open("a") as log: print("record", file=log)\n    _tasks.add(task)',
            )
            .replace(
                "    return list(_tasks",
                '    with Path("calls").open("a") as log: print("read", file=log)\n    return list(_tasks',
            ),
            encoding="utf-8",
        )
        run(other)
        calls = (other / "calls").read_text().splitlines()
        if calls != ["read", "record", "read", "read"]:
            raise AssertionError(
                f"Expected initial read, one write and refresh, then restart: {calls}"
            )
        stale(other, hug, "ui" if args.native else "web")
    print("Reviewed correction, focus, reset, persistence and stale refusal passed.")


if __name__ == "__main__":
    main()

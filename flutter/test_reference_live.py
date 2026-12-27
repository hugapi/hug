"""Exercise authored form references in an isolated installed application.

Run the web check with a Python that provides Playwright and Chromium.
Use system Python and --native for the private KWin and AT-SPI check.
Supply --venv PATH for installed wheels, or --launcher PATH for start.
For a development client, add --runtime /path/to/flutter/runtime.py.
"""

import argparse
import runpy
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import hug


@dataclass
class Project:
    title: str
    internal: str = "hidden canary"


projects = hug.store.sqlite("projects.sqlite3").collection("projects", Project)
ProjectID = Annotated[int, hug.Reference(projects, label="title")]


def create_project(title: str):
    identifier = projects.add(Project(title))
    return f"Created project {identifier}"


def save(project_id: ProjectID, note: str = ""):
    if type(project_id) is not int:
        raise TypeError
    with Path("calls").open("a") as log:
        print(project_id, note, file=log)
    return f"Recorded project {project_id}"


@hug.page("/")
def workshop():
    return hug.column(hug.form(save), hug.form(create_project))


# Test instrumentation. Only the app process records database openings.
if __name__ != "__main__":
    def _audit(event, args):
        if event == "sqlite3.connect" and "projects.sqlite3" in str(args[0]):
            Path("opened").touch()

    sys.addaudithook(_audit)
else:
    if sys.argv[1] == "seed":
        projects.add(Project("Workshop"))
        projects.add(Project("Workshop"))
    elif sys.argv[1] == "retire":
        projects.delete(2, 1)
"""


def exercise(root, python, *, click, enter, visible, keep_draft, no_private):
    def observe():
        no_private()
        if (root / "calls").exists():
            raise AssertionError(
                "Save ran without a valid selection and explicit submit."
            )

    visible("Choose Project Id")
    if (root / "opened").exists():
        raise AssertionError("Opening the form read stored data")
    enter("Note", "retain")
    click("Choose Project Id")
    visible("Workshop · ID 1")
    visible("Workshop · ID 2")
    if not (root / "opened").exists():
        raise AssertionError("Lookup did not reach the instrumented database")
    observe()
    click("Workshop · ID 2")
    visible("Change Project Id")
    keep_draft()

    # A second client retires the exact selected revision before submission.
    subprocess.run(
        [*python, "-IB", "app.py", "retire"], cwd=root, check=True, timeout=15
    )
    click("Save")
    visible("Choose an available record and try again.")
    observe()
    keep_draft()

    enter("Title", "Workbench")
    click("Create Project")
    visible("Created project 3")
    keep_draft()
    click("Change Project Id")
    visible("Workbench · ID 3")
    enter("Search Project Id", "bench")
    click("Search")
    visible("Workbench · ID 3")
    observe()
    click("Workbench · ID 3")
    visible("Change Project Id")
    keep_draft()
    click("Save")
    visible("Recorded project 3")
    if (root / "calls").read_text().splitlines() != ["3 retain"]:
        raise AssertionError("Expected exactly one accepted save with the draft note.")


def browser_check(root, command, python, chromium):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, command, root, "app.py", 375) as (page, actions),
    ):
        lookups = []

        def capture(response):
            request = response.request
            if (
                request.method == "POST"
                and request.post_data_json["action"] == "lookup"
            ):
                lookups.append(response)

        page.on("response", capture)

        def visible(label):
            expect(page.get_by_text(label, exact=True).first).to_be_attached()

        def keep_draft():
            note = page.get_by_role("textbox", name="Note")
            note.dispatch_event("click")
            expect(note).to_be_focused()
            expect(note).to_have_value("retain")

        def no_private():
            expect(page.get_by_text("hidden canary", exact=False)).to_have_count(0)

        exercise(
            root,
            python,
            click=lambda name: web["click"](page, name),
            enter=lambda name, value: web["type_in"](page, name, value),
            visible=visible,
            keep_draft=keep_draft,
            no_private=no_private,
        )
        if any(b"hidden canary" in response.body() for response in lookups):
            raise AssertionError("A non-label field escaped the lookup projection")
        if len(lookups) != 3 or lookups[-1].json()["items"] != [
            {"id": "3", "label": "Workbench"}
        ]:
            raise AssertionError("Expected a single filtered selection")
        if actions != [
            "open",
            "lookup",
            "save",
            "create_project",
            "lookup",
            "lookup",
            "save",
        ]:
            raise AssertionError(f"Unexpected actions {actions}")


def native_check(root, command, python):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")

        def contains(label):
            return any(label in (node.get_name() or "") for node in controls.nodes())

        def visible(label):
            native["wait"](lambda: contains(label), label)

        def enter(label, value):
            if label != "Search Project Id":
                controls.enter(label, value)
                return

            # Opening the chooser already requests focus. Tapping again while
            # Flutter activates the input can dismiss that editing client.
            from gi.repository import Atspi

            def ready():
                field = controls.find("text", label)
                if (
                    field
                    and "EditableText" in field.get_interfaces()
                    and controls.focused(label)
                ):
                    return field

            field = native["wait"](ready, "Editable search control")
            if not Atspi.EditableText.set_text_contents(field, value):
                raise AssertionError("Cannot set search query")
            native["wait"](lambda: controls.value(label) == value, "Search draft")

        def keep_draft():
            native["wait"](lambda: controls.value("Note") == "retain", "lost draft")

        def no_private():
            if contains("hidden canary"):
                raise AssertionError(
                    "A field outside the reference label was displayed."
                )

        with native["running"](*command, "app.py"):
            exercise(
                root,
                python,
                click=lambda name: controls.tap("button", name),
                enter=enter,
                visible=visible,
                keep_draft=keep_draft,
                no_private=no_private,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--launcher", type=Path)
    target.add_argument("--venv", type=Path)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    parser.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    if args.venv:
        commands = args.venv.resolve(strict=True) / "bin"
        python = [commands / "python"]
        cli = [commands / "hug"]
    else:
        start = args.launcher.resolve(strict=True)
        python = [start, "python"]
        cli = [start, "hug"]
    if args.runtime:
        command = [*python, "-IB", args.runtime.resolve(strict=True)]
        if not args.native:
            command.append("--web")
    else:
        command = [*cli, "ui" if args.native else "web"]
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="lookup-") as folder:
        root = Path(folder)
        (root / "app.py").write_text(SOURCE, encoding="utf-8")
        subprocess.run(
            [*python, "-IB", "app.py", "seed"], cwd=root, check=True, timeout=15
        )
        if args.native:
            native_check(root, command, python)
        else:
            browser_check(root, command, python, args.chromium)
    print(
        "No initial lookup. Stale selection refused. New project found and saved once."
    )


if __name__ == "__main__":
    main()

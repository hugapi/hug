"""Use the installed Flutter renderer and scalar row binder on a disposable order.

Use Playwright Python with --chromium PATH or system Python with --native.
Specify the installation using --venv PATH. No personal desktop is needed.
"""

import argparse
import ast
import runpy
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
import hug


@dataclass
class Cut:
    name: str
    count: Annotated[int, hug.Range(ge=1)]
    polish: bool = False
    note: str | None = None


def record(cuts: list[Cut]):
    for item in cuts:
        if type(item) is not Cut or type(item.count) is not int:
            raise TypeError
    order = "|".join(f"{c.name},{c.count},{c.polish},{c.note}" for c in cuts)
    with Path("calls").open("a") as log:
        print(order, file=log)
    return f"Saved {len(cuts)} cuts"
"""
CONDITIONAL = """\
from datetime import date
from pathlib import Path
import hug

@hug.required_if("done", field="note", message="Leave a completion note.")
@hug.not_before("started", field="finished", message="Finish on or after the start.")
def record(started: date, finished: date, done: bool = False, note: str = ""):
    with Path("calls").open("a") as log:
        print(started, finished, done, note, file=log)
    return "Updated session"
"""
ADD = "Add item to Cuts"
TARGET = "file.py:record"


def exercise(root, click, enter, toggle, focus, visible):
    click(ADD)
    focus("Cuts 1 · Name")
    enter("Cuts 1 · Name", "A")
    enter("Cuts 1 · Count", "2")
    toggle("Cuts 1 · Polish")

    click(ADD)
    focus("Cuts 2 · Name")
    enter("Cuts 2 · Name", "B")
    enter("Cuts 2 · Count", "0")
    toggle("Use null for Cuts 2 · Note")
    enter("Cuts 2 · Note", "007")
    click("Record")
    focus("Cuts 2 · Count")
    if (root / "calls").exists():
        raise AssertionError("An invalid order reached the handler.")
    enter("Cuts 2 · Count", "3")
    click("Record")
    visible("Saved 2 cuts")

    # An existing sibling changes index, its selected values should not change.
    click("Remove Cuts 1")
    focus("Cuts 1 · Name")
    click(ADD)
    focus("Cuts 2 · Name")
    enter("Cuts 2 · Name", "B")
    enter("Cuts 2 · Count", "3")
    toggle("Use null for Cuts 2 · Note")
    click("Record")
    visible("Saved 2 cuts")
    lines = (root / "calls").read_text().splitlines()
    if lines != ["A,2,True,None|B,3,False,007", "B,3,False,007|B,3,False,"]:
        raise AssertionError(f"Unexpected calls {lines}")


def conditional(root, click, enter, toggle, focus, visible):
    visible("Finish on or after the start.")
    enter("Started", "2028-02-29")
    enter("Finished", "2028-02-28")
    click("Record")
    focus("Finished")
    enter("Finished", "2028-02-29")
    toggle("Done")
    visible("Leave a completion note.")
    enter("Note", "   ")
    click("Record")
    focus("Note")
    if (root / "calls").exists():
        raise AssertionError("An invalid correction reached the handler.")
    enter("Note", "Complete")
    click("Record")
    visible("Updated session")
    if (root / "calls").read_text().splitlines() != [
        "2028-02-29 2028-02-29 True Complete"
    ]:
        raise AssertionError("Expected a single valid correction.")


def browser_check(root, hug, chrome, check):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chrome) as browser,
        web["session"](browser, [hug, "web"], root, TARGET, 375) as (page, actions),
    ):

        def enter(label, text):
            field = page.get_by_role("textbox", name=label)
            expect(field).to_be_enabled()
            if not field.evaluate("(e) => document.activeElement === e"):
                field.dispatch_event("click")
            expect(field).to_be_focused()
            web["frames"](page)
            page.keyboard.press("Control+a")
            page.keyboard.type(text, delay=35)
            expect(field).to_have_value(text)

        def visible(text):
            expect(
                page.get_by_text(text, exact=False)
                .or_(page.get_by_role("group", name=text))
                .first
            ).to_be_attached()

        try:
            check(
                root,
                click=lambda name: web["click"](page, name),
                enter=enter,
                toggle=lambda name: page.get_by_role(
                    "checkbox", name=name
                ).dispatch_event("click"),
                focus=lambda name: expect(
                    page.get_by_role("textbox", name=name)
                ).to_be_focused(),
                visible=visible,
            )
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise
        if len(actions) != 4 or actions[0] != "open":
            raise AssertionError(actions)


def narrow(root):
    """Resize only the isolated compositor’s disposable application window."""

    def call(path, method, *args):
        return subprocess.check_output(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.kde.KWin",
                "--object-path",
                path,
                "--method",
                method,
                *args,
            ],
            text=True,
            timeout=5,
        )

    script = root / "narrow.js"
    script.write_text(
        """
for (const window of workspace.windowList()) {
    if (window.caption === "Application") {
        window.setMaximize(false, false);
        window.frameGeometry = {x:40, y:40, width:375, height:812};
    }
}
""",
        encoding="utf-8",
    )
    (number,) = ast.literal_eval(
        call("/Scripting", "org.kde.kwin.Scripting.loadScript", script)
    )
    call(f"/Scripting/Script{number}", "org.kde.kwin.Script.run")


def native_check(root, hug, check):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        wait = native["wait"]

        def focus(label):
            wait(lambda: controls.focused(label), f"Focus {label}")

        def enter(label, text):
            def editable():
                node = controls.find("text", label)
                if node and node.get_state_set().contains(Atspi.StateType.ENABLED):
                    return node

            wait(editable, f"Editable {label}")
            if not controls.focused(label):
                controls.tap("text", label)
            focus(label)
            if not Atspi.EditableText.set_text_contents(
                controls.find("text", label), text
            ):
                raise AssertionError(f"Cannot set {label}")
            wait(lambda: controls.value(label) == text, f"Set {label}")

        def visible(text):
            wait(
                lambda: any(text in (n.get_name() or "") for n in controls.nodes()),
                text,
            )

        with native["running"](hug, "ui", TARGET):
            try:
                frame = wait(
                    lambda: controls.find("frame", "Application"), "Application frame"
                )
                visible("Record")
                narrow(root)
                wait(
                    lambda: Atspi.Component.get_size(frame).x == 375, "Resize to 375px"
                )
                check(
                    root,
                    click=lambda name: controls.tap("button", name),
                    enter=enter,
                    toggle=lambda name: controls.tap("check box", name),
                    focus=focus,
                    visible=visible,
                )
                if Atspi.Component.get_size(frame).x != 375:
                    raise AssertionError("Native width changed")
            except Exception:
                print(
                    [
                        (n.get_role_name(), n.get_name())
                        for n in controls.nodes()
                        if n.get_name()
                    ]
                )
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    parser.add_argument("--conditions", action="store_true")
    args = parser.parse_args()
    hug = args.venv.resolve(strict=True) / "bin" / "hug"
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="cuts-") as folder:
        root = Path(folder)
        source, check = (
            (CONDITIONAL, conditional) if args.conditions else (SOURCE, exercise)
        )
        (root / "file.py").write_text(source, encoding="utf-8")
        if args.native:
            native_check(root, hug, check)
        else:
            browser_check(root, hug, args.chromium, check)
    print(
        "Conditional and chronological checks passed."
        if args.conditions
        else "Indexed rejection, correction, deletion and repeated values passed."
    )


if __name__ == "__main__":
    main()

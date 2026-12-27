"""Exercise automatic SQLite paging with an installed Flutter app in Chromium or on an isolated Linux desktop."""

import argparse
import runpy
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from dataclasses import dataclass
from typing import Annotated, Literal
import hug

@dataclass
class Task:
    title: str
    station: str

_tasks = hug.store.sqlite("workshop.sqlite3").collection("tasks", Task)

def _mark(event):
    with open("calls", "a") as log:
        print(event, file=log)

def record(title: Annotated[str, hug.NonEmpty()]):
    _mark("write")
    _tasks.add(Task(title, "Bench"))
    return "Recorded."

def recent(cursor=None, limit=2, *, station: Literal["All", "Bench"]="All") -> hug.Page[Task]:
    _mark(f"{station} {limit} {'first' if cursor is None else 'older'}")
    return _tasks.recent(cursor, limit, where={} if station == "All" else {"station": station})

hug.refresh(recent, after=record)
"""
SEED = """\
for name in ("Plane rail", "Cut oak", "Fit hinge"):
    _tasks.add(Task(name, "Bench"))
_tasks.add(Task("Turn bowl", "Lathe"))
"""
VERIFY = """\
assert [t.title for t in _tasks.recent().items] == [
    "Drill pine", "Turn bowl", "Fit hinge", "Cut oak", "Plane rail"
]
"""


TITLES = ("Plane rail", "Cut oak", "Fit hinge", "Turn bowl", "Drill pine")


def browser_check(root, hug, chromium):
    from playwright.sync_api import sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chromium) as browser,
        web["session"](browser, [hug, "web"], root, ".", 375) as (page, actions),
    ):
        try:
            browser_steps(page, web)
        except Exception:
            print(page.locator("body").aria_snapshot(), actions)
            raise
    assert actions == [
        "open",
        "read",
        "read",
        "read",
        "read",
        "record",
        "read",
        "read",
    ], actions


def browser_steps(page, web):
    from playwright.sync_api import expect

    def click(name):
        web["click"](page, name)

    def choose(old, new):
        click(f"Station · Recent {old}")
        page.get_by_role("menuitem", name=new, exact=True).dispatch_event("click")
        expect(
            page.get_by_role("button", name=f"Station · Recent {new}")
        ).to_be_attached()

    def rows(*visible):
        for title in TITLES:
            result = (
                page.get_by_role("group", name=title)
                .or_(page.get_by_role("cell", name=title))
                .or_(page.get_by_text(title, exact=False))
                .first
            )
            if title in visible:
                expect(result).to_be_attached()
            else:
                expect(result).not_to_be_attached()

    def verify():
        # Flutter only attaches the DOM editing client while the field has focus.
        draft = page.get_by_role("textbox", name="Title")
        draft.dispatch_event("click")
        expect(draft).to_be_focused()
        web["frames"](page)
        expect(draft).to_have_value("Drill pine")

    exercise(
        click,
        choose,
        rows,
        lambda: web["type_in"](page, "Title", "Drill pine"),
        verify,
        lambda label: expect(
            page.get_by_role("button", name=label)
        ).not_to_be_attached(),
    )


def native_check(root, hug):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        wait = native["wait"]

        def click(label):
            controls.tap("button", label)

        def choose(old, new):
            click("Station · Recent")
            click(new)

        def rows(*visible):
            def loaded():
                names = [
                    n.get_name() or ""
                    for n in controls.nodes()
                    if n.get_role_name() != "text"
                ]
                return all(
                    any(t in name for name in names) == (t in visible) for t in TITLES
                )

            wait(loaded, f"Show {visible}")

        with native["running"](hug, "ui", "."):
            try:
                exercise(
                    click,
                    choose,
                    rows,
                    lambda: controls.enter("Title", "Drill pine"),
                    lambda: wait(
                        lambda: controls.value("Title") == "Drill pine",
                        "Draft retained",
                    ),
                    lambda label: wait(
                        lambda: not controls.find("button", label), f"Hide {label}"
                    ),
                )
            except Exception:
                for node in controls.nodes():
                    print(node.get_role_name(), node.get_name())
                raise


def exercise(click, choose, rows, enter, verify, absent):
    rows("Turn bowl", "Fit hinge")
    enter()
    click("Older")
    rows("Cut oak", "Plane rail")
    choose("All", "Bench")
    click("Apply filters · Recent")
    rows("Fit hinge", "Cut oak")
    click("Older")
    rows("Plane rail")
    absent("Older")
    choose("Bench", "All")
    verify()
    click("Record")
    # The applied filter controls the refresh. The pending choice stays a draft.
    rows("Drill pine", "Fit hinge")
    absent("Newest")
    click("Apply filters · Recent")
    rows("Drill pine", "Turn bowl")


def check(root, venv, chromium, native):

    def database(script):
        subprocess.run(
            [venv / "bin/python", "-IB", "-c", SOURCE + script],
            cwd=root,
            check=True,
        )

    source = root / "file.py"
    source.write_text(SOURCE, encoding="utf-8")
    database(SEED)
    hug = venv / "bin/hug"
    if native:
        native_check(root, hug)
    else:
        browser_check(root, hug, chromium)
    calls = (root / "calls").read_text().splitlines()
    assert calls == [
        "All 2 first",
        "All 2 older",
        "Bench 2 first",
        "Bench 2 older",
        "write",
        "Bench 2 first",
        "All 2 first",
    ], calls
    database(VERIFY)
    assert source.read_text(encoding="utf-8") == SOURCE


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        dir=HERE.parent / "target", prefix="history-"
    ) as folder:
        check(Path(folder), args.venv.resolve(strict=True), args.chromium, args.native)
    print(
        "Older rows, changed filters, retained drafts and one refresh verified after a write."
    )

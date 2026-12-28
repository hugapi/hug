"""Verify inert comparison and explicit archive in both installed Flutter hosts.

Use Linux with Playwright, Chromium and an isolated studio launcher with a
sibling app-only launcher. All SQLite records belong to disposable fixtures.
"""

import argparse
import ctypes
import os
import select
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


@contextmanager
def inert(root):
    before = disk_snapshot(root)
    db = root / "projects.sqlite3"
    with ExitStack() as stack:
        if db.name in before:
            libc = ctypes.CDLL(None, use_errno=True)
            fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
            assert fd >= 0
            stack.callback(os.close, fd)
            # IN_OPEN and IN_ACCESS catch reads even without any writes.
            assert libc.inotify_add_watch(fd, os.fsencode(db), 0x20 | 0x01) >= 0
        yield
        if db.name in before:
            assert not select.select([fd], [], [], 0)[0], "Editor opened the store"
    assert disk_snapshot(root) == before


RETIRE = b"""from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import hug

Path("imported").touch()


@dataclass
class Project:
    title: str
    archived: bool = False


projects = hug.store.sqlite("projects.sqlite3").collection("projects", Project)
ProjectID = Annotated[int, hug.Reference(projects, label="title", archived="archived")]


def retire(project: ProjectID):
    projects.update(project, 1, archived=True)
    with Path("submitted").open("a") as log:
        print(project, file=log)
    return "Archived"


@hug.page("/")
def workshop():
    return hug.form(retire, key="archive", button="Archive project", destructive=True)
"""


def seed(app, root):
    subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            """import runpy
d = runpy.run_path("retire.py")
for archived in (False, False, True):
    d["projects"].add(d["Project"]("Bench", archived))
""",
        ],
        check=True,
        cwd=root,
        timeout=15,
    )


def exercise_archive(root, tap, visible, labels):
    visible("Destructive action")
    tap("Choose Project")
    visible("Bench · ID 1")
    visible("Bench · ID 2")
    assert "Bench · ID 3" not in labels()
    tap("Bench · ID 2")
    visible("Change Project")
    calls = root / "submitted"
    for decision in ("Cancel", "Confirm"):
        tap("Archive project")
        visible("This action may permanently remove data. Continue?")
        assert not calls.exists()
        tap(decision)
        if decision == "Cancel":
            visible("Change Project")
            assert "Bench · ID 2" in labels() and not calls.exists()
    visible("Archived")
    assert calls.read_text().splitlines() == ["2"]


def disk_snapshot(root):
    return {f.name: (f.stat().st_mtime_ns, f.read_bytes()) for f in root.iterdir()}


def verify_and_change_schema(app, root):
    subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            """import runpy
store = runpy.run_path("retire.py")["projects"]
rows = [store.get(i) for i in (1, 2, 3)]
assert [(r.revision, r.record.archived) for r in rows] == [(1, False), (2, True), (1, True)]
""",
        ],
        check=True,
        cwd=root,
        timeout=15,
    )
    # A real store now exists. Do not import or migrate it during inspection.
    changed = RETIRE.replace(
        b"    archived: bool", b"    description: str = ''\n    archived: bool"
    )
    changed = changed.replace(b"retire(project:", b"retire(project_id:")
    changed = changed.replace(b"(project,", b"(project_id,")
    (root / "retire.py").write_bytes(changed)


def picker_desktop(launcher, root, tmp):
    from native_smoke import controls, running, wait

    def preview(caption):
        with inert(root):
            os.chdir(root)
            with running(launcher, "hug", "design", "retire.py") as child:
                os.chdir(tmp)
                ui = controls("com.example.hug_studio_flutter")
                ui.tap("button", "Compare page sizes")
                wait(lambda: ui.find("button", "Close page preview"), "Compare pickers")
                time.sleep(0.5)
                names = " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )
                for name in (caption, "Archive project", "Destructive action"):
                    assert names.count(name) == 2, names
                assert "Bench" not in names and "ID 10" not in names
                for name in (caption, "Archive project"):
                    buttons = [
                        n
                        for n in ui.nodes()
                        if n.get_role_name() == "button" and n.get_name() == name
                    ]
                    assert len(buttons) == 2 and not any(
                        n.get_n_actions() for n in buttons
                    ), names
                assert child.poll() is None

    preview("Choose Project")
    assert {file.name: file.read_bytes() for file in root.iterdir()} == {
        "retire.py": RETIRE
    }
    print("Native archive picker and destructive action inert in both panes.")
    app = launcher.with_name("app-only")
    seed(app, root)
    os.chdir(root)
    with running(app, "hug", "ui", "retire.py") as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.4)

        try:
            exercise_archive(
                root, tap, lambda name: wait(lambda: name in labels(), name), labels
            )
        except Exception:
            print(labels()[:1200], flush=True)
            raise
        assert child.poll() is None
    verify_and_change_schema(app, root)
    preview("Choose Project Id")
    print(
        "Independent app retained the selected ID on cancellation and archived only project 2."
    )


def picker(root, browser, launcher):
    from playwright.sync_api import expect
    from rehearse import button, visit
    from rehearse_visual import click, safe

    root.mkdir()
    (root / "retire.py").write_bytes(RETIRE)

    def preview(caption):
        with (
            inert(root),
            visit(
                browser,
                root,
                [launcher, "hug", "design", "--web", "--no-open", "retire.py"],
            ) as page,
        ):
            page.set_viewport_size({"width": 1630, "height": 1560})
            click(page, "Compare page sizes")
            expect(button(page, "Close page preview")).to_be_enabled()
            snapshot = safe(page)
            assert (
                snapshot.count("Destructive action") == 2
                and "Bench" not in snapshot
                and "ID 10" not in snapshot
            ), snapshot
            for name in (caption, "Archive project"):
                controls = button(page, name)
                expect(controls).to_have_count(2)
                for control in controls.all():
                    expect(control).to_be_disabled()

    preview("Choose Project")
    assert {file.name: file.read_bytes() for file in root.iterdir()} == {
        "retire.py": RETIRE
    }
    app = launcher.with_name("app-only")
    seed(app, root)
    with visit(browser, root, [app, "hug", "web", "--no-open", "retire.py"]) as page:
        exercise_archive(
            root,
            lambda name: button(page, name).click(),
            lambda name: expect(
                page.get_by_text(name, exact=True)
                .or_(page.get_by_label(name, exact=True))
                .first
            ).to_be_attached(),
            lambda: safe(page),
        )

    verify_and_change_schema(app, root)
    preview("Choose Project Id")


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        picker_desktop(launcher, root, tmp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            (Path(folder) / "retire.py").write_bytes(RETIRE)
            sandbox(launcher, folder, scenario="archive")

        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
            browser = client.chromium.launch()
            try:
                picker(Path(directory) / "archive", browser, launcher)
            finally:
                browser.close()
        print("Both hosts reopened the changed schema without opening SQLite.")

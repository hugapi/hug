"""Promote two saved forms to linked public pages in a private Linux desktop.

Pass a disposable studio test launcher with its app-only sibling.
"""

import argparse
import os
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path("/projects")

ACTIONS = b"""from pathlib import Path as _Path

def _trace(label):
    with _Path("trace").open("a") as log:
        print(label, file=log)

_trace("import")


def price(*, sheets: int):
    _trace("price")
    return f"{sheets * 3} credits"


def stock(*, paper: str):
    _trace("stock")
    return f"Paper: {paper}"
"""
PRESENTATION = b'[stock]\r\nbutton = "Check paper stock" # keep this comment\r\ntitle = "Module stock only"\r\n'
LAYOUT = b"""[visual."actions.py"]
version = 1
blocks = [
  {id="intro", kind="heading", text="Print shop"},
  {id="about", kind="text", text="Estimate a short run."},
  {id="estimate", kind="tool", target="actions.py:price"},
  {id="supplies", kind="tool", target="actions.py:stock"},
]
"""


def labels(ui):
    return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())


def promote(launcher, tmp):
    from native_smoke import close_window, controls, running, wait

    module, layout, page = (
        ROOT / name for name in ("actions.py", "hug.layout.toml", "app.py")
    )
    original = {
        module: ACTIONS,
        layout: LAYOUT,
        ROOT / "actions.hug.toml": PRESENTATION,
    }
    for path, data in original.items():
        path.write_bytes(data)

    def unchanged(saved=None):
        expected = original if saved is None else {**original, page: saved}
        assert {p: p.read_bytes() for p in ROOT.iterdir()} == expected

    os.chdir(ROOT)
    with running(launcher, "hug", "design", ".") as child:
        os.chdir(tmp)
        ui = controls("com.example.hug_studio_flutter")

        def tap(label, role="button"):
            ui.tap(role, label)
            time.sleep(0.34)

        def check(label):
            wait(lambda: label in labels(ui), label)

        def approve(before=None):
            wait(lambda: ui.find("check box", "I reviewed"), "Approval required")
            assert not ui.find("button", "Save changes").get_n_actions()
            unchanged(before)
            tap("I reviewed", "check box")
            unchanged(before)
            tap("Save changes")
            wait(lambda: not ui.find("button", "Save changes"), "Review closed")

        try:
            tap("Copy forms to page")
            pid = next(ui.nodes()).get_process_id()
            check("Anyone who reaches the page can invoke price, stock from actions.py")
            check("saved button captions")
            check("default field order")
            unchanged()
            tap("Set up page")
            tap("Add linked page")
            tap("Destination title", "text")
            ui.enter("Destination title", "Supplies")
            check("Uses /supplies")
            item = "Item 4 · form · stock"
            wait(
                lambda: (node := ui.find("check box", item)) and node.get_n_actions(),
                item,
            )
            tap(item, "check box")
            check("On Supplies")
            tap("Review Python")
            check("All listed pages and navigation links will be public")
            check("No sign-in is required")
            check("anyone can submit")
            check("actions.py:stock")
            check("actions.py:price")
            check("Check paper stock")
            approve()
            wait(
                lambda: page.exists() and ui.find("button", "Undo"),
                "Saved linked pages",
            )
            saved = page.read_bytes()
            assert saved.count(b"hug.form(") == 2 and saved.count(b"@hug.page(") == 2
            assert saved.count(b"Check paper stock") == 1
            assert b"Module stock only" not in saved
            unchanged(saved)
            tap("Undo")
            approve(saved)
            wait(
                lambda: not page.exists() and ui.find("button", "Redo"),
                "Remove pages only",
            )
            unchanged()
            tap("Redo")
            approve()
            wait(lambda: page.exists() and ui.find("button", "Undo"), "Restore pages")
            unchanged(saved)
        except Exception:
            print(labels(ui)[-3000:], flush=True)
            raise
        time.sleep(0.85)
        close_window(pid)
        assert child.wait(timeout=10) == 0
    unchanged(saved)
    return saved


def exercise(app, tmp, saved):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(app, "hug", "ui", "app.py") as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")
        try:
            for label, value, action, result in (
                ("Sheets", "6", "Price", "18 credits"),
                ("Paper", "Oak", "Check paper stock", "Paper: Oak"),
            ):
                if label == "Paper":
                    ui.tap("button", "Supplies")
                wait(lambda label=label: ui.find("text", label), label)
                assert not ui.find("text", "Paper" if label == "Sheets" else "Sheets")
                assert "Module stock only" not in labels(ui)
                ui.enter(label, value)
                time.sleep(0.35)
                ui.tap("button", action)
                wait(lambda result=result: result in labels(ui), result)
            ui.tap("button", "Home")
            wait(lambda: ui.find("text", "Sheets"), "Home form")
        except Exception:
            print(labels(ui)[-2400:], flush=True)
            raise
        time.sleep(0.8)
        close_window(next(ui.nodes()).get_process_id())
        assert child.wait(timeout=10) == 0
    assert (ROOT / "trace").read_text().splitlines() == ["import", "price", "stock"]
    for name, expected in (
        ("actions.py", ACTIONS),
        ("actions.hug.toml", PRESENTATION),
        ("hug.layout.toml", LAYOUT),
        ("app.py", saved),
    ):
        assert (ROOT / name).read_bytes() == expected


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        saved = promote(launcher, tmp)
        exercise(launcher.with_name("app-only"), tmp, saved)
    print(
        "Reviewed public access, saved linked forms and the explicit button caption, reversed and restored exact files without imports, then ran both actions independently."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(launcher, folder, scenario="multi_bind")

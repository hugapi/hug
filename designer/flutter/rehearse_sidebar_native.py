"""Search grouped tools in private Linux studio and the separately installed app.

Run using the same interpreter as rehearse_sidebar.py for the shared fixture.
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


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        ui = controls("com.example.hug_studio_flutter")
        from gi.repository import Atspi

        initial = {f: f.read_bytes() for f in ROOT.iterdir()}

        def matching(role, name):
            return [
                n
                for n in ui.nodes()
                if n.get_role_name() == role
                and " ".join((n.get_name() or "").split()) == name
            ]

        def count(name, number):
            wait(lambda: len(matching("button", name)) == number, f"{number} {name}")

        def tap(node):
            actions = [node.get_action_name(i) for i in range(node.get_n_actions())]
            assert node.do_action(actions.index("Tap"))
            time.sleep(0.22)

        def search(index, query):
            def entry():
                return matching("text", "Search tools")[index]

            tap(entry())
            wait(
                lambda: entry().get_state_set().contains(Atspi.StateType.FOCUSED),
                "Search focus",
            )
            assert Atspi.EditableText.set_text_contents(entry(), query)
            wait(lambda: Atspi.Text.get_text(entry(), 0, -1) == query, "Query")

        if b'kind="column"' in initial[ROOT / "hug.layout.toml"]:
            desk = "Visitor desk Front desk / log_visit"
            orders = "Inspect Order Other tools / inspect_order"
            for verb, panes in (("design", 2), ("ui", 1)):
                os.chdir(ROOT)
                executable = launcher if panes == 2 else launcher.with_name("app-only")
                with running(executable, "hug", verb, "workshop.py") as child:
                    os.chdir(tmp)
                    if panes == 1:
                        ui = controls("org.hugapi.hug_flutter")
                    count(desk, panes)
                    count(orders, panes)
                    for term in ("Material", "Warehouse", "check_stock"):
                        search(0, term)
                        count(orders, panes - 1)
                        count(desk, panes)
                    if panes == 2:
                        search(1, "Material")
                        count(desk, 1)
                        search(1, "Stock code")
                        count(desk, 2)
                        search(1, "")
                    for term in ("Ledger", "Birch"):
                        search(0, term)
                        count(desk, panes - 1)
                        count(orders, panes - 1)
                    search(0, "Other tools")
                    count(orders, panes)
                    count(desk, panes - 1)
                    close_window(next(ui.nodes()).get_process_id())
                    assert child.wait(timeout=10) == 0
                if panes == 1:
                    initial[ROOT / "imports"] = b"i"
                assert {f: f.read_bytes() for f in ROOT.iterdir()} == initial
            print("Native grouped search verified across studio and app.")
            return

        guest = "Guest book Front desk / log_visit"
        stock = "Shelf report Warehouse / check_stock"
        os.chdir(ROOT)
        with running(launcher, "hug", "design", "workshop.py") as child:
            os.chdir(tmp)
            try:
                wait(lambda: len(matching("text", "Search tools")) == 2, "Two panes")
                count(guest, 2)
                count(stock, 2)
                for pane in (0, 1):
                    search(pane, "reconcile")
                    count(stock, 1)
                    count(guest, 1)
                    wait(
                        lambda: any(
                            n.get_name() == "No matching tools" for n in ui.nodes()
                        ),
                        "Hidden",
                    )
                    search(pane, "Warehouse")
                    count(stock, 2)
                    count(guest, 1)
                    count("Select Field visitor", 2)
                    tap(matching("button", stock)[pane])
                    count("Select Field item", 2)
                    count("Select Field visitor", 0)
                    count("Clear tool search", 1)
                    tap(matching("button", "Clear tool search")[0])
                    count("Clear tool search", 0)
                    count(guest, 2)
                    tap(matching("button", guest)[1 - pane])
                    count("Select Field visitor", 2)
                    count("Select Field item", 0)
            except Exception:
                print(
                    [
                        (n.get_role_name(), n.get_name())
                        for n in ui.nodes()
                        if n.get_name()
                    ][-70:],
                    flush=True,
                )
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        assert {f: f.read_bytes() for f in ROOT.iterdir()} == initial
        print(
            "Both native previews synchronized without importing the module.",
            flush=True,
        )

        os.chdir(ROOT)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "workshop.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            count(guest, 1)
            count(stock, 1)
            assert "reconcile" not in " ".join(n.get_name() or "" for n in ui.nodes())
            ui.enter("Visitor (required)", "Sam")
            search(0, "Warehouse")
            count(guest, 0)
            tap(matching("button", stock)[0])
            ui.enter("Material (required)", "Oak")
            search(0, "Front desk")
            count(stock, 0)
            tap(matching("button", guest)[0])
            wait(
                lambda: ui.value("Visitor (required)") == "Sam", "First draft retained"
            )
            search(0, "material")
            count(guest, 0)
            tap(matching("button", stock)[0])
            wait(
                lambda: ui.value("Material (required)") == "Oak",
                "Second draft retained",
            )
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        print("Independent native app kept both drafts without submitting.")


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
        from rehearse_sidebar import check, fixture, nested_fixture

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            fixture(root)
            sandbox(launcher, folder, scenario="sidebar")
            check(root, launched=True)

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            nested_fixture(Path(folder))
            sandbox(launcher, folder, scenario="sidebar")

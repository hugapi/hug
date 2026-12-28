"""Turn a manual reader into a reviewed connection, then run it on private KWin."""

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

SOURCE = b"""from dataclasses import dataclass
from pathlib import Path


def _trace(event):
    with Path("trace").open("a") as log:
        print(event, file=log)


_trace("import")


@dataclass
class Record:
    label: str


_parts = [Record("Hinge")]


def store(label: str) -> str:
    _trace("write " + label)
    _parts.append(Record(label))
    return "Stored"


def stock() -> list[Record]:
    # A bounded read, with no direct list projection.
    _trace("read")
    if Path("interrupt").exists():
        raise RuntimeError("private-example")
    return _parts[-5:]
""".replace(b"\n", b"\r\n")
EDGE = "hug.refresh(stock, after=store)"
LINKED = (
    SOURCE.replace(
        b"from pathlib import Path\r\n", b"from pathlib import Path\r\nimport hug\r\n"
    )
    + EDGE.encode()
    + b"\r\n"
)


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        source = root / "parts.py"
        source.write_bytes(SOURCE)

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def click(name, role="button"):
            ui.tap(role, name)
            time.sleep(0.32)

        def close():
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0

        def check(expected):
            assert set(root.iterdir()) == {source} and source.read_bytes() == expected

        os.chdir(root)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def approve(button, before, after):
                wait(lambda: ui.find("button", button), button)
                wait(lambda: EDGE in labels(), "Exact Python edge")
                check(before)
                if button == "Save changes":
                    assert "Call stock when shown" in labels()
                assert "Review refresh connections" in labels()
                assert not ui.find("button", button).get_n_actions(), button
                click("I reviewed the Python and reader calls.", "check box")
                check(before)
                click(button)
                wait(lambda: source.read_bytes() == after, "Reviewed Python")
                check(after)
                wait(lambda: not ui.find("button", button), "Close review")

            try:
                manual = "Sample result · No refresh link detected"
                automatic = "Sample result · App calls reader when shown"
                wait(lambda: manual in labels(), "Manual sample")
                click("Select Store")
                click("Refresh connections")
                wait(lambda: "Read stock" in labels(), "Manual reader")
                click("After store succeeds", "check box")
                click("Review Python")
                approve("Save changes", SOURCE, LINKED)
                wait(lambda: automatic in labels(), "Automatic sample")
                click("Undo")
                approve("Undo Python", LINKED, SOURCE)
                wait(lambda: manual in labels(), "Manual sample after undo")
                click("Redo")
                approve("Redo Python", SOURCE, LINKED)
                click("Select Store")
                wait(
                    lambda: (
                        "Declared reader · calls stock after success while visible."
                        in labels()
                    ),
                    "Linked reader",
                )
            except Exception:
                print(labels()[-2400:], source.read_bytes()[-140:], flush=True)
                raise
            close()
        check(LINKED)

        trace = root / "trace"
        os.chdir(root)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            try:
                wait(lambda: "Label, Hinge" in labels(), "Initial stock")
                assert trace.read_text().splitlines() == ["import", "read"]
                ui.enter("Label", "Latch")
                interrupt = root / "interrupt"
                interrupt.touch()
                click("Store")
                wait(
                    lambda: (
                        "Stored" in labels() and "Could not read entries" in labels()
                    ),
                    "Committed write with failed stock refresh",
                )
                assert "private-example" not in labels()
                assert ui.value("Label") == "Latch"
                committed = ["import", "read", "write Latch", "read"]
                assert trace.read_text().splitlines() == committed

                ui.enter("Label", "Handle")
                assert "Could not read entries" in labels()
                assert trace.read_text().splitlines() == committed
                interrupt.unlink()
                click("Refresh")
                wait(
                    lambda: (
                        "Could not read entries" not in labels()
                        and "Label, Latch" in labels()
                        and "Label, Hinge" in labels()
                    ),
                    "Stock after read-only retry",
                )
                assert ui.value("Label") == "Handle"
            except Exception:
                print(labels()[-1200:], flush=True)
                raise
            close()
        assert trace.read_text().splitlines() == [*committed, "read"]
        assert source.read_bytes() == LINKED
        print(
            "Verified native reader declaration, exact Python undo/redo, one write, failed refresh and read-only retry with draft preserved."
        )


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
            sandbox(launcher, folder, scenario="refresh")
            assert (Path(folder) / "parts.py").read_bytes() == LINKED

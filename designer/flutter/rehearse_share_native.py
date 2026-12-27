"""Share a table view and detach it without sharing data, in private KWin."""

import argparse
import os
import socket
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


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
        data = source.read_bytes()
        layout = root / "hug.layout.toml"
        before = layout.read_bytes()
        detach = (
            "result_sources" in tomllib.loads(before.decode())["visual"][source.name]
        )

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def finish():
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0

        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            try:
                ui.tap("button", "Select Reserved result")
                if detach:
                    ui.tap("button", "Detach and keep appearance")
                    wait(lambda: ui.find("button", "Use another result view"), "Detach")
                else:
                    ui.tap("button", "Use another result view")
                    ui.tap("button", "Follow stock")
                    wait(
                        lambda: ui.find("button", "Detach and keep appearance"),
                        "Follow",
                    )
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                assert layout.read_bytes() == before and set(root.iterdir()) == {
                    layout,
                    source,
                }
                review = labels()
                assert "result_sources" in review and "parts.py:reserved" in review, (
                    review
                )
                assert "Hinge" not in review and "Latch" not in review
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_bytes() != before, "Save")
            except Exception:
                print(labels()[-2300:], flush=True)
                raise
            finish()
        assert set(root.iterdir()) == {source, layout} and source.read_bytes() == data

        # Exercise exactly what was approved. Keep runtime effects out of the editor folder.
        project = Path(tmp) / "app"
        project.mkdir()
        (project / source.name).write_bytes(data)
        saved = layout.read_bytes()
        (project / layout.name).write_bytes(saved)
        os.chdir(project)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")

            def both():
                text = labels()
                return (
                    "Label, Hinge Units, 7" in text and "Label, Latch Units, 3" in text
                )

            try:
                wait(both, "Both tables")
                text = labels()
                assert (
                    "Search this page · Stock" in text
                    and "Search this page · Reserved" in text
                    and "Cabinet" not in text
                    and "Locker" not in text
                ), text
                ui.enter("Search this page · Stock", "not-present")
                wait(
                    lambda: "No matches on this page." in labels(),
                    "First result filters locally",
                )
                filtered = labels()
                assert (
                    "Label, Hinge" not in filtered
                    and "Label, Latch Units, 3" in filtered
                ), filtered
                ui.tap("button", "Clear search")
                wait(both, "Both tables restored")
            except Exception:
                print(labels()[-1800:], flush=True)
                raise
            finish()
        log = (project / "trace").read_text().splitlines()
        assert log[0] == "import" and sorted(log[1:]) == ["reserved", "stock"], log
        assert (project / source.name).read_bytes() == data
        assert (project / layout.name).read_bytes() == saved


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
        from rehearse_share import LAYOUT, MODULE, RESERVED, SOURCE, STOCK

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            source = root / MODULE
            source.write_bytes(SOURCE)
            layout = root / "hug.layout.toml"
            layout.write_bytes(LAYOUT)
            for detach in (False, True):
                sandbox(launcher, folder, scenario="share")
                assert (
                    set(root.iterdir()) == {source, layout}
                    and source.read_bytes() == SOURCE
                )
                expected = tomllib.loads(LAYOUT.decode())
                visual = expected["visual"][MODULE]
                if detach:
                    visual["results"][RESERVED] = visual["results"][STOCK]
                else:
                    visual["result_sources"] = {RESERVED: STOCK}
                assert tomllib.loads(layout.read_text()) == expected
                if detach:
                    assert layout.read_bytes().startswith(
                        LAYOUT.split(b"results = ")[0]
                    )
                else:
                    assert layout.read_bytes() == LAYOUT.replace(
                        b"version = 1",
                        b'result_sources = { "parts.py:reserved" = "parts.py:stock" }\nversion = 1',
                    )
        print(
            "Verified following and detaching a table, independent filtering and one read per reader on Linux."
        )

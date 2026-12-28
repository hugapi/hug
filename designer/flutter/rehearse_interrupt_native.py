"""Rehearse interrupted sketch creation and undo on a disposable Linux desktop.

Supply an installed test launcher with its own sibling start-env directory.
Requires bubblewrap, KWin, AT-SPI and system Python with GI.
"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sandbox(launcher, projects, *, scenario="interrupt", chromium=None):
    environment = launcher.with_name("start-env")
    assert not environment.is_symlink() and (environment / "pyvenv.cfg").is_file()
    mounts = []
    for path, destination in [
        (launcher, launcher),
        (environment, environment),
        (HERE / "rehearse_interrupt_native.py", "/trial/rehearse_interrupt_native.py"),
        (HERE / "rehearse_interrupt.py", "/trial/rehearse_interrupt.py"),
        (
            HERE / "rehearse_connections_native.py",
            "/trial/rehearse_connections_native.py",
        ),
        (HERE / "fixtures/activities.py", "/trial/activities.py"),
        (HERE.parents[1] / "examples/board/board.py", "/trial/board.py"),
        (HERE / "fixtures/layer_move.toml", "/trial/layer_move.toml"),
        (HERE.parents[1] / "flutter/native_smoke.py", "/trial/native_smoke.py"),
    ]:
        mounts.extend(["--ro-bind", path, destination])
    script = {
        "terminal": "rehearse_terminal.py",
        "interrupt": "rehearse_interrupt_native.py",
        "connections": "rehearse_connections_native.py",
        "linked": "rehearse_linked_native.py",
        "replica": "rehearse_replica_native.py",
        "unique": "rehearse_unique_native.py",
        "multi": "rehearse_multi_native.py",
        "membership": "rehearse_membership_native.py",
        "module_choices": "rehearse_module_choices_native.py",
        "module_choices_cross": "rehearse_module_choices_cross.py",
        "detach": "rehearse_detach_native.py",
        "multi_bind": "rehearse_multi_bind_native.py",
        "promote_pair": "rehearse_promote_pair.py",
        "promote": "rehearse_promote_native.py",
        "move": "rehearse_move_native.py",
        "measure": "rehearse_measure_native.py",
        "search": "rehearse_search_native.py",
        "sidebar": "rehearse_sidebar_native.py",
        "workshop_targets": "rehearse_workshop_targets_native.py",
        "custom": "rehearse_custom_native.py",
        "decimals": "rehearse_decimals_native.py",
        "share": "rehearse_share_native.py",
        "snapshot": "rehearse_snapshot.py",
        "refresh": "rehearse_refresh_native.py",
        "collection_bind": "rehearse_collection_bind_native.py",
        "caption": "rehearse_caption_native.py",
        "storage": "rehearse_storage_native.py",
        "data": "rehearse_data_native.py",
        "input_link": "rehearse_input_link_native.py",
        "copy": "rehearse_copy_native.py",
        "table_events": "rehearse_table_events_native.py",
        "navigation": "rehearse_navigation_native.py",
        "guarded_navigation": "rehearse_guarded_navigation.py",
        "section_routes": "rehearse_section_routes_native.py",
        "page_compare": "rehearse_page_compare_native.py",
        "archive": "rehearse_archive.py",
        "page_styles": "rehearse_page_styles_native.py",
        "keyed_styles": "rehearse_keyed_styles_native.py",
        "website": "rehearse_website_native.py",
        "page_run": "rehearse_page_run_native.py",
        "numeric_focus": "rehearse_numeric_focus_native.py",
        "section_focus": "rehearse_section_focus_native.py",
        "shared_child": "rehearse_shared_child_native.py",
        "shared_cross": "rehearse_shared_child_cross.py",
        "adaptive_run": "rehearse_adaptive_run_native.py",
        "cross_run": "rehearse_cross_run.py",
        "sqlite": "rehearse_sqlite_native.py",
        "projection": "rehearse_projection_native.py",
        "select": "rehearse_select_native.py",
        "resize": "rehearse_resize_native.py",
        "geometry": "rehearse_geometry_native.py",
        "combined": "rehearse_combined_native.py",
        "decorative": "rehearse_decorative_native.py",
        "repeat_moves": "rehearse_repeat_moves_native.py",
        "media_section": "rehearse_media_section_native.py",
    }[scenario]
    if scenario in {
        "terminal",
        "decorative",
        "guarded_navigation",
        "repeat_moves",
        "media_section",
        "combined",
        "geometry",
        "resize",
        "search",
        "sidebar",
        "workshop_targets",
        "custom",
        "decimals",
        "share",
        "snapshot",
        "refresh",
        "caption",
        "select",
        "sqlite",
        "projection",
        "linked",
        "replica",
        "unique",
        "multi",
        "membership",
        "module_choices",
        "module_choices_cross",
        "detach",
        "multi_bind",
        "promote_pair",
        "promote",
        "move",
        "measure",
        "storage",
        "data",
        "input_link",
        "copy",
        "table_events",
        "navigation",
        "section_routes",
        "page_compare",
        "archive",
        "page_styles",
        "keyed_styles",
        "website",
        "page_run",
        "numeric_focus",
        "section_focus",
        "shared_child",
        "shared_cross",
        "adaptive_run",
        "cross_run",
        "collection_bind",
    }:
        mounts.extend(["--ro-bind", HERE / script, f"/trial/{script}"])
    if scenario in {"decorative", "adaptive_run", "cross_run"}:
        mounts.extend(
            [
                "--ro-bind",
                HERE / "fixtures/linked_style.toml",
                "/trial/linked_style.toml",
            ]
        )
    if scenario == "repeat_moves":
        mounts.extend(
            ["--ro-bind", HERE / "fixtures/linked_tabs.toml", "/trial/linked_tabs.toml"]
        )
    if scenario in {
        "archive",
        "repeat_moves",
        "decorative",
        "guarded_navigation",
        "media_section",
        "combined",
        "geometry",
        "resize",
        "select",
        "sqlite",
        "projection",
        "search",
        "sidebar",
        "workshop_targets",
        "custom",
        "decimals",
        "share",
        "snapshot",
        "refresh",
        "caption",
        "linked",
        "replica",
        "unique",
        "multi",
        "membership",
        "detach",
        "multi_bind",
        "promote_pair",
        "promote",
        "move",
    }:
        for name in ("app-only", "app-only-env"):
            path = launcher.with_name(name)
            assert path.exists() and not path.is_symlink()
            mounts.extend(["--ro-bind", path, path])
    if scenario in {
        "adaptive_run",
        "cross_run",
        "section_focus",
        "shared_child",
        "shared_cross",
        "numeric_focus",
        "module_choices",
        "module_choices_cross",
    }:
        mounts.extend(
            [
                "--ro-bind",
                HERE / "rehearse_page_run_native.py",
                "/trial/rehearse_page_run_native.py",
            ]
        )
    if scenario in {"module_choices", "module_choices_cross"} and chromium is not None:
        for name in (
            "rehearse",
            "rehearse_visual",
            "rehearse_project_browser",
            "rehearse_module_choices",
        ):
            mounts.extend(["--ro-bind", HERE / f"{name}.py", f"/trial/{name}.py"])
    if scenario == "terminal" and chromium is not None:
        for name in ("rehearse", "rehearse_visual"):
            mounts.extend(["--ro-bind", HERE / f"{name}.py", f"/trial/{name}.py"])
    if scenario == "shared_cross":
        for name in ("rehearse", "rehearse_visual", "rehearse_shared_child_native"):
            mounts.extend(["--ro-bind", HERE / f"{name}.py", f"/trial/{name}.py"])
    if scenario in {"cross_run", "section_focus", "numeric_focus"}:
        helpers = (
            ("rehearse_numeric_page",)
            if scenario != "section_focus"
            else ("rehearse_correction", "rehearse_section_focus")
        )
        for name in ("rehearse", "rehearse_visual", *helpers):
            mounts.extend(["--ro-bind", HERE / f"{name}.py", f"/trial/{name}.py"])
    if scenario in {"page_run", "cross_run", "section_focus", "numeric_focus"} or (
        scenario
        in {
            "adaptive_run",
            "shared_child",
            "shared_cross",
            "module_choices",
            "module_choices_cross",
            "terminal",
        }
        and chromium is not None
    ):
        import greenlet
        import playwright

        assert chromium.name == "chrome-headless-shell" and chromium.is_file()
        for path, target in [
            (chromium.parent, "/trial/headless"),
            (Path(greenlet.__file__).parent, "/trial/greenlet"),
            (Path(playwright.__file__).parent, "/trial/playwright"),
            (Path(sys.executable).resolve(), "/trial/python"),
        ]:
            mounts.extend(["--ro-bind", path, target])
    if scenario == "projection":
        mounts.extend(
            [
                "--ro-bind",
                HERE / "projection_fixture.py",
                "/trial/projection_fixture.py",
            ]
        )
    if scenario in {"geometry", "resize"}:
        mounts.extend(
            ["--ro-bind", HERE / "fixtures/proportions.toml", "/trial/proportions.toml"]
        )
    # fmt: off
    subprocess.run(
        [
            "bwrap",
            "--unshare-all", "--new-session", "--die-with-parent", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
            "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/lib", "/lib", "--ro-bind", "/etc", "/etc",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run", "--tmpfs", "/var",
            *mounts,
            "--bind",
            projects,
            "/projects",
            "--chdir", "/tmp", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp",
            "--setenv", "LANG", "C.UTF-8", "--", "/usr/bin/python3", "-IB",
            f"/trial/{script}",
            launcher,
        ],
        timeout=150 if scenario in {"adaptive_run", "numeric_focus", "section_focus"} else 100,
        check=True,
    )
    # fmt: on


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists() and not Path("/dev/snd").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    sys.path.insert(0, str(HERE))
    from native_smoke import close_window, controls, isolate, running, wait
    from rehearse_interrupt import ask, editor, installed, interrupted, reviewed

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        base = Path(tmp)
        isolate(base, stack)
        command = installed(launcher, base)
        clean = base / "clean"
        clean.mkdir()
        with editor(command, clean) as child:
            assert ask(child, reviewed(child))["saved"]
        ui = controls("com.example.hug_studio_flutter")

        def labels():
            return [node.get_name() or "" for node in ui.nodes()]

        for undo in (False, True):
            with interrupted(
                command,
                Path("/projects") / ("undo" if undo else "create"),
                clean,
                undo,
                "flutter_native",
            ) as (root, marker, restore):
                os.chdir(root)
                with running(launcher, "hug", "design", ".") as child:
                    os.chdir(base)
                    wait(
                        lambda: marker.name in "\n".join(labels()),
                        "Missing recovery marker",
                    )
                    assert "Review interrupted saves" in labels()
                    assert not {"Run app", "Save changes", "Canvas"} & set(labels())
                    pid = next(ui.nodes()).get_process_id()
                    restore()
                    ui.tap("button", "Refresh from disk")
                    wait(
                        lambda: (
                            "Review interrupted saves" not in labels()
                            and "Run app" in labels()
                            and "Create Activity" in labels()
                        ),
                        "Recovery did not clear",
                    )
                    ui.tap("button", "Canvas")

                    wait(
                        lambda: (
                            {
                                "Close canvas",
                                "Implement create_activity",
                                "Select Activities result",
                            }
                            <= set(labels())
                        ),
                        "Missing restored sketch",
                    )
                    # Exercise settled recovery. Closing during a Flutter route
                    # transition is a separate native shutdown race.
                    time.sleep(0.8)
                    close_window(pid)
                    status = child.wait(timeout=10)
                    assert status == 0, status
    print("Installed desktop recovery preserved edits and cleared both interruptions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            sandbox(launcher, projects)


if __name__ == "__main__":
    main()

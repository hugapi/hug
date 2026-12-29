"""Author a scoped stylesheet on private Linux, then verify app-only HTML."""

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


def desktop(launcher, css, consent):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    root = Path("/projects")
    source = {p: p.read_bytes() for p in root.iterdir()}
    settings = root / "app.hug.toml"
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        os.chdir(root)
        with running(launcher, "hug", "design", "app.py") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tap(label, role="button"):
                ui.tap(role, label)
                time.sleep(0.35)

            def labels():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def approve(action, present):
                tap(action)
                wait(lambda: "Review website CSS" in labels(), "review")
                text = labels()
                for item in (
                    "Resource loads · None",
                    "quote · /",
                    "packing · /packing",
                ):
                    assert item in text, item
                if present:
                    assert ".hug.composed main" in text
                assert not ui.find("button", "Save changes").get_n_actions()
                assert settings.exists() != present
                tap(consent, "check box")
                tap("Save changes")
                wait(lambda: settings.exists() == present, "stylesheet transaction")
                wait(lambda: ui.find("button", "Website CSS"), "editor")
                assert all(path.read_bytes() == data for path, data in source.items())
                assert not (root / "imported").exists()

            try:
                tap("Website CSS")
                ui.enter(
                    "Scoped CSS", 'p { background-image: url("/unexpected.png"); }'
                )
                tap("Review CSS")
                wait(lambda: "URLs" in labels(), "asset refusal")
                assert not ui.find("button", "Save changes") and not settings.exists()
                ui.enter("Scoped CSS", css)
                approve("Review CSS", True)
                saved = settings.read_bytes()
                approve("Undo", False)
                approve("Redo", True)
                assert settings.read_bytes() == saved
                tap("Website CSS")
                assert ui.value("Scoped CSS") == css
            except Exception:
                print(labels()[-1800:], flush=True)
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Run with Linux and assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher, *Path("/projects/.review").read_text().splitlines())
    else:
        from rehearse_interrupt_native import sandbox
        from rehearse_website import (
            CONSENT,
            CSS,
            SETTINGS,
            SOURCE,
            fixture,
            sync_playwright,
            visit,
            website,
            without_styles,
        )

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            files = fixture(root)
            (root / ".review").write_text(CSS + "\n" + CONSENT)
            sandbox(launcher, folder, scenario="website")
            assert not (root / "imported").exists()
            assert tomllib.loads((root / SETTINGS).read_text()) == {
                "_html": {"version": 1, "css": CSS}
            }
            assert all(
                (root / name).read_bytes() == content for name, content in files.items()
            )
            with (
                sync_playwright() as client,
                client.chromium.launch() as browser,
                visit(
                    browser,
                    root,
                    [
                        launcher.with_name("app-only"),
                        "hug",
                        "web",
                        "--html",
                        "--no-open",
                        SOURCE,
                    ],
                ) as page,
            ):
                website(page, root)
                without_styles(browser, page.url)
        print(
            "Linux reviewed CSS and rejected asset loads. Both pages ran independently with and without styles."
        )

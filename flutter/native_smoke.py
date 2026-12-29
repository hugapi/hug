"""Rehearse shipping, row corrections and the board on a disposable Linux desktop."""

import argparse
import ast
import os
import signal
import subprocess
import tempfile
import time
from collections import namedtuple
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT.parent / "examples"


@contextmanager
def running(*args):
    child = subprocess.Popen(args, start_new_session=True)
    try:
        yield child
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


def wait(check, message):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError(message)


def isolate(scratch, stack, *, width=1024, height=768):
    # Never reuse a user's display, settings, D-Bus session or AT-SPI registry.
    os.chdir(scratch)
    bus = f"unix:path={scratch}/bus"
    os.environ.clear()
    os.environ.update(
        HOME=str(scratch),
        PATH="/usr/bin:/bin",
        XDG_RUNTIME_DIR=str(scratch),
        DBUS_SESSION_BUS_ADDRESS=bus,
        AT_SPI_BUS_ADDRESS=bus,
        LIBGL_ALWAYS_SOFTWARE="1",
        GSETTINGS_BACKEND="memory",
        GDK_BACKEND="wayland",
        GTK_MODULES="gail:atk-bridge",
    )
    Path("bus.conf").write_text(
        f"<busconfig><type>session</type><listen>{bus}</listen>"
        '<policy context="default"><allow send_destination="*"/>'
        '<allow receive_sender="*"/><allow own="*"/></policy></busconfig>',
        encoding="utf-8",
    )
    stack.enter_context(running("dbus-daemon", "--nofork", "--config-file=bus.conf"))
    wait(Path("bus").is_socket, "No isolated D-Bus daemon")
    stack.enter_context(running("/usr/libexec/at-spi2-registryd"))
    stack.enter_context(
        running(
            "kwin_wayland",
            "--virtual",
            "--width",
            str(width),
            "--height",
            str(height),
            "--no-lockscreen",
            "--no-global-shortcuts",
            "--socket",
            "wayland-test",
        )
    )
    wait(Path("wayland-test").is_socket, "No private compositor")
    os.environ["WAYLAND_DISPLAY"] = "wayland-test"


def close_window(pid):
    _window_action(pid, "closeWindow()")


def maximize_window(pid):
    _window_action(pid, "setMaximize(true,true)")


def _window_action(pid, action):
    # Only target the test process on the private compositor.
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

    script = Path.cwd() / "window.js"
    script.write_text(
        f"for (const w of workspace.windowList()) if (w.pid === {pid}) w.{action};",
        encoding="utf-8",
    )
    (number,) = ast.literal_eval(
        call("/Scripting", "org.kde.kwin.Scripting.loadScript", script)
    )
    call(f"/Scripting/Script{number}", "org.kde.kwin.Script.run")


Controls = namedtuple("Controls", "nodes find tap focused value enter")


def controls(application):
    """Bind an AT-SPI driver to one Flutter application on the private display."""
    # GI can bind to a session during import. Load it only after isolation.
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    def walk(node):
        yield node
        for i in range(node.get_child_count()):
            if child := node.get_child_at_index(i):
                yield from walk(child)

    def nodes():
        desktop = Atspi.get_desktop(0)
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if app and app.get_name() == application:
                yield from walk(app)

    def find(role, label):
        return next(
            (
                node
                for node in nodes()
                if node.get_role_name() == role and label in (node.get_name() or "")
            ),
            None,
        )

    def tap(role, label):
        node = wait(lambda: find(role, label), label)
        for i in range(node.get_n_actions()):
            if node.get_action_name(i) == "Tap" and node.do_action(i):
                return
        raise AssertionError(f"Cannot tap {label}")

    def focused(label):
        node = find("text", label)
        return node and node.get_state_set().contains(Atspi.StateType.FOCUSED)

    def value(label):
        node = find("text", label)
        return Atspi.Text.get_text(node, 0, -1) if node else None

    def enter(label, text):
        tap("text", label)
        wait(lambda: focused(label), f"Focus {label}")
        if not Atspi.EditableText.set_text_contents(find("text", label), text):
            raise AssertionError(f"Cannot set {label}")
        wait(lambda: value(label) == text, f"Set {label}")

    return Controls(nodes, find, tap, focused, value, enter)


def rehearse(launcher, *, installed):
    nodes, find, tap, focused, value, enter = controls("org.hugapi.hug_flutter")

    def launch(target):
        if installed:
            return running(launcher, "hug", "ui", "--flutter", target)
        return running(launcher, "python", "-IB", ROOT / "runtime.py", target)

    with launch("greeting"):
        enter("Name", "007")
        tap("button", "Greeting")
        wait(
            lambda: any("Hello 007" in (node.get_name() or "") for node in nodes()),
            "Named text greeting",
        )
        print("Untyped greeting preserved 007.")
    wait(lambda: not list(nodes()), "Close greeting")

    with launch("calculate_shipping"):
        enter("Weight", "10")
        tap("check box", "International")
        tap("button", "Calculate Shipping")
        wait(
            lambda: any("45.0" in (node.get_name() or "") for node in nodes()),
            "International quote",
        )
        print("International shipping quote reached 45.0.")
    wait(lambda: not list(nodes()), "Close shipping")

    def visible(message):
        return any(message in (n.get_name() or "") for n in nodes())

    # The application loads only inputs. A deliberately wrong expectation
    # must never appear in a form, and only a deliberate submit may write.
    quote = (EXAMPLES / "quotes/file.py").read_text(encoding="utf-8")
    Path("quote.py").write_text(
        quote.replace(".returns(45)", ".returns(9135722268345)").replace(
            "    if weight < 0:",
            """    from pathlib import Path
    with Path("quotes").open("a") as calls:
        print(weight, international, file=calls)
    if weight < 0:""",
        ),
        encoding="utf-8",
    )
    with launch("quote_shipping"):
        enter("Weight", "17")
        tap("button", "Load example")
        tap("button", "International")
        tap("button", "Keep draft")
        wait(lambda: value("Weight") == "17", "Keep quote draft")
        tap("button", "Load example")
        tap("button", "International")
        tap("button", "Replace draft")
        wait(lambda: value("Weight") == "10" and focused("Weight"), "Load example")
        if Path("quotes").exists() or visible("9135722268345"):
            raise AssertionError("Example load ran a quote or showed its expectation")
        tap("button", "Quote Shipping")
        wait(lambda: visible("45.0"), "Actual quote")
        tap("button", "Load example")
        tap("button", "Empty")
        wait(lambda: value("Weight") == "0" and not visible("45.0"), "Reset result")
        if Path("quotes").read_text().splitlines() != ["10.0 True"]:
            raise AssertionError("Expected one explicit quote")
        print("Loaded examples and replaced a draft with one explicit quote.")
    wait(lambda: not list(nodes()), "Close example")

    def change(target, expression):
        subprocess.run(
            [
                launcher,
                "python",
                "-IB",
                "-c",
                f"import runpy; runpy.run_path({target!r}){expression}",
            ],
            check=True,
            timeout=10,
        )

    def journal(example, target, seed, label, save, result, conflict):
        Path(target).write_bytes((EXAMPLES / example / "file.py").read_bytes())
        change(target, seed)
        with launch(target):
            enter("Note", "Draft")
            tap("button", "Edit entry 1")
            wait(lambda: focused(label) and value(label) == "3", "Selected row")
            enter(label, "4")
            tap("button", save)
            wait(lambda: visible(result), "Saved correction")
            if value("Note") != "Draft":
                raise AssertionError("Another draft changed")
        wait(lambda: not list(nodes()), "Close journal")
        with launch(target):
            tap("button", "Edit entry 1")
            wait(lambda: value(label) == "4", "Reopened saved correction")
            enter(label, "5")
            change(target, '["correct"](1, 2, 7)')
            tap("button", "Refresh")
            tap("button", save)
            wait(lambda: visible(conflict), "Conflict after a second writer")
            if value(label) != "5":
                raise AssertionError("Conflict lost correction draft")
        wait(lambda: not list(nodes()), "Close stale journal")
        print(f"{target} selected a row, saved, reopened and retained a stale draft.")

    journal(
        "foundation",
        "practice.py",
        '["record"]("Read", 3)',
        "Minutes (required)",
        "Correct",
        "Updated entry 1.",
        "Check the latest entry",
    )
    journal(
        "workshop/journal",
        "journal.py",
        '["record"]("Sand", 3)',
        "New Quantity",
        "Correct quantity",
        "Corrected entry 1.",
        "Refresh Recent",
    )

    with launch("board.py"):
        wait(lambda: find("panel", "No entries yet."), "Empty history")
        enter("Text", "Test message")
        tap("button", "Create Post")
        wait(
            lambda: focused("Email") and value("Text") == "Test message",
            "Draft after validation",
        )
        enter("Email", "user@example.org")
        tap("button", "Create Post")
        wait(lambda: find("panel", "Test message"), "Saved history")

        def reset():
            return (
                focused("Text")
                and value("Text") == ""
                and value("Email") == "user@example.org"
            )

        wait(reset, "Reset and refocus")
        # A separate process commits a new row. Wait for the actual update,
        # without activating Refresh or writing to the UI a second time.
        subprocess.run(
            [
                launcher,
                "python",
                "-IB",
                "-c",
                (
                    "import runpy; runpy.run_path('board.py')['create_post']("
                    "'other@example.org', 'Another post')"
                ),
            ],
            check=True,
            timeout=10,
        )
        wait(lambda: find("panel", "Another post"), "Passive refresh")
        wait(reset, "Reset after passive refresh")
        print(
            "Validation retained draft. Save and polling preserved email and focused empty text."
        )
    wait(lambda: not list(nodes()), "Close board")
    with launch("board.py"):
        row = wait(lambda: find("panel", "Test message"), "Reopened history").get_name()
        if (
            row.count("Test message") != 1
            or row.count("Another post") != 1
            or "@example.org" in row
        ):
            raise AssertionError("Unexpected saved rows or private email in history")
        print("Both public messages remained after reopening.")
    wait(lambda: not list(nodes()), "Close reopened board")

    # Hold the first read until the client closes, independently of machine speed.
    board = Path("board.py")
    source = board.read_text(encoding="utf-8")
    board.write_text(
        source.replace(
            "    return posts.recent",
            """    from pathlib import Path
    import time
    Path("reading").touch(exist_ok=False)
    while not Path("release").exists():
        time.sleep(0.05)
    return posts.recent""",
        ),
        encoding="utf-8",
    )
    with launch("board.py") as process:
        wait(Path("reading").exists, "Dispatch held read")
        button = wait(lambda: find("button", "Create Post"), "Active window")
        pid = button.get_process_id()
        if os.getpgid(pid) != process.pid:
            raise AssertionError("Unexpected window process")
        close_window(pid)
        wait(lambda: not list(nodes()), "Window closed during read")
        wait(lambda: not Path(f"/proc/{pid}/fd/0").exists(), "Client pipe closed")
        Path("release").touch()
        if process.wait(timeout=5) != 0 or Path(f"/proc/{pid}").exists():
            raise AssertionError("Unclean shutdown after window close")
        print("Closing during a table read finished cleanly.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path, help="Trusted beta start executable")
    parser.add_argument(
        "--installed",
        action="store_true",
        help="Run start hug ui --flutter with the installed client and adapter",
    )
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="hug-virtual-") as tmp,
        ExitStack() as stack,
    ):
        scratch = Path(tmp)
        (scratch / "file.py").write_bytes((EXAMPLES / "shipping/file.py").read_bytes())
        (scratch / "hello.py").write_text(
            'def greeting(name):\n    return f"Hello {name}"\n', encoding="utf-8"
        )
        board = (EXAMPLES / "board/board.py").read_text(encoding="utf-8")
        board = board.replace("refresh_every=30", "refresh_every=2")
        (scratch / "board.py").write_text(board, encoding="utf-8")
        isolate(scratch, stack)
        rehearse(launcher, installed=args.installed)

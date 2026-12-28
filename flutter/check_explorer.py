"""Exercise the installed native standard library explorer on private Wayland."""

import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from explorer_cases import (
    INSTALLED,
    MEMBER_FOCUS,
    MEMBERS,
    display,
    journeys,
    run_checks,
)
from native_smoke import controls, isolate, running, wait


def check(hug, output, extended=False, installed=None, receivers=False):
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch, ExitStack() as stack:
        isolate(scratch, stack, width=1366, height=850)
        started = time.monotonic()
        process = stack.enter_context(running(hug, "ui", installed or "stdlib"))
        ui = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def text(node):
            return Atspi.Text.get_text(node, 0, -1)

        def visible():
            return [text(n) for n in ui.nodes() if n.get_role_name() == "text"]

        def capture(name):
            path = output / (name + ".png")
            # The accessibility tree can lead the first composited frame.
            time.sleep(0.8 if name == "modules" else 0.3)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", path],
                timeout=10,
                check=True,
            )
            assert path.read_bytes().startswith(b"\x89PNG")

        def find(role, name):
            return next(
                (
                    n
                    for n in ui.nodes()
                    if n.get_role_name() == role
                    and name in (n.get_name() or "").splitlines()
                ),
                None,
            )

        def symbol_button(symbol):
            for node in ui.nodes():
                label = node.get_name() or ""
                if node.get_role_name() == "button" and label.startswith(symbol + "\n"):
                    kind = label.splitlines()[1].split()[0]
                    if kind in {"function", "method", "class", "property"}:
                        return node
            return None

        def tap(role, name):
            node = wait(lambda: find(role, name), f"{role} {name}")
            for i in range(node.get_n_actions()):
                if node.get_action_name(i) == "Tap" and node.do_action(i):
                    return
            raise AssertionError(f"Cannot tap {name}")

        def focused(name):
            # Returning to the index can replace the editor between frames.
            # Wait for the current node, not a retired AT-SPI object.
            def current():
                node = find("text", name)
                if node and node.get_state_set().contains(Atspi.StateType.FOCUSED):
                    return node
                return None

            return wait(current, f"Focus {name}")

        def enter(name, value, *, already_focused=False):
            if not already_focused:
                tap("text", name)
            node = focused(name)
            assert Atspi.EditableText.set_text_contents(node, value)
            wait(
                lambda: (current := find("text", name)) and text(current) == value,
                f"Edit {name}",
            )

        def submit(name, expected, prefix=""):
            tap("button", "Run")
            result = display(expected)
            wait(lambda: "Result\n" + result in visible(), f"{name} result {result!r}")
            capture(prefix + name)

        if installed:
            key, value, expected = INSTALLED[installed]
            wait(lambda: installed in visible(), installed)
            enter(key, value, already_focused=True)
            tap("button", "Run")
            wait(
                lambda: any(
                    "account’s access" in t and "Origin" in t for t in visible()
                ),
                "Trust warning",
            )
            capture("confirm")
            tap("button", "Cancel")
            wait(lambda: not find("button", "Import and run"), "Cancel")
            assert text(wait(lambda: find("text", key), "Restore draft")) == value
            assert not any(t.startswith("Result") for t in visible())
            tap("button", "Run")
            tap("button", "Import and run")
            wait(lambda: "Result\n" + expected in visible(), installed)
            capture("result")
            print(f"{installed} passed", flush=True)
            return
        wait(lambda: find("text", "Search modules"), "Launch")
        print(f"Launch to search {time.monotonic() - started:.3f}s", flush=True)
        capture("modules")
        try:
            for i, (prefix, (module, symbol, arguments, expected)) in enumerate(
                journeys(extended, receivers), 1
            ):
                before = time.monotonic()
                enter("Search modules", module, already_focused=True)
                tap("button", module)
                enter("Search symbols", symbol, already_focused=True)
                name = f"{module}.{symbol}"
                if prefix == "extended-":
                    wait(
                        lambda symbol=symbol: (
                            symbol_button(symbol)
                            or any(n.get_name() == "No matches" for n in ui.nodes())
                        ),
                        name,
                    )
                    node = symbol_button(symbol)
                    if not node or "read only" in node.get_name():
                        if node:
                            ui.tap("button", node.get_name())
                            wait(lambda name=name: name in visible(), name)
                            assert not find("button", "Run")
                        print(
                            f"{i} {name} {'read-only' if node else 'missing'}",
                            flush=True,
                        )
                        tap("button", "Modules")
                        focused("Search modules")
                        continue
                if symbol == module:
                    ui.tap("button", symbol + "\nfunction")
                else:
                    tap("button", symbol)
                wait(lambda name=name: name in visible(), name)
                if arguments and prefix != "extended-":
                    focused(next(iter(arguments)))
                if name == "math.sqrt":
                    enter("x", "-1")
                    tap("button", "Run")
                    wait(
                        lambda: any(
                            t.startswith("Error: ") and "domain error" in t
                            for t in visible()
                        ),
                        "math domain error",
                    )
                    assert text(focused("x")) == "-1"
                    capture("domain-error")
                for key, value in arguments.items():
                    enter(key, value)
                submit(name, expected, prefix)
                if receivers:
                    for member, values, answer in MEMBERS[symbol]:
                        target = f"{symbol}.{member}"
                        enter("Search symbols", target)
                        tap("button", target)
                        focused(MEMBER_FOCUS[target])
                        for key, value in arguments.items():
                            assert text(find("text", "new." + key)) == value
                        for key, value in values.items():
                            enter(key, value)
                        submit(f"{module}.{target}", answer)
                tap("button", "Modules")
                wait(
                    lambda: (
                        not find("text", "Search symbols")
                        and find("text", "Search modules")
                    ),
                    "Return",
                )
                assert process.poll() is None
                print(f"{i} {name} passed {time.monotonic() - before:.3f}s", flush=True)
        except Exception:
            print(visible(), file=sys.stderr)
            print([n.get_name() for n in ui.nodes() if n.get_name()], file=sys.stderr)
            capture("failure")
            raise


if __name__ == "__main__":
    run_checks(check, __doc__)

"""Exercise the installed native standard library explorer on private Wayland."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from explorer_cases import CASES, CONVERSIONS, METHOD
from native_smoke import controls, isolate, running, wait


def check(hug, output):
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch, ExitStack() as stack:
        isolate(scratch, stack, width=1366, height=850)
        started = time.monotonic()
        process = stack.enter_context(running(hug, "ui", "stdlib"))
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

        wait(lambda: find("text", "Search modules"), "Launch")
        print(f"Launch to search {time.monotonic() - started:.3f}s", flush=True)
        capture("modules")
        try:
            for i, (module, symbol, arguments, expected) in enumerate(
                CASES + [METHOD] + CONVERSIONS, 1
            ):
                before = time.monotonic()
                enter("Search modules", module, already_focused=True)
                tap("button", module)
                enter("Search symbols", symbol, already_focused=True)
                if symbol == module:
                    ui.tap("button", symbol + "\nfunction")
                else:
                    tap("button", symbol)
                name = f"{module}.{symbol}"
                wait(lambda name=name: name in visible(), name)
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
                tap("button", "Run")
                result = (
                    expected
                    if isinstance(expected, str)
                    else json.dumps(expected, indent=2)
                )
                wait(
                    lambda result=result: "Result\n" + result in visible(),
                    f"{name} result {result!r}",
                )
                capture(("conversion-" if i > len(CASES) + 1 else "") + name)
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    check(args.hug.resolve(strict=True), args.output.resolve())

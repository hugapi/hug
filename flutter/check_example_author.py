"""Exercise example decisions on a disposable Linux desktop with the installed pair."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_smoke import controls, isolate, running, wait


def check(hug, output):
    output.mkdir()
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch, ExitStack() as stack:
        isolate(scratch, stack, width=1366, height=850)
        target = "parcel.py:quote"
        marker = Path("called").absolute()
        Path("parcel.py").write_text(
            f"""from pathlib import Path
def quote(labels: list[str]):
    with Path({str(marker)!r}).open("a") as log:
        log.write("x")
    return {{"count": len(labels)}}
"""
        )
        fixture = Path("parcel.quote.hug.json")

        def capture(stage):
            time.sleep(0.5)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", output / f"{stage}.png"],
                check=True,
                timeout=10,
            )

        def choose(label):
            ui.tap("button", label)

        def enter(label, text):
            wait(lambda: ui.find("text", label), label)
            if not ui.focused(label):
                ui.tap("text", label)
            wait(lambda: ui.focused(label), label)
            from gi.repository import Atspi

            assert Atspi.EditableText.set_text_contents(ui.find("text", label), text)
            wait(lambda: ui.value(label) == text, label)

        def confirm(label, word):
            choose(label)
            enter("Type " + word, word)
            choose(word)

        with running(hug, "example", target, "--ui"):
            ui = controls("org.hugapi.hug_flutter")
            try:
                choose("New example")
                enter("Name", "Pair")
                enter("labels /", '["box","letter"]')
                enter("Expected JSON", '{"count":2}')
                enter("Adapters", "ALL")
                capture("draft")
                choose("Review example")
                wait(lambda: ui.find("button", "Run example"), "review")
                assert not marker.exists() and not fixture.exists()
                confirm("Run example", "RUN")
                wait(
                    lambda: marker.exists() and not ui.find("button", "Run example"),
                    "comparison",
                )
                capture("comparison")
                confirm("Approve expectation", "APPROVE")
                wait(lambda: ui.find("button", "Save example"), "proposal")
                assert not fixture.exists()
                capture("proposal")
                confirm("Save example", "SAVE")
                wait(fixture.exists, "save")
                capture("saved")
            except Exception:
                print(
                    [
                        (node.get_role_name(), node.get_name()[:100])
                        for node in ui.nodes()
                    ]
                )
                capture("failure")
                raise
        case = json.loads(fixture.read_text())["cases"][0]
        assert case["expect"] == {"count": 2} and len(case["adapters"]) == 7
        original = fixture.read_bytes()
        (output / fixture.name).write_bytes(original)
        wait(lambda: not ui.find("button", "New example"), "previous editor")
        with running(hug, "example", target, "--ui"):
            choose("Interfaces / Pair")
            wait(lambda: ui.value("Expected JSON") == '{"count": 2}', "reopened")
            choose("Cancel")
            wait(lambda: not ui.find("button", "Cancel"), "cancelled")
        assert marker.read_text() == "x" and fixture.read_bytes() == original
        print("Saved, reopened and cancelled. One call, seven selected adapters.")
        os.chdir("/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.hug.absolute(), args.output.absolute())

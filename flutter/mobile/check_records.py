"""Reopen the disposable offline records app. Never create, delete or edit rows."""

import argparse
import runpy
from datetime import datetime, timedelta
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("check_correction.py")))
adb = bridge["adb"]
require = bridge["require"]
PACKAGE = "org.hugapi.workshop.records"


def timestamp(labels):
    expected = ["Title\nHinge", "Station\nLathe", "Minutes\n15", "Remind\nYes"]
    require(
        all(labels.count(label) == 1 for label in expected),
        "Expected the synthetic Hinge task, Lathe, 15 minutes and enabled reminder.",
    )
    values = [item[8:] for item in labels if item.startswith("Created\n")]
    require(len(values) == 1, "Expected one visible generated timestamp.")
    require(
        datetime.fromisoformat(values[0]).utcoffset() == timedelta(),
        "Expected a UTC timestamp.",
    )
    return values[0]


def reopen():
    adb("shell", "am", "force-stop", PACKAGE)
    adb(
        "shell",
        "am",
        "start",
        "-W",
        "-n",
        f"{PACKAGE}/org.hugapi.workshop.MainActivity",
    )
    for _ in range(4):
        try:
            nodes = bridge["screen"](PACKAGE)
        except RuntimeError:
            continue
        if "Task · Station (required)" in bridge["labels"](nodes):
            break
    else:
        raise RuntimeError("Expected a fresh workshop records form.")
    adb("shell", "input", "swipe", "274", "867", "274", "155", "410")
    return timestamp(bridge["labels"](bridge["screen"](PACKAGE)))


def check():
    bridge["check_device"]()
    require(reopen() == reopen(), "Generated timestamp changed across cold launches.")
    print("Synthetic Hinge record and UTC timestamp survived two cold launches.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--disposable",
        required=True,
        action="store_true",
        help="Allow stopping the records app in the isolated test emulator.",
    )
    parser.parse_args()
    check()

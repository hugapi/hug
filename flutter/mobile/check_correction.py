"""Correct the synthetic Sand/Birch row once on the disposable AOSP 35 test AVD."""

import argparse
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

PACKAGE = "org.hugapi.workshop"
SERIAL = "emulator-5554"


def adb(*args):
    return subprocess.check_output(
        ["adb", "-s", SERIAL, *args], text=True, timeout=20
    ).strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_device():
    interfaces = Path("/proc/net/dev").read_text().splitlines()[2:]
    require(
        [line.split(":")[0].strip() for line in interfaces] == ["lo"]
        and not Path("/dev/bus/usb").exists(),
        "Use an isolated loopback-only namespace with USB hidden.",
    )
    require(
        adb("devices").splitlines()[1:] == [f"{SERIAL}\tdevice"]
        and adb("shell", "getprop", "ro.kernel.qemu") == "1"
        and adb("shell", "getprop", "ro.boot.qemu.avd_name") == "offline_35"
        and adb("shell", "getprop", "ro.build.version.sdk") == "35"
        and adb("shell", "getprop", "ro.product.cpu.abi") == "x86_64"
        and adb("shell", "getprop", "sys.boot_completed") == "1"
        and adb("shell", "wm", "size") == "Physical size: 540x1080"
        and not adb("reverse", "--list"),
        "Expected only the booted 540x1080 offline_35 test AVD without reverse links.",
    )


def screen(package=PACKAGE):
    # Read accessibility metadata in memory. Avoid storing a dump on the device.
    xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
    tree = ElementTree.fromstring(
        xml[: xml.index("</hierarchy>") + len("</hierarchy>")]
    )
    require(tree.find("node").get("package") == package, "Workshop lost foreground")
    return [n for n in tree.iter("node") if n.get("package") == package]


def labels(nodes):
    return [n.get("content-desc") for n in nodes]


def row(nodes):
    matches = [s for s in labels(nodes) if s.startswith("Recent\n")]
    match = re.fullmatch(
        r"Recent\nEntry\n1\nRevision\n([1-9]\d*)\nLocal Time\n([^\n]+)"
        r"\nTask\nSand\nQuantity\n([1-9])\nNote\nBirch",
        matches[0] if len(matches) == 1 else "",
    )
    require(
        match, "Expected just the synthetic Sand/Birch row with a one-digit quantity"
    )
    return int(match[1]), match[2], int(match[3])


def reopen():
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")
    # A cold start may return a window before Flutter has populated semantics.
    for _ in range(4):
        nodes = screen()
        if any(s.startswith("Recent\n") for s in labels(nodes)):
            return row(nodes)
    raise RuntimeError("Missing journal on cold start")


def focused(nodes, expected):
    fields = [
        n.get("text")
        for n in nodes
        if n.get("class") == "android.widget.EditText" and n.get("focused") == "true"
    ]
    require(fields == [str(expected)], "Expected focus and retained quantity")


def submit(digit):
    adb("shell", "input", "keyevent", "KEYCODE_DEL")
    adb("shell", "input", "text", str(digit))
    adb("shell", "input", "keyevent", "KEYCODE_TAB", "KEYCODE_ENTER")
    return screen()


def check():
    check_device()
    original = reopen()
    revision, timestamp, previous = original
    adb("shell", "input", "swipe", "262", "875", "262", "295", "450")
    nodes = screen()
    require(row(nodes) == original, "Unexpected history before selection")
    button = next(n for n in nodes if n.get("content-desc") == "Edit entry 1")
    left, top, right, bottom = map(int, re.findall(r"\d+", button.get("bounds")))
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))
    editing = screen()
    focused(editing, previous)
    require(f"entry 1 · revision {revision}" in labels(editing), "Wrong edit target")

    rejected = submit(0)
    focused(rejected, 0)
    if "Check your submission." not in labels(rejected):
        # The Android keyboard can hide the form summary on a small screen.
        # Check the inline rejection before dismissing it. Never resubmit.
        require(
            "new_quantity must be at least 1." in labels(rejected)
            and row(rejected) == original,
            "Expected the inline quantity error without a write",
        )
        adb("shell", "input", "keyevent", "KEYCODE_BACK")
        rejected = screen()
        focused(rejected, 0)
    require(
        row(rejected) == original and "Check your submission." in labels(rejected),
        "Invalid correction should preserve history and report a validation error",
    )
    quantity = 4 if previous != 4 else 6
    saved = submit(quantity)
    expected = revision + 1, timestamp, quantity
    require(
        row(saved) == expected and "Corrected entry 1." in labels(saved),
        "Expected a single update and automatic refresh",
    )
    require(reopen() == expected, "The corrected row changed after a cold restart")
    print(
        f"Entry 1 revision {revision} → {revision + 1}, quantity {previous} → {quantity}."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--disposable",
        required=True,
        action="store_true",
        help="Allow stopping and editing the workshop in the isolated test emulator",
    )
    parser.parse_args()
    check()

"""Check the offline C interface on Linux with a trusted matching core wheel."""

import argparse
import json
import runpy
import shlex
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def compile_host(wheel, root):
    # These checks only parse the public C header. No SDK or Apple link is implied.
    for target in (
        "arm64-apple-ios15.0",
        "arm64-apple-ios15.0-simulator",
        "x86_64-apple-ios15.0-simulator",
    ):
        subprocess.run(
            [
                "clang",
                "-target",
                target,
                "-ffreestanding",
                "-x",
                "objective-c-header",
                "-Werror",
                "-fsyntax-only",
                HERE / "workshop.h",
            ],
            check=True,
        )
    native = root / "_native.so"
    with ZipFile(wheel) as archive:
        (extension,) = [
            n
            for n in archive.namelist()
            if n.startswith("hug/_native.abi3") and n.endswith(".so")
        ]
        native.write_bytes(archive.read(extension))
    config = f"python{sys.version_info.major}.{sys.version_info.minor}-config"
    flags = subprocess.check_output(
        [config, "--includes", "--embed", "--ldflags"], text=True
    )
    build = root / "bridge"
    subprocess.run(
        [
            "cmake",
            "-S",
            HERE,
            "-B",
            build,
            f"-DHUG_PYTHON_HEADERS={sysconfig.get_path('include')}",
            "-DCMAKE_C_COMPILER=clang",
            "-DCMAKE_C_FLAGS=-Wall -Wextra -Werror",
        ],
        check=True,
    )
    subprocess.run(["cmake", "--build", build], check=True)
    binary = root / "probe"
    subprocess.run(
        [
            "clang",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            HERE / "host.c",
            build / "libhug_workshop.a",
            native,
            *shlex.split(flags),
            "-o",
            binary,
        ],
        check=True,
    )
    return binary


def exercise(binary, archive, data, *, ordinary=False):
    def run(*messages):
        body = b"".join(
            (message if isinstance(message, bytes) else json.dumps(message).encode())
            + b"\n"
            for message in messages
        )
        result = subprocess.run(
            [
                binary,
                archive,
                sysconfig.get_path("stdlib"),
                sysconfig.get_config_var("DESTSHARED"),
            ],
            cwd=data,
            input=body,
            stdout=subprocess.PIPE,
            check=True,
            timeout=15,
        )
        return [
            json.loads(line) if line else None for line in result.stdout.splitlines()
        ]

    def submit(action, **values):
        return {"action": "submit", "id": action, "values": values}

    if ordinary:
        opened, denied, bad, result = run(
            {"action": "open"},
            submit("other", weight="10"),
            submit("shipping", weight="bad"),
            submit("shipping", weight="10"),
        )
        assert opened["root"]["id"] == "shipping"
        assert "error" in denied and "weight" in bad["errors"]
        assert result == {"result": "12.5"}
        return

    read = {"action": "read", "id": "recent"}
    invalid, too_big, page, initial = run(b"{", b"x" * 65537, {"action": "open"}, read)
    assert invalid is None and too_big is None and initial["rows"] == []
    _, create, table, _, edit = page["root"]["children"]
    assert create["id"] == "record" and table["edit"]["id"] == edit["id"] == "correct"
    event = {"task": "Sand", "note": "Birch", "minutes_ago": "1"}
    rejected, empty, saved, before = run(
        submit("record", quantity="0", **event),
        read,
        submit("record", quantity="1", **event),
        read,
    )
    assert (
        "quantity" in rejected["errors"] and empty["rows"] == [] and "result" in saved
    )
    (first,) = before["rows"]
    assert first[:2] == ["1", "1"]
    fields = {name: first[index] for name, index in table["edit"]["fields"].items()}
    fields["new_quantity"] = "4"
    denied, intact, updated, stale, final = run(
        submit("correct", _actor="guest", **fields),
        read,
        submit("correct", **fields),
        submit("correct", **fields),
        read,
    )
    assert "error" in denied and intact["rows"] == [first]
    assert "result" in updated and "revision" in stale["errors"]
    (reopened,) = run(read)
    assert (
        final["rows"]
        == reopened["rows"]
        == [["1", "2", first[2], "Sand", "4", "Birch"]]
    )


def check(wheel, *, ordinary=False):
    with tempfile.TemporaryDirectory(prefix="hug ios ") as tmp:
        root = Path(tmp)
        binary = compile_host(wheel, root)
        archive = root / "workshop.zip"
        runpy.run_path(str(HERE / "stage.py"))["stage"](archive)
        data = root / "Application Support"
        data.mkdir()
        # A writable local module must never shadow the bundled one.
        (data / "workshop.py").write_text("raise RuntimeError('local code loaded')")
        exercise(binary, archive, data)
        assert (data / "workshop.sqlite3").is_file()
        if ordinary:
            source = root / "app.py"
            source.write_text(
                "def shipping(weight: float): return weight * 1.25\n"
                "def other(weight: float): return weight * 2\n"
            )
            archive = root / "forms.zip"
            runpy.run_path(str(HERE / "stage.py"))["stage"](
                archive, f"{source}:shipping"
            )
            exercise(binary, archive, data, ordinary=True)
            print("Selected form, denial, invalid input and recovery passed.")
        print("Apple header syntax and Linux embedded Python workshop checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path, help="Trusted matching Linux core wheel")
    parser.add_argument(
        "--forms",
        action="store_true",
        help="Also test file selection with the matching installed wheel",
    )
    if not __debug__:
        parser.error("Run with assertions enabled.")
    args = parser.parse_args()
    check(args.wheel, ordinary=args.forms)

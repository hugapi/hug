"""Deliver a saved object session to a disposable offline Fedora recipient.

Run with installed Hug and Babel. Supply a clean relocatable runtime and the
trusted local wheels for Hug, Babel, Flutter, MCP and all their dependencies.
"""

import argparse
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import chdir, closing
from pathlib import Path

from hug._workspace import Workspace

recipient = runpy.run_path(str(Path(__file__).with_name("check_portable_clock.py")))[
    "recipient"
]
TARGET = "shop.py:price_tag"
ADAPTERS = ["python", "cli", "http", "tui", "flutter", "flutter_web", "mcp"]


def save_function():
    with closing(Workspace()) as session:

        def request(op, **fields):
            response = session.request({"op": op, **fields})
            assert response["ok"], response.get("error")
            return response

        price = request(
            "call",
            module="babel.numbers",
            name="format_currency",
            args=[1250, "EUR"],
            kwargs={"locale": "de_DE"},
            label="price",
            approval="once",
        )["result"]
        plain = request(
            "invoke",
            token=price["token"],
            name="replace",
            args=["\xa0", " "],
            label="plain",
            approval="once",
        )["result"]
        observed = plain["preview"]["text"]
        assert observed == "1.250,00 €"
        plan = {
            "name": "price_tag",
            "parameters": {"1": "amount", "3": "locale"},
            "projection": "raw",
            "result": "plain",
            "revision": request("function_options")["options"]["revision"],
        }
        preview = request("function_preview", **plan)
        request("save_function", **plan, digest=preview["digest"], filename="shop.py")

    assert Path("shop.py").stat().st_mode & 0o777 == 0o600
    source = Path("shop.py").read_text()
    assert source == preview["source"]
    replay = subprocess.check_output(
        [
            sys.executable,
            "-IB",
            "-c",
            "import runpy; print(runpy.run_path('shop.py')['price_tag']())",
        ],
        text=True,
        timeout=15,
    )
    assert replay == observed + "\n"
    return source


def customize(source):
    # Give the stub the amount type and keep both recorded operations intact.
    source = source.replace(
        "import babel.numbers",
        "from pathlib import Path\nfrom typing import Literal\nimport babel.numbers",
    )
    source = source.replace("amount: int =", "amount =").replace(
        "locale: str = 'de_DE'",
        """locale: Literal["de_DE", "en_US"] = 'de_DE', labelled: bool = False""",
    )
    source = source.replace(
        "    return plain",
        '''    if not labelled:
        return plain
    rows = Path(__file__).with_name("labels.csv").read_text(encoding="utf-8")
    labels = dict(row.split(",") for row in rows.splitlines())
    return f"{labels[locale]} {plain}"''',
    )
    Path("shop.py").write_text(source)
    Path("labels.csv").write_text("de_DE,Preis\nen_US,Price\n")
    Path("shop.pyi").write_text("""from typing import Literal
def price_tag(amount: int = ..., locale: Literal["de_DE", "en_US"] = ..., labelled: bool = ...) -> str: ...
""")
    Path("shop.hug.toml").write_text("""[price_tag]
title = "Shelf labels"
button = "Format price"
[price_tag.fields.amount]
label = "Whole euros"
""")
    # Named replay runs beside the CSV. Interface checks get disposable copies
    # of the Python, stub and presentation, so exercise plain formatting there.
    labelled = {
        "id": "shelf",
        "name": "Shelf",
        "inputs": {"amount": 42, "locale": "en_US", "labelled": True},
        "expectation": {"kind": "returns", "value": "Price €42.00"},
    }
    Path("shop.price_tag.examples.json").write_text(
        json.dumps({"version": 1, "cases": [labelled]})
    )
    case = {
        "name": "German",
        "inputs": {"amount": 1250, "locale": "de_DE", "labelled": False},
        "expect": "1.250,00 €",
        "adapters": ADAPTERS,
    }
    Path("shop.price_tag.hug.json").write_text(
        json.dumps({"version": 1, "cases": [case]})
    )


def build(output, runtime, wheels):
    subprocess.run(
        [
            Path(sys.executable).with_name("hug"),
            "build",
            TARGET,
            "--standalone",
            "--runtime",
            runtime,
            "--output",
            output,
            "--include",
            "labels.csv",
            *(item for wheel in wheels for item in ("--wheel", wheel)),
        ],
        check=True,
        timeout=120,
        env={**os.environ, "HUG_PYTHON": sys.executable},
    )


def launch(folder, *args, error=None):
    start = time.monotonic()
    result = subprocess.run(
        [*recipient(folder), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    print(
        folder.name,
        *args,
        round(1000 * (time.monotonic() - start)),
        "ms",
        result.returncode,
    )
    if error:
        assert result.returncode in (1, 2), result
        assert error in result.stderr + result.stdout, result
        assert "Traceback" not in result.stderr, result
        print(result.stderr.strip() or result.stdout.strip())
    else:
        assert result.returncode == 0, result
    return result.stdout.strip()


def check_interpreter(folder):
    # A missing shared libpython can silently fall back to Fedora's copy.
    # A statically linked interpreter has no such mapping.
    command = recipient(folder)
    runtime = Path(command[-1]).parent / "runtime"
    probe = """
import sys
from pathlib import Path

root = Path(sys.argv[1])
libraries = set()
for line in Path("/proc/self/maps").read_text().splitlines():
    fields = line.split(maxsplit=5)
    if len(fields) == 6 and Path(fields[5]).match("libpython*.so*"):
        libraries.add(fields[5])
for path in [sys.executable, sys.base_prefix, *sys.path, *libraries]:
    if not Path(path).resolve().is_relative_to(root):
        sys.exit(f"Python depends on a path outside the delivered runtime: {path}")
print("Bundled Python", sys.version.split()[0], sys.executable, sorted(libraries))
"""
    subprocess.run(
        [*command[:-1], runtime / "bin/python", "-IB", "-c", probe, runtime],
        check=True,
        timeout=15,
    )


def check(work, runtime, wheels):
    sender = work / "sender"
    sender.mkdir()
    missing = work / "Without MCP"
    folder = work / "Price tags"
    with chdir(sender):
        customize(save_function())
        expected = {p.name: p.read_text() for p in sender.iterdir()}
        Path("unselected.csv").write_text("excluded")
        build(
            missing,
            runtime,
            [w for w in wheels if not w.name.lower().startswith("mcp-")],
        )
        build(folder, runtime, wheels)
    shutil.rmtree(sender)
    original = (folder / "source.hug").read_bytes()
    assert json.loads(original)["files"] == expected
    assert {p.name: p.read_text() for p in (folder / "app").iterdir()} == expected
    print(
        "Fresh bytes",
        sum(
            p.stat().st_size
            for p in folder.rglob("*")
            if not p.is_symlink() and p.is_file()
        ),
    )
    assert launch(missing, "run") == "1.250,00 €"
    blocked = json.loads(
        launch(missing, "test", "--interfaces", "--json", error="missing_dependency")
    )
    assert blocked["status"] == "missing_dependency"
    assert blocked["counts"]["not_executed"] == 6
    assert [
        c["adapter"] for c in blocked["checks"] if c["status"] == "missing_dependency"
    ] == ["mcp"]
    assert launch(folder, "run", "--labelled") == "Preis 1.250,00 €"
    # Inspect the delivered stub in the same namespace as the recipient.
    command = recipient(folder)
    home = Path(command[-1]).parent
    inspected = subprocess.check_output(
        [
            *command[:-1],
            home / "runtime/bin/hug",
            "inspect",
            home / "app" / TARGET,
            "--json",
            "--examples",
        ],
        text=True,
        timeout=15,
    )
    amount = json.loads(inspected)["fields"][0]
    assert amount["name"] == "amount" and amount["type_source"] == "adjacent"
    for destination in ("Shop copy", "Reopened shop"):
        folder = folder.rename(work / destination)
        check_interpreter(folder)
        assert (
            launch(folder, "run", "--amount", "42", "--locale", "en_US", "--labelled")
            == "Price €42.00"
        )
        launch(folder, "run", "--locale", "fr_FR", error="de_DE")
        assert "PASS" in launch(folder, "test", "--example", "shelf")
        args = ("test", "--interfaces")
        plan = json.loads(launch(folder, *args, "--plan", "--json"))
        assert plan["executed"] is False and plan["presentation"] is True
        assert plan["cases"][0]["adapters"] == ADAPTERS
        report = json.loads(launch(folder, *args, "--json"))
        print(report)
        assert report["revision"] == plan["revision"]
        assert report["status"] == "passed" and report["counts"]["passed"] == 7, report
    labels = folder / "app/labels.csv"
    labels.write_text("de_DE,Angebot\nen_US,Sale\n")
    assert launch(folder, "run", "--labelled") == "Angebot 1.250,00 €"
    launch(folder, "test", "--example", "shelf", error="FAIL")
    assert labels.stat().st_uid == os.getuid()
    assert (folder / "source.hug").read_bytes() == original
    assert labels.read_text() == "de_DE,Angebot\nen_US,Sale\n"
    labels.write_text(expected["labels.csv"])
    assert "PASS" in launch(folder, "test", "--example", "shelf")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("wheels", nargs="+", type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(
            Path(directory).resolve(),
            options.runtime.resolve(),
            [w.absolute() for w in options.wheels],
        )

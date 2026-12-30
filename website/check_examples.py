"""Run reviewed guide snippets from the local export, never during discovery or build."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent


def snippets(route):
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "target/public"
    path = root / route / "index.html"
    doc = BeautifulSoup(path.read_text(), "html.parser")
    return [block.text for block in doc.select("pre code")]


def command(folder, *args, success=True):
    result = subprocess.run(
        args, check=False, cwd=folder, text=True, capture_output=True, timeout=60
    )
    assert (result.returncode == 0) == success, (args, result.stdout, result.stderr)
    return result.stdout


def api(folder, cases):
    with subprocess.Popen(
        ["hug", "serve", "app.py", "--explicit"],
        cwd=folder,
        stdout=subprocess.PIPE,
        text=True,
    ) as host:
        try:
            base = next(
                line.strip()
                for line in host.stdout
                if line.startswith("http://127.0.0.1:")
            )
            for path, expected in cases:
                try:
                    with urlopen(base + path, timeout=5) as response:
                        assert expected is not None and json.load(response) == expected
                except HTTPError as error:
                    assert expected is None and 400 <= error.code < 500, (
                        path,
                        error.code,
                        error.read(),
                    )
        finally:
            host.terminate()


def check(folder):
    app = folder / "app.py"
    _, simple, _, registered, _, page, _ = snippets("start")
    app.write_text(simple)
    assert command(folder, "hug", "run", "app.py", "shipping", "4").strip() == "5.0"
    command(folder, "hug", "run", "app.py", "shipping", "heavy", success=False)
    app.write_text(registered)
    assert (
        command(folder, "hug", "run", "app.py", "--explicit", "quote", "4").strip()
        == "5.0"
    )
    api(folder, [("cost?weight=4", 5.0), ("cost?weight=-1", None)])
    app.rename(folder / "rates.py")
    app.write_text(page)
    command(folder, "hug", "build", ".", "--static", "--plan")
    command(folder, "hug", "build", ".", "--static")
    assert "4 kg costs 5.00" in (folder / "dist/index.html").read_text()
    app.write_text(snippets("migration")[0])
    api(
        folder,
        [
            ("double?value=6", {"answer": 12}),
            ("double", None),
            ("double?value=no", None),
        ],
    )
    _, server, _, client = snippets("mcp")
    app.write_text(server)
    (folder / "client.py").write_text(client)
    command(
        folder,
        "hug",
        "mcp",
        "app.py",
        "--explicit",
        "--tool",
        "purchase",
        "--preview",
        success=False,
    )
    output = command(folder, sys.executable, "client.py")
    assert (
        'False {"result": 5.0}' in output
        and "True Tool failed" in output
        and 'False {"result": 10.0}' in output
    ), output
    offline, _, slider = snippets("phone")[:3]
    (folder / "app.py").write_text(offline)
    assert command(folder, "hug", "run", "app.py", "shipping", "4").strip() == "5.0"
    assert (
        command(folder, "hug", "run", "app.py", "shipping", "4", "--express").strip()
        == "15.0"
    )
    (folder / "design.py").write_text(slider)
    command(folder, sys.executable, "design.py")
    command(folder, "hug", "build", ".", "--platform", "web", "--output", "web-trial")
    surface = json.loads((folder / "web-trial/surface.json").read_text())
    assert surface["root"]["children"][0]["outputs"]["Cost (cents)"] == [
        "*",
        "weight",
        125,
    ]
    shipping, _, calculator, _ = snippets("handbook")
    for source, cases in (
        (
            shipping,
            [
                ("calculate_shipping 10", "12.5"),
                ("calculate_shipping 10 --international", "45.0"),
                ("calculate_shipping 3", "3.75"),
            ],
        ),
        (
            calculator,
            [("add 9 2", "11"), ("subtract 9 2", "7"), ("subtract 1 100", "-99")],
        ),
    ):
        app.write_text(source)
        for args, value in cases:
            assert (
                command(folder, "hug", "run", "app.py", *args.split()).strip() == value
            )
    print("Tutorial, migration, MCP, phone and handbook examples passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))

"""Run only in a disposable installed Hug environment with pip and fixture extras."""

import argparse
import asyncio
import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def run(*args, error=None, keys=None):
    result = subprocess.run(
        args,
        check=False,
        cwd=root,
        text=True,
        input=keys,
        capture_output=True,
        timeout=150,
    )
    if (result.returncode == 0) != (error is None) or (
        error and error not in result.stderr
    ):
        raise RuntimeError(result.stdout + result.stderr)
    print(result.stdout.strip())
    return result.stdout


async def check_mcp():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=str(Path(sys.executable).with_name("hug")),
        args=["mcp", "--extension", "meter-demo", "--tool", "meter_double"],
        cwd=root,
    )
    async with (
        asyncio.timeout(20),
        stdio_client(server) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        assert [tool.name for tool in (await client.list_tools()).tools] == [
            "meter_double"
        ]
        response = await client.call_tool("meter_double", {"number": 21})
        assert response.structuredContent == {"result": 42}
        assert (await client.call_tool("meter_double", {"number": "bad"})).isError
        assert (await client.call_tool("meter_hidden", {})).isError


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--base-only",
    action="store_true",
    help="Exercise CLI, HTTP and terminal in core-only CI.",
)
adapters = ["cli", "http", "tui"]
parser.add_argument(
    "--studio",
    action="store_true",
    help="Check the installed browser editor before and after wheel removal.",
)
options = parser.parse_args()
studio = Path(__file__).resolve().parents[1] / "designer/tests/test_extension_panels.py"
if not options.base_only:
    adapters.extend(["native", "browser", "mcp"])
if sys.prefix == sys.base_prefix or any(
    d.name == "meter-demo" for d in importlib.metadata.distributions()
):
    raise SystemExit("Use a disposable venv without meter-demo installed.")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    run("hug", "extensions", "new", "meter_demo")
    project = root / "meter_demo"
    package = project / "meter_demo"
    marker = root / "imported"
    (package / "__init__.py").write_text(f"""
from pathlib import Path
from typing import Annotated
import hug
from hug.extensions import execution
Units = Annotated[int, hug.Range(ge=1, le=10)]
Path({str(marker)!r}).touch()
def display(*, total):
    import hug
    return hug.text("Measured " + str(total))

def report(args):
    if args != ["summary"]:
        raise ValueError("Choose summary")
    print("Meter summary")

def decorate():
    def mark(function):
        function.measure=execution
        return function
    return mark
""")
    manifest = package / "hug-extension.json"
    data = json.loads(manifest.read_text())
    data["hooks"].extend(
        [
            {
                "kind": "group",
                "name": "meter_report",
                "target": "meter_demo:report",
                "completion": {"flags": {}, "positional": [["summary"]]},
            },
            {
                "kind": "inspect",
                "name": "measure",
                "target": "meter_demo:decorate",
                "description": "Records progress",
            },
            {"kind": "type", "name": "meter_units", "target": "meter_demo:Units"},
            {"kind": "docs", "name": "meter", "target": "meter_demo.tools:double"},
            {
                "kind": "studio",
                "name": "meter_panel",
                "description": "<b>Plain</b>",
                "target": "meter_demo.tools:double",
            },
            {"kind": "flutter", "name": "meter_count", "target": "meter_demo:display"},
            {"kind": "tui", "name": "meter_count", "target": "meter_demo:display"},
            {
                "kind": "mcp",
                "name": "meter_double",
                "target": "meter_demo.tools:double",
            },
            {
                "kind": "mcp",
                "name": "meter_hidden",
                "target": "meter_demo.tools:hidden",
            },
        ]
    )
    for kind, symbol in (
        ("backend", "connect"),
        ("config", "validate"),
        ("interface", "contract"),
    ):
        data["hooks"].append(
            {"kind": kind, "name": "meter", "target": f"meter_demo.service:{symbol}"}
        )
    manifest.write_text(json.dumps(data))
    (package / "service.py").write_text("""
import hug
contract = hug.Group()

@contract.post("/scale")
def scale(value: int) -> int: ...

def validate(*, factor: int):
    if type(factor) is not int or factor < 1:
        raise ValueError("Choose a positive factor")
    return {"multiplier":factor}

def connect(*, multiplier):
    app = hug.Group()
    @app.post("/scale")
    def scale(value: int) -> int:
        return value * multiplier
    @app.post("/internal")
    def internal() -> int:
        return 9
    return hug.use.Local(app)
""")
    (package / "tools.py").write_text("""
def double(number: int) -> int:
    'Double one number.'
    return number * 2

def hidden() -> int:
    return 7

def unlisted() -> int:
    return 13
""")
    run(sys.executable, "-m", "build", "--no-isolation", str(project))
    root = root / "application"
    root.mkdir()
    pip = [sys.executable, "-m", "pip"]
    run(*pip, "install", "--no-deps", str(next((project / "dist").glob("*.whl"))))
    try:
        if options.studio:
            run(sys.executable, "-IB", str(studio), "--meter")
            assert not marker.exists()
        run("hug", "extensions", "check")
        run("hug", "extensions", "inspect", "meter-demo")
        completion = ["hug", "extensions", "completion", "bash"]
        assert "meter_report" not in run(*completion)
        config_path = root / "pyproject.toml"
        config_path.write_text('[tool.hug.extensions]\nenabled=["meter-demo"]')
        snapshot = run(*completion)
        assert "meter_report" in snapshot and "summary" in snapshot
        assert not marker.exists()
        assert run("hug", "meter_report", "summary").strip() == "Meter summary"
        assert marker.exists()
        marker.unlink()
        config_path.unlink()
        (root / "app.py").write_text("""import hug
@hug.example(number=2).named("Double").returns(4)
@hug.meter_demo()
def double(number: int) -> int:
    events=[]
    with double.measure(events.append):
        for value in hug.progress(range(2)):
            pass
    assert [event.fraction for event in events]==[0.5,1]
    return number*2
""")
        (root / "app.double.hug.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "example": "Double",
                            "adapters": adapters,
                        }
                    ],
                }
            )
        )
        assert "Records progress" in run(
            "hug", "extensions", "inspect", "meter-demo", "--source", "app.py"
        )
        assert json.loads(run("hug", "extensions", "docs", "meter-demo")) == {
            "meter": "Double one number."
        }
        mcp = ["hug", "mcp", "--extension", "meter-demo", "--preview"]
        narrow = run(*mcp, "--tool", "meter_double")
        assert "meter_double" in narrow and "meter_hidden" not in narrow
        run(*mcp, "--tool", "unlisted", error="Unknown mcp hooks")
        run(
            *mcp,
            "--tool",
            "meter_double",
            "--tool",
            "meter_double",
            error="Select each hook once",
        )
        run(*mcp, "--explicit", error="select a single local MCP definition")
        command = ["hug", "test", "double", "--interfaces"]
        run(*command, "--plan")
        assert not marker.exists()
        assert "from meter_demo import Units as meter_units" in run(
            "hug", "extensions", "stubs"
        )
        assert not marker.exists()
        run(
            sys.executable,
            "-I",
            "-c",
            "import hug; from hug.extensions import Kind, resolve; assert hug.meter_units is resolve(Kind.TYPE, 'meter_units')",
        )
        assert marker.exists()
        marker.unlink()
        (root / "units.py").write_text("""import hug
def scale(number: hug.meter_units) -> int:
    assert type(number) is int
    return number*2
""")
        (inspected,) = json.loads(
            run("hug", "extensions", "inspect", "meter-demo", "--source", "units.py")
        )
        assert inspected["types"] == [
            {"name": "meter_units", "field": "number", "line": 2}
        ]
        cases = []
        for number, expected in [
            (2, {"expect": 4}),
            (0, {"error": {"field": "number", "code": "outside_bounds"}}),
        ]:
            case = {"cli": [str(number)], "http": {"number": number}, **expected}
            for adapter in ("native", "browser"):
                if adapter in adapters:
                    case[adapter] = {"number": str(number)}
            cases.append(case)
        (root / "units.scale.hug.json").write_text(
            json.dumps({"version": 1, "cases": cases})
        )
        run("hug", "test", "units.py:scale", "--interfaces", "--plan")
        assert not marker.exists()
        run("hug", "test", "units.py:scale", "--interfaces")
        assert marker.exists()
        marker.unlink()
        widget = [
            sys.executable,
            "-I",
            "-c",
            """import sys
from hug import rendering
from hug.extensions import Widget
def page():
    return Widget("meter-demo","meter_count","Fallback", {"total":3})
for host in ("flutter","tui"):
    assert rendering.describe(page,None,None,widget_host=host)() == ("text",sys.argv[1])
""",
        ]
        run(*widget, "Measured 3")
        assert marker.exists()
        marker.unlink()
        config = root / "services.toml"
        settings = """[services.test]
transport="extension"
distribution="meter-demo"
backend="meter"
contract="meter"
config_hook="meter"
[services.test.options]
factor=3
"""
        client = [
            sys.executable,
            "-I",
            "-c",
            "import hug\nwith hug.use('test',config='services.toml') as client:\n assert client.scale(14)==42 and not hasattr(client,'internal')",
        ]
        config.write_text(settings.replace('contract="meter"', 'contract="absent"'))
        run(*client, error="Unknown interface hooks")
        assert not marker.exists()
        config.write_text(settings.replace("factor=3", "factor=-1"))
        run(*client, error="Choose a positive factor")
        assert marker.exists()
        marker.unlink()
        config.write_text(settings)
        run(*client)
        assert marker.exists()
        marker.unlink()
        if "mcp" in adapters:
            asyncio.run(check_mcp())
            assert marker.exists()
            marker.unlink()
        run(*command)
        assert marker.exists()
        marker.unlink()
        (root / "app.py").write_text("""import hug
@hug.example(number=2).named("Double").returns(4)
def double(number: int) -> int:
    assert not hasattr(hug, "meter_demo") and not hasattr(hug, "meter_units")
    return number*2
""")
        revision = json.loads(run(*command, "--plan"))["revision"]
        (root / "pyproject.toml").write_text(
            '[tool.hug.extensions]\ndisabled=["meter-demo"]'
        )
        run(
            *command,
            "--case",
            "1",
            "--adapter",
            "cli",
            "--review",
            revision,
            "--json",
            error="Review a fresh plan",
        )
        run(*command)
        assert not marker.exists()
        assert "PASS Observed" in run(
            "hug", "example", "app.py:double", keys="Three\n3\n6\nRUN\nAPPROVE\nSAVE\n"
        )
        assert not marker.exists()
        run("hug", "extensions", "inspect", "meter-demo", error="Missing or disabled")
        run(*mcp, error="No mcp hooks")
        run(*client, error="No backend hooks")
        run(*widget, "Fallback")
        assert "meter_report" not in run(*completion)
        assert not marker.exists()
    finally:
        run(*pip, "uninstall", "-y", "meter-demo")
    (root / "pyproject.toml").write_text(
        '[tool.hug.extensions]\nenabled=["meter-demo"]'
    )
    if options.studio:
        run(sys.executable, "-IB", str(studio), "--removed")
        assert not marker.exists()
    run("hug", "meter_report", "summary", error="pip install meter-demo")
    run(
        sys.executable,
        "-I",
        "-c",
        "import hug; hug.meter_demo",
        error="pip install meter-demo",
    )
    assert "meter_report" not in run(*completion)
    (root / "pyproject.toml").unlink()
    run("hug", "extensions", "inspect", "meter-demo", error="Missing or disabled")

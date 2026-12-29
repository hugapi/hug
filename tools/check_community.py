"""Run only in a disposable installed Hug environment with pip and fixture extras."""

import argparse
import asyncio
import importlib.metadata
import json
import re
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
    if "Processing a partition" in result.stdout + result.stderr:
        raise AssertionError("Private progress message reached subprocess output")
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
        events = []

        async def receive(fraction, total, message):
            events.append((fraction, total, message))
            if fraction == 0.5:
                (root / "observed").touch()

        response = await client.call_tool(
            "meter_double", {"number": 21}, progress_callback=receive
        )
        assert events == [(0.25, 1, None), (0.5, 1, None), (1, 1, None)], events
        assert response.structuredContent == {"result": 42}
        events.clear()
        assert (
            await client.call_tool(
                "meter_double", {"number": "bad"}, progress_callback=receive
            )
        ).isError
        assert not events
        assert (await client.call_tool("meter_hidden", {})).isError


def check_tasks():
    """Use only installed public hooks to observe a community decorator on a job."""
    script = Path(__file__).resolve().with_name("check_community_tasks.py")
    run(sys.executable, "-I", str(script))

    # A fresh worker must discover the same decorator and record the
    # progress of an implicitly submitted application function.
    config = root / "pyproject.toml"
    config.write_text(task_settings)
    try:
        job = run("hug", "task", "double", "21", "--enqueue").strip()
        run("hug", "worker", ".", "--once")
        state = json.loads(run("hug", "tasks", "inspect", job))
        assert state["state"] == "done" and state["attempt"] == 1
        history = run("hug", "tasks", "logs", job)
        assert "Processing a partition" not in history
        assert [
            e["fraction"] for e in json.loads(history) if e["kind"] == "progress"
        ] == [0.5, 1]
    finally:
        config.unlink()


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--base-only",
    action="store_true",
    help="Exercise CLI, HTTP and terminal in core-only CI.",
)
parser.add_argument(
    "--studio",
    action="store_true",
    help="Check the installed browser editor before and after wheel removal.",
)
parser.add_argument(
    "--tasks",
    action="store_true",
    help="Also check the installed task worker and MCP SDK.",
)
parser.add_argument(
    "--live",
    type=Path,
    metavar="TASK_SOURCE",
    help="Observe the community worker using an unpacked hug-tasks sdist (POSIX, requires --tasks).",
)
parser.add_argument(
    "--desktop-python",
    type=Path,
    metavar="PYTHON",
    help="Also run the private Linux desktop observer using a Python with AT-SPI.",
)
options = parser.parse_args()
if options.live:
    if not options.tasks or sys.platform == "win32":
        parser.error("--live requires --tasks and a POSIX terminal")
    options.live = options.live.resolve()
if options.desktop_python and (
    not options.live or options.base_only or sys.platform != "linux"
):
    parser.error(
        "--desktop-python requires --live and the full Linux renderer environment"
    )
studio = Path(__file__).resolve().parents[1] / "designer/tests/test_extension_panels.py"
adapters = ["python", "cli", "http", "tui"]
if not options.base_only:
    adapters.extend(["native", "browser", "flutter", "flutter_web"])
if not options.base_only or options.tasks:
    adapters.append("mcp")
if sys.prefix == sys.base_prefix or any(
    d.name == "meter-demo" for d in importlib.metadata.distributions()
):
    raise SystemExit("Use a disposable venv without meter-demo installed.")
# Reuse the trusted guide's code in the external build so changes to the
# walkthrough are checked by the same installed-wheel CI job.
guide = (Path(__file__).resolve().parents[1] / "docs/extensions.md").read_text("utf8")
decorator, application = re.findall(
    r"^```python\n(.*?)^```", guide, re.MULTILINE | re.DOTALL
)
(declaration,) = re.findall(r"^```json\n(.*?)^```", guide, re.MULTILINE | re.DOTALL)
(task_settings,) = re.findall(r"^```toml\n(.*?)^```", guide, re.MULTILINE | re.DOTALL)
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    for invalid in ("progress", "class", "ends_", "json", "hug"):
        run("hug", "extensions", "new", invalid, error="Choose")
        assert not (root / invalid).exists()
    run("hug", "extensions", "new", "meter_demo")
    project = root / "meter_demo"
    package = project / "meter_demo"
    marker = root / "imported"
    (package / "__init__.py").write_text(f"""
from pathlib import Path
from typing import Annotated
import hug
Units = Annotated[int, hug.Range(ge=1, le=10)]
Path({str(marker)!r}).touch()
def display(*, total):
    import hug
    return hug.text("Measured " + str(total))

def report(args):
    if args != ["summary"]:
        raise ValueError("Choose summary")
    print("Meter summary")

{decorator}
""")
    manifest = package / "hug-extension.json"
    data = json.loads(manifest.read_text())
    assert data == json.loads(declaration)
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
from pathlib import Path
import time
import hug

@hug.meter_demo()
def double(number: int) -> int:
    'Double one number.'
    double.measure(1, 4)
    result = 0
    for step in hug.progress(range(2), "private step"):
        if step:
            deadline = time.monotonic() + 5
            while not Path("observed").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError
                time.sleep(0.01)
        result += number
    return result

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
        run("hug", "extensions", "new", "meter_units", error="already claims")
        assert not (root / "meter_units").exists()
        assert not marker.exists()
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
        example = '@hug.example(number=2).named("Double").returns("50% 100% = 4")'
        (root / "app.py").write_text(
            application.replace("@hug.meter_demo()", example + "\n@hug.meter_demo()")
        )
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
        for action in ("ui", "web"):
            run(
                "hug",
                action,
                "--flutter",
                "--preview",
                "double",
                error="Use hug web --preview",
            )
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
        run(
            sys.executable,
            "-I",
            "-c",
            """
from pathlib import Path
from hug.extensions import execution, load_application
app = load_application(Path("app.py"))
events = []
with execution(events.append):
    assert app.double(2) == "50% 100% = 4"
assert [event.fraction for event in events] == [0.5, 1]
assert all(event.message == "Processing a partition" for event in events)
""",
        )
        assert marker.exists()
        marker.unlink()
        assert run("hug", "run", "double", "21").strip() == "50% 100% = 42"
        assert marker.exists()
        marker.unlink()
        if options.tasks:
            check_tasks()
            assert marker.exists()
            marker.unlink()
        if options.live:
            tools = Path(__file__).resolve().parent
            run(sys.executable, "-I", tools / "check_community_live.py", options.live)
            assert marker.exists()
            marker.unlink()
            if not options.base_only:
                exercise = [
                    tools.parent / "flutter/check_task_activity.py",
                    Path(sys.executable).with_name("hug"),
                    options.live,
                    "--worker",
                    tools / "community_activity_worker.py",
                ]
                run(sys.executable, *exercise)
                assert marker.exists()
                marker.unlink()
                if options.desktop_python:
                    run(options.desktop_python.absolute(), *exercise, "--desktop")
                    assert marker.exists()
                    marker.unlink()
        if "mcp" in adapters:
            asyncio.run(check_mcp())
            assert marker.exists()
            marker.unlink()
        assert f"{len(adapters)} passed, 0 failed" in run(*command)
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
        assert f"{len(adapters)} passed, 0 failed" in run(*command)
        assert not marker.exists()
        assert "PASS Observed" in run(
            "hug", "example", "app.py:double", keys="Three\n3\n6\nRUN\nAPPROVE\nSAVE\n"
        )
        assert not marker.exists()
        # Disabling fails closed for an app still referencing the alias.
        (root / "app.py").write_text(application)
        run(sys.executable, "-I", "app.py", error="disabled in pyproject.toml")
        retired = application.replace("@hug.meter_demo()\n", "").replace(
            "double.measure(step, 2)", 'format(step / 2, ".0%")'
        )
        (root / "app.py").write_text(retired)
        assert run("hug", "run", "double", "21").strip() == "50% 100% = 42"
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

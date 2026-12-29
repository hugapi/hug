"""Exercise a community line protocol in a disposable, installed Hug environment."""

import json
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path

if sys.prefix == sys.base_prefix or any(d.name == "line-demo" for d in distributions()):
    raise SystemExit(
        "Use a fresh virtual environment with pip, build, setuptools and wheel"
    )


def run(*args):
    return subprocess.run(
        args, check=True, cwd=app, text=True, capture_output=True, timeout=45
    ).stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    app = root / "app"
    app.mkdir()
    src = root / "source"
    package = src / "line_demo"
    package.mkdir(parents=True)
    (src / "pyproject.toml").write_text("""
[build-system]
requires=["setuptools>=77"]
build-backend="setuptools.build_meta"
[project]
name="line-demo"
version="0.1"
[project.entry-points."hug.extensions"]
line-demo="line_demo"
[tool.setuptools.package-data]
line_demo=["hug-extension.json"]
""")
    (package / "hug-extension.json").write_text(
        json.dumps(
            {
                "api": [1, 1],
                "hooks": [
                    {"kind": kind, "name": name, "target": "line_demo:" + target}
                    for kind, name, target in (
                        ("protocol", "line", "serve"),
                        ("group", "line", "serve"),
                        ("decorator", "line", "line"),
                        ("transport", "Line", "Line"),
                    )
                ],
            }
        )
    )
    (package / "__init__.py").write_text("""
import asyncio
from pathlib import Path
from hug import extensions, use

Path("loaded").touch()


def line():
    def register(fn):
        fn.line=True
        return fn
    return register


def serve(args,mode="line"):
    path,operation,word=args
    file,parts,load=next(extensions.application_sources(path))
    fn=vars(load())[operation]
    if not getattr(fn,"line",False):
        raise ValueError("Unregistered operation")
    async def respond():
        async with extensions.invocation(fn,{"word":word}) as messages:
            async for item in messages:
                print(item)
    asyncio.run(respond())


class Line:
    def __init__(self,exchange):
        use.bind_contract(self,"messages.pyi",lambda op,values:use.Response(exchange(op.name,values["word"]),200,{}))
""")
    (app / "pyproject.toml").write_text('[tool.hug.extensions]\nenabled=["line-demo"]')
    (app / "messages.py").write_text("""
import hug
@hug.line()
async def greet(word: str):
    yield "Hello"
    yield word
""")
    (app / "messages.pyi").write_text("def greet(word:str)->list[str]: ...")
    run(sys.executable, "-m", "build", "--no-isolation", str(src))
    run(
        sys.executable,
        "-I",
        Path(__file__).resolve().with_name("check_extension_boundaries.py"),
        src / "dist/*.tar.gz",
        src / "dist/*.whl",
    )
    pip = (sys.executable, "-m", "pip")
    run(*pip, "install", "--no-index", str(next((src / "dist").glob("*.whl"))))
    try:
        run("hug", "extensions", "check")
        assert "greet" in run("hug", "line", "messages.py", "--preview")
        assert not (app / "loaded").exists()
        run(
            sys.executable,
            "-I",
            "-c",
            """
import hug.use,subprocess
def exchange(name,word):
    return subprocess.check_output(["hug","serve","--interface","line","messages.py",name,word],text=True).splitlines()
assert hug.use.Line(exchange).greet("Lee")==["Hello","Lee"]
""",
        )
        assert (app / "loaded").exists()
    finally:
        run(*pip, "uninstall", "-y", "line-demo")
    run(
        sys.executable, "-I", "-c", 'import hug.use; assert not hasattr(hug.use,"Line")'
    )
    print("Community line adapter passed")

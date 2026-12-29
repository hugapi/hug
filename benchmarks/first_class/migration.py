"""Small porting probes, reported separately from the frozen applications."""

from cases import check


def http(app, routes, assertions, *, setup=None):
    if app.native:
        imports = "import hug\nfrom hug import TestClient"
        create = "app = hug.Group()"
        mount = "hug.mount(app)"
    else:
        imports = (
            "from fastapi import FastAPI\nfrom fastapi.testclient import TestClient"
        )
        create = "app = FastAPI()"
        mount = ""
    source = "\n".join([imports, setup or create, routes, mount])
    (app.cwd / "app.py").write_text(source)
    app.python(
        "-c",
        "from app import TestClient, app\nwith TestClient(app) as client:\n"
        + assertions,
    )


def literal(app):
    http(
        app,
        """
@app.get("/users/me")
def current() -> str:
    return "current"

@app.get("/users/{user}")
def lookup(user: str) -> str:
    return user
""",
        """
    assert client.get("/users/me").json() == "current"
    assert client.get("/users/sun").json() == "sun"
""",
    )


def lifespan(app, *, grouped=False):
    setup = (
        """
app = hug.Group()
@hug.lifespan
def start():
"""
        if app.native
        else """
from contextlib import asynccontextmanager
@asynccontextmanager
async def start(app):
"""
    )
    setup += """
    global ready
    ready = True
    yield
    ready = False
"""
    if app.native and grouped:
        setup = setup.replace("@hug.lifespan", "@app.lifespan")
    if not app.native:
        setup += "app = FastAPI(lifespan=start)"
    http(
        app,
        """
@app.get("/ready")
def state() -> bool:
    return ready
""",
        """
    result = client.get("/ready")
    assert result.status_code == 200 and result.json() is True, result.status_code
from app import ready
assert ready is False
""",
        setup=setup,
    )


def bare_body(app, *, explicit=False):
    http(
        app,
        """
from dataclasses import dataclass

@dataclass
class Item:
    name: str

@app.post("/items")
def add(item: Item) -> str:
    return item.name
""".replace(
            '@app.post("/items")',
            '@app.post("/items", inputs={"item": ("body", "")})'
            if app.native and explicit
            else '@app.post("/items")',
        ),
        """
    result = client.post("/items", json={"name": "seed"})
    assert result.status_code == 200 and result.json() == "seed", result.status_code
""",
    )


def preflight(app):
    setup = (
        None
        if app.native
        else """
from fastapi.middleware.cors import CORSMiddleware
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["GET"])
"""
    )
    http(
        app,
        """
@app.get("/stock")
def stock() -> int:
    return 1
""",
        """
    for origin in ("http://localhost:3000", "http://localhost:3001"):
        response = client.request("OPTIONS", "/stock", headers={
            "Origin": origin, "Access-Control-Request-Method": "GET"
        })
        allowed = response.headers.get("access-control-allow-origin")
        if origin.endswith("3000"):
            assert 200 <= response.status_code < 300 and allowed == origin, response.status_code
        else:
            assert allowed is None, allowed
""",
        setup=setup,
    )


def short_option(app):
    app.cli("users", "list", "-rreader", expected=["moon"])


def path_help(app):
    if app.native:
        source = """
import hug
app = hug.Group()
@app.cli("read")
def read(path: Annotated[Path, hug.Argument(help="Input file")]) -> str:
    return path.name
raise SystemExit(app.main())
"""
    else:
        source = """
import typer
app = typer.Typer()
@app.callback()
def root():
    pass
@app.command()
def read(path: Annotated[Path, typer.Argument(help="Input file")]):
    print(path.name)
app()
"""
    (app.cwd / "app.py").write_text(
        "from pathlib import Path\nfrom typing import Annotated\n" + source
    )
    app.cli("read", "--help", help_terms=["Input file"])
    result = app.run([app.bin / "python", "app.py", "read", "data/file.csv"])
    check(
        result.returncode == 0 and result.stdout.strip() in ('"file.csv"', "file.csv"),
        result.stderr or result.stdout,
    )


PROBES = {
    "Literal /users/me before /users/{user}": literal,
    "TestClient(app) runs mounted lifespan and cleanup": lifespan,
    "TestClient(app) with the lifespan on the group": lambda app: lifespan(
        app, grouped=True
    ),
    "Bare dataclass JSON with default binding": bare_body,
    "Bare dataclass JSON with explicit whole-body binding": lambda app: bare_body(
        app, explicit=True
    ),
    "CORS preflight allowlist (Hug defaults, FastAPI middleware)": preflight,
    "Attached short option -rreader": short_option,
    "Path positional with Argument help": path_help,
}

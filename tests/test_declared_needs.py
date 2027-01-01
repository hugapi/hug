"""hug check names an interface that an application uses and does not declare."""

import ast
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import hug
from hug import _group

ROOT = Path(__file__).resolve().parents[1]
HUG = Path(sys.executable).with_name("hug.exe" if sys.platform == "win32" else "hug")

CHECKING = """from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from hug import Command
"""


class DeclaredNeeds(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.app = self.folder / "app.py"

    def needs(self, source, *declared, project=None):
        """The extras that are missing, and the lines that need them."""
        if project is None and declared:
            project = (
                f'[project]\nname = "app"\ndependencies = {json.dumps(declared)}\n'
            )
        config = self.folder / "pyproject.toml"
        config.unlink(missing_ok=True)
        if project is not None:
            config.write_text(project, "utf-8")
        self.app.write_text(source, "utf-8")
        done = subprocess.run(
            [HUG, "check", "--json", self.app],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        found = [
            item
            for item in json.loads(done.stdout)["diagnostics"]
            if item["code"] == "HUG-NEED-001"
        ]
        self.texts = [f"{d['reason']} {d['correction']}" for d in found]
        return [
            (text.split("hug[")[1].split("]")[0], d["line"])
            for text, d in zip(self.texts, found, strict=True)
        ]

    def test_each_interface(self):
        command = "import hug\n\nmain = hug.Command(print).main\n"
        route = "import hug\n\n@hug.get('/a')\ndef a() -> str:\n    return ''\n"
        tool = "import hug\n\napp = hug.MCP('a')\n"
        for source, line, allowed, refused in (
            (command, 3, ("cli", "dev", "app", "mcp-sdk", "all"), (None,)),
            (route, 3, ("dev", "templates", "mcp-sdk", "everything"), (None, "cli")),
            (tool, 3, ("mcp", "mcp-sdk", "dev", "all"), (None, "cli")),
        ):
            for extra in (*allowed, *refused):
                with self.subTest(source=source, extra=extra):
                    named = f"hug[{extra}]==3.0.0a3" if extra else "hug>=3.0.0a3"
                    found = self.needs(source, "pillow", named)
                    self.assertEqual(
                        [at for _, at in found], [line] * (extra in refused)
                    )
        self.needs(command, "hug")
        self.assertEqual(
            self.texts,
            [
                (
                    "hug.Command needs hug[cli], which pyproject.toml does not list. "
                    'Add "hug[cli]" to the dependencies.'
                )
            ],
        )

    def test_groups(self):
        for source, missing in (
            ("import hug\ng = hug.Group()\ng.cli(print)\n", [("cli", 3)]),
            ("from hug import Group as G\ng = G('a')\nmain = g.main\n", [("cli", 3)]),
            ("import hug\ng: hug.Group = hug.Group()\ng.get('/a')\n", [("http", 3)]),
            (
                "import hug\ng = hug.Group(prefix='/a')\ng.cli(print)\n",
                [("http", 2), ("cli", 3)],
            ),
            ("import hug\nhug.Group().post('/a')(print)\n", [("http", 2)]),
            ("import hug\ng = hug.Group()\ng.include(hug.Group('a'))\n", []),
            # A name means what its own function says.
            (
                (
                    "import hug\ndef a():\n    g = hug.Group()\n"
                    "def b(g):\n    g.get('k')\n"
                ),
                [],
            ),
            ("import hug\ndef a():\n    import hug as h\nh = {}\nh.get('k')\n", []),
            ("import hug\ng = hug.Group()\ng = {}\ng.get('k')\n", []),
            (
                "import hug\ng = hug.Group()\ndef a():\n    g.get('/a')\n",
                [("http", 4)],
            ),
            # Decorators, defaults and annotations belong to the code around.
            (
                "import hug\ng = hug.Group()\n@g.get('/a')\ndef a(g: str):\n    g.get(1)\n",
                [("http", 3)],
            ),
            ("import hug\n@hug.get('/a')\ndef a(hug): ...\n", [("dev", 2)]),
            ("import hug\ndef a(hug=hug.Option()): ...\n", [("cli", 2)]),
            ("import hug\nf = lambda hug=hug.Option(): hug.get\n", [("cli", 2)]),
            # A value is read before its name changes.
            ("import hug\ng = hug.Group()\ng = g.get('/a')\n", [("http", 3)]),
            ("import hug\nhug = hug.Command(print)\nhug.get\n", [("cli", 2)]),
            ("import hug\ndef f[T: hug.Response](x: T) -> T: ...\n", [("dev", 2)]),
            ("import hug\nclass C[T: hug.Response]: ...\n", [("dev", 2)]),
            ("import hug\nhug.get: int\n", [("dev", 2)]),
            (
                "import hug\ntry: ...\nexcept OSError as hug:\n    hug.get('k')\n",
                [],
            ),
            ("import hug\nmatch {}:\n    case hug:\n        hug.get('k')\n", []),
            # One case does not take a name from the next, only from what follows.
            (
                (
                    "import hug\nmatch {}:\n    case hug: hug.get('k')\n"
                    "    case _: hug.get('/a')\nhug.Command(print)\n"
                ),
                [("dev", 4)],
            ),
            (
                "import hug\nmatch {}:\n    case hug.Response() as hug: hug.Command\n",
                [("dev", 3)],
            ),
            (
                (
                    "import hug\nmatch {}:\n    case 1: g = hug.Group()\n"
                    "    case _: pass\ng.get('/a')\n"
                ),
                [("http", 5)],
            ),
            (
                "import hug\n(g := hug.Group()).get('/a')\ng.cli\n",
                [("http", 2), ("cli", 3)],
            ),
            # Something else took the name.
            ("import hug\nimport other as hug\nhug.Command(print)\n", []),
            ("import hug\nfrom other import hug\nhug.Command(print)\n", []),
            ("import hug\nfrom . import hug\nhug.Command(print)\n", []),
            ("import hug\ng = hug.Group()\nfor g in [{}]:\n    g.get('k')\n", []),
            ("import hug\ng = hug.Group()\n[g.get('k') for g in [{}]]\n", []),
            ("import hug\ng = hug.Group()\ng, h = {}, 1\ng.get('k')\n", []),
            ("import hug\ng = hug.Group()\nwith x as g:\n    g.get('k')\n", []),
            ("import hug\ng = hug.Group()\ndef g(): ...\ng.get('k')\n", []),
            (
                "import hug\ng = hug.Group()\n[g for g in []]\ng.get('/a')\n",
                [("http", 4)],
            ),
            # Another object may have a method of the same name.
            ("import hug\ng = dict()\ng.get('a')\n", []),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.needs(source, "hug"), missing)

    def test_ways_to_import(self):
        for source, missing in (
            ("import hug as h\nh.Command(print)\n", [("cli", 2)]),
            ("from hug import Command\n", [("cli", 1)]),
            ("import hug.store\n", [("storage", 1)]),
            ("from hug.store import Store\n", [("storage", 1)]),
            ("def later():\n    import hug\n    hug.Command(print)\n", [("cli", 3)]),
            ("import hug\nhug.Command(print)\nhug.get('/a')(print)\n", [("dev", 3)]),
            # None of these needs an installed interface.
            ("import hug\nhug.local(print)\n", []),
            ("import hug\nhug.Comand(print)\n", []),
            ("import other as hug\nhug.Command(print)\n", []),
            ("try:\n    from hug import Command\nexcept ImportError:\n    pass\n", []),
            (CHECKING, []),
            (
                CHECKING + "else:\n    import hug\n    hug.Command(print)\n",
                [("cli", 6)],
            ),
            (
                (
                    "try:\n    import tomllib\nexcept ImportError:\n"
                    "    from hug import Command\n"
                ),
                [("cli", 4)],
            ),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.needs(source, "hug"), missing)

    def test_what_counts_as_declared(self):
        command = "import hug\nhug.Command(print)\n"
        missing = [("cli", 2)]
        head = '[project]\nname = "app"\n'
        for project, found in (
            (head + 'dependencies = ["hug-cli"]', []),
            (head + "dependencies = ['hug[cli]; python_version > \"3\"']", []),
            (head + "dependencies = []", missing),
            (head + 'optional-dependencies.shell = ["hug[cli]"]', []),
            (head + '[dependency-groups]\nshell = ["hug[cli]"]', []),
            # Nothing here says where Hug comes from.
            (head + 'dynamic = ["dependencies"]', []),
            # Each of these is a part of Hug, and not an application.
            ('[project]\nname = "hug-tui"\n', []),
            ("[tool.hug]\n", []),
            ("not toml", []),
            (None, []),
        ):
            with self.subTest(project=project):
                self.assertEqual(self.needs(command, project=project), found)

    def test_the_mcp_package_alone_is_not_the_interface(self):
        tool = "import hug\nhug.MCP('a')\n"
        self.assertEqual(self.needs(tool, "hug", "mcp"), [("mcp", 2)])
        self.assertEqual(self.needs(tool, "mcp", "hug[dev]"), [])
        more = "import hug\nhug.MCP('a', lifespan=x)\n"
        self.assertEqual(self.needs(more, "hug[mcp]"), [("mcp-sdk", 2)])
        self.assertEqual(self.needs(more, "hug[mcp-sdk]"), [])
        kept = (
            "import hug\napp = hug.MCP('a', requires=x)\n"
            "app.tool(title='A', requires=x)(print)\napp.run(transport='stdio')\n"
        )
        self.assertEqual(self.needs(kept, "hug[mcp]"), [])
        for line in (
            "app.resource('a:/b')",
            "@app.prompt\ndef a(): ...",
            "app.http_app()",
            "app.run(transport='http')",
            "app.run(port=1)",
            "app.tool(timeout=1)",
            "hug.MCP.Image",
            "hug.MCP('b').mount(app)",
            "MCP('b', lifespan=x)",
            "MCP.Result",
            "MCP().log('x')",
        ):
            source = f"import hug\nfrom hug import MCP\napp = hug.MCP('a')\n{line}\n"
            self.assertEqual(self.needs(source, "hug[mcp]"), [("mcp-sdk", 4)], line)
        other = "import hug\napp = hug.MCP('a')\napp = {}\napp.prompt\n"
        self.assertEqual(self.needs(other, "hug[mcp]"), [])

    def test_the_lists_follow_hug_mcp(self):
        source = ROOT / "crates/hug-source/src/parse/checks/needs.rs"
        held = source.read_text("utf-8").split('const MCP_MORE: &str = "')[1]
        names = held.split('"')[0].replace("\\\n", "").split()
        tree = ast.parse((ROOT / "packages/mcp/_hug_mcp/_server.py").read_text("utf-8"))
        more = next(
            node.value.args[0]
            for node in tree.body
            if isinstance(node, ast.Assign) and node.targets[0].id == "MORE"
        )
        self.assertEqual(names, ast.literal_eval(more))

    def test_a_terminal_and_storage(self):
        for source, found in (
            ("import hug\nhug.tui.form(print)\n", [("tui", 2)]),
            ("from hug import ui\n@ui.page('/')\ndef a(): ...\n", [("tui", 1)]),
            ("import hug\n@hug.ui('/a')\ndef a(): ...\n", [("dev", 2)]),
            ("import hug\n@hug.tui()\ndef a(): ...\n", [("dev", 2)]),
            ("from hug import tui\n@tui()\ndef a(): ...\n", [("dev", 2)]),
            ("from hug import ui as u\nu('/a')\n", [("dev", 2)]),
            ("from hug import store\n", [("storage", 1)]),
            (
                "import hug\nhug.store.memory()\nhug.Command(a)\n",
                [("storage", 2), ("cli", 3)],
            ),
        ):
            self.assertEqual(self.needs(source, "hug"), found, source)
            self.assertEqual(self.needs(source, "hug[dev]"), [], source)

    def test_formatter_discovery_is_inert(self):
        source = """import hug
raise AssertionError("must not import")
app=hug.Group()
@hug.output_format(to="text")
def display(value:int)->str:
    raise AssertionError
@app.format(int,to="json")
def numeric(value)->float:
    raise AssertionError
@hug.output_format.json_convert(bool)
def truth(value)->str:
    raise AssertionError
def read()->int:
    raise AssertionError
"""
        self.assertEqual(self.needs(source, "hug"), [])
        result = subprocess.run(
            [HUG, "inspect", self.app, "--json"], check=True, capture_output=True
        )
        self.assertEqual(
            [f["name"] for f in json.loads(result.stdout)["functions"]], ["read"]
        )
        self.assertEqual(
            self.needs("import hug\nhug.output_format.html('hello')", "hug"),
            [("dev", 2)],
        )

    def test_scripts(self):
        def script(*names):
            listed = json.dumps(names)
            return f"# /// script\n# dependencies = {listed}\n# ///\nimport hug\nhug.Command(print)\n"

        self.assertEqual(self.needs(script("hug")), [("cli", 5)])
        self.assertEqual(self.needs(script("hug[cli]")), [])
        # Hug runs this one itself, so Hug is there.
        self.assertEqual(self.needs(script("pillow")), [])

    def test_the_tables_follow_the_core(self):
        core = {*hug._CORE}
        for name in sorted(core | {*hug._INTERFACES, *hug._DEV.split()}):
            found = self.needs(f"from hug import {name}\n", "hug")
            expected = (
                []
                if name in core
                else [hug._INTERFACES[name].removeprefix("_hug_")]
                if name in hug._INTERFACES
                else ["mcp-sdk"]
                if name == "mcp"
                else ["dev"]
            )
            self.assertEqual([extra for extra, _ in found], expected, name)
        for name, owner in _group._METHODS.items():
            found = self.needs(f"import hug\nhug.Group().{name}\n", "hug")
            self.assertEqual(
                [extra for extra, _ in found], [owner.removeprefix("_hug_")], name
            )

        from _hug_cli import _options
        from hug import _registry

        for call, names in (
            ("hug.Group().cli", _registry._COMMAND),
            ("hug.Group().get", ["provide", "include", "response_model"]),
            ("hug.Option", _options._MORE["Option"].split()),
            ("hug.Argument", _options._MORE["Argument"].split()),
        ):
            for name in names:
                found = self.needs(f"import hug\n{call}({name}=1)\n", "hug[cli]")
                self.assertEqual([extra for extra, _ in found], ["dev"], (call, name))
        for result, missing in (("data", ["dev"]), ("stdout", ["dev"]), ("silent", [])):
            source = f"import hug\nhug.Group().cli(result={result!r})(print)\n"
            found = self.needs(source, "hug[cli]")
            self.assertEqual([extra for extra, _ in found], missing, result)
        for name in sorted(_group._SETTINGS):
            found = self.needs(f"import hug\nhug.Group({name}=1)\n", "hug")
            wanted = "http" if name in _group._HTTP else "dev"
            self.assertEqual([extra for extra, _ in found], [wanted], name)
        source = (ROOT / "packages/http/_hug_http/_routes.py").read_text("utf-8")
        taken = next(
            {part.target.id for part in node.body if isinstance(part, ast.AnnAssign)}
            for node in ast.parse(source).body
            if isinstance(node, ast.ClassDef) and node.name == "Options"
        )
        for name in ("path", "method", *sorted(taken)):
            found = self.needs(f"import hug\nhug.Group().get({name}=1)\n", "hug[http]")
            self.assertEqual(found, [], name)
        both = "import hug\nhug.Group().include(a, prefix='/a')\nhug.Command(print)\n"
        self.assertEqual(self.needs(both, "hug"), [("http", 2), ("cli", 3)])
        self.assertEqual(self.needs(both, "hug[cli,http]"), [])
        served = "from hug.asgi import Application\n"
        self.assertEqual(self.needs(served, "hug"), [("http", 1)])

    def test_the_extras_follow_the_core_package(self):
        text = (ROOT / "packages/core/pyproject.toml").read_text("utf-8")
        extras = tomllib.loads(text)["project"]["optional-dependencies"]

        def brings(name, seen=()):
            found = set()
            for item in extras[name]:
                package = item.split("==")[0].split(">=")[0].split(";")[0].strip()
                if package.startswith("hug["):
                    for inner in package[4:-1].split(","):
                        found |= brings(inner)
                found.add(package)
            return found

        uses = {
            "cli": "Command",
            "http": "TestClient",
            "dev": "get",
            "mcp": "MCP",
            "mcp-sdk": "mcp",
            "storage": "store",
            "tui": "tui",
        }
        packages = {
            "cli": "hug-cli",
            "http": "hug-http",
            "dev": "hug-dev",
            "mcp": "hug-mcp",
            "storage": "hug-storage",
            "tui": "hug-tui",
            "mcp-sdk": "mcp",
        }
        for extra in extras:
            inside = brings(extra)
            if "hug-dev" in inside:
                # A dependency of hug-dev, and what it has itself.
                inside |= {"hug-cli", "hug-http", "hug-storage", "hug-tui"}
            if {"hug-dev", "mcp"} <= inside:
                inside.add("hug-mcp")  # The fuller form has the same names.
            for need, name in uses.items():
                with self.subTest(extra=extra, need=need):
                    found = self.needs(f"from hug import {name}\n", f"hug[{extra}]")
                    self.assertEqual(not found, packages[need] in inside)


if __name__ == "__main__":
    unittest.main()

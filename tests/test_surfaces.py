"""A single selection contract for installed file adapters."""

import tempfile
import unittest
from pathlib import Path

from hug._surfaces import SURFACES, resolve, review

from hug import _worker


class Surfaces(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "app.py"

    def table(self, source, default, **overrides):
        self.path.write_text(source)
        module = _worker._load(self.path)
        for surface in SURFACES:
            with self.subTest(surface=surface):
                names = overrides.get(surface, default)
                plan = review(self.path, surface)
                self.assertEqual([e.source for e in plan.entries], names)
                if names:
                    self.assertEqual(
                        [fn.__name__ for fn, _ in resolve(module, plan)], names
                    )
                else:
                    with self.assertRaisesRegex(ValueError, "No "):
                        resolve(module, plan)

    def test_versioned_path_aliases(self):
        text = """import hug
@hug.get(("/item","/item/{key}"),versions=(False,0,"2"))
def read(key:int,hug_api_version):
    raise AssertionError("handler invoked")
@hug.get("/plain",versions=None)
def plain():
    raise AssertionError("handler invoked")
"""
        self.path.write_text(text + '\nraise AssertionError("imported")')
        plan = review(self.path, "serve")
        self.assertEqual(
            [e.name for e in plan.entries],
            [
                "/item",
                "/item/{key}",
                "/v0/item",
                "/v0/item/{key}",
                "/v2/item",
                "/v2/item/{key}",
                "/plain",
            ],
        )
        self.path.write_text(text)
        self.assertEqual(len(resolve(_worker._load(self.path), plan)), 7)
        self.path.write_text(text.replace("versions=None", "versions=get_versions()"))
        self.assertTrue(review(self.path, "serve").incomplete)

    def test_matrix(self):
        plain = "from math import sin\ndef _hidden(): pass\ndef add(a:int,b:int): return a+b\ndef subtract(a:int,b:int): return a-b\n"
        self.table(plain, ["add", "subtract"])
        self.table(plain + "__all__=[]", [])
        self.table(plain + "__all__=['sin','_hidden','subtract']", ["subtract"])
        mixed = (
            plain
            + """
import hug
def actor(): pass
def before(): pass
@hug.lifespan
def startup(): yield
g = hug.Group(callback=before)
@g.cli()
def nested(): pass
@hug.get(provide={'_actor':actor})
def protected(_actor=None): pass
@hug.web("sum")
def web_sum(): pass
"""
        )
        self.table(mixed, ["add", "subtract"], serve=["protected"], web=["web_sum"])
        self.table(
            mixed + "hug.mount(g)\n__all__=[]",
            [],
            run=["nested"],
            serve=["protected"],
            web=["web_sum"],
        )

    def test_group_setup_is_not_an_inferred_operation(self):
        setup = "def setup(): raise AssertionError('setup ran')\n"
        for declaration in (
            "app = hug.CLI()\n@app.callback\n" + setup,
            setup + "app = hug.CLI()\nprepare = setup\napp.callback(prepare)\n",
            setup + "app = hug.commands(callback=setup, name='team')\n",
            setup + "from hug import commands as group\napp = group(callback=setup)\n",
        ):
            with self.subTest(declaration=declaration):
                self.table(
                    "import hug\n"
                    + declaration
                    + "@app.cli\ndef show(): pass\nhug.mount(app)\ndef ordinary(): pass\n",
                    ["ordinary"],
                    run=["show"],
                )
                plan = review(self.path, "run")
                self.assertFalse(plan.incomplete)
                self.assertEqual(plan.excluded["setup"], "provider or callback")

    def test_a_group_filled_after_its_inclusion(self):
        self.table(
            """import hug
app = hug.CLI()
child = hug.CLI("child")
app.include(child)
@child.callback
def setup(): raise AssertionError("setup ran")
def ordinary(): pass
""",
            ["ordinary"],
        )
        self.table(
            """import hug
app = hug.CLI()
child = hug.CLI("child")
app.include(child)
hug_app = app
@child.cli
def late(): pass
hug.mount(app)
def ordinary(): pass
""",
            ["ordinary"],
            run=["late"],
        )

    def test_component_and_response_callbacks_are_not_tools(self):
        self.table(
            """import hug
from hug import table as grid
def rows(): return []
def more(): return []
def save(): pass
def done(): pass
def core(): return "ok"
def view():
    grid(rows)
    hug.table(reader=more)
    hug.form(function=save)
    return hug.Response(core(), background=done)
""",
            ["core", "view"],
        )

    def test_component_operations_and_background_roles(self):
        self.path.write_text("""import hug
def save(): pass
def done(): pass
def view():
    hug.form(save)
    hug.form(done)
    return hug.Response("ok", background=done)
""")
        module = _worker._load(self.path)
        self.assertEqual(_worker._select(module, "run", "save"), [(module.save, None)])
        with self.assertRaisesRegex(ValueError, "callback"):
            _worker._select(module, "run", "done")

    def test_refresh_does_not_infer_remote_operations(self):
        self.path.write_text("""import hug
def save(): pass
def recent(): return []
hug.refresh(recent, after=save)
""")
        for surface in SURFACES:
            with self.subTest(surface=surface):
                expected = [] if surface in ("serve", "mcp") else ["save", "recent"]
                self.assertEqual(
                    [e.source for e in review(self.path, surface).entries], expected
                )

    def test_formatter_is_not_a_raw_result_on_another_surface(self):
        self.path.write_text("""import hug
def public(value): return "redacted"
@hug.cli(output=public)
@hug.mcp()
def record(): return "sensitive"
""")
        module = _worker._load(self.path)
        with self.assertRaisesRegex(ValueError, "policy"):
            resolve(module, review(self.path, "mcp"))

    def test_terminal_module_and_decorator_coexist(self):
        from hug.tui import Application

        import hug
        from hug import tui

        self.assertIs(tui.Application, Application)
        self.assertTrue(callable(hug.tui))
        self.table("import hug\n@hug.tui()\ndef visible(): pass", [], tui=["visible"])

    def test_stack(self):
        self.table(
            "import hug\n@hug.get()\n@hug.cli()\n@hug.ui()\n@hug.web()\n@hug.tui()\n@hug.mcp()\ndef add(): return 1\n",
            ["add"],
        )

    def test_policy_and_collisions(self):
        for surface, decorator in SURFACES.items():
            with self.subTest(surface=surface):
                label = "/same" if surface == "serve" else "same"
                self.path.write_text(
                    f"import hug\n@hug.{decorator}('{label}')\ndef a(): pass\n@hug.{decorator}('{label}')\ndef b(): pass"
                )
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    review(self.path, surface)
                self.path.write_text(
                    "import hug\ndef actor(): pass\n@hug.get(provide={'_actor':actor})\n@hug.cli()\n@hug.ui()\n@hug.web()\n@hug.tui()\n@hug.mcp()\ndef bad(_actor=None): pass"
                )
                if surface != "serve":
                    with self.assertRaisesRegex(ValueError, "policy"):
                        resolve(_worker._load(self.path), review(self.path, surface))

    def test_dynamic_changes_never_promote_helpers(self):
        for source in (
            "def first(): pass\ndef second(): pass\nfirst=second\n",
            '__all__=["first"]\ndef first(): pass\n__all__.clear()\n',
            'import hug\ndef first(): pass\ngetattr(hug,"cli")()(first)\n',
        ):
            self.path.write_text(source)
            for surface in SURFACES:
                with self.subTest(surface=surface, source=source):
                    plan = review(self.path, surface)
                    self.assertTrue(plan.incomplete)
                    with self.assertRaises(ValueError):
                        resolve(_worker._load(self.path), plan)

    def test_nested_mounts_and_callbacks(self):
        self.table(
            """import hug
def actor(): pass
def setup(): pass
def helper(): pass
child=hug.Group("child", prefix="/v1",callback=setup)
parent=hug.Group("parent",prefix="/api")
@child.get("/item",provide={"_actor":actor})
def read(_actor=None): pass
@child.cli("show",aliases=["s"])
def display(): pass
parent.include(child,name="items")
hug.mount(parent)
""",
            ["helper"],
            run=["display"],
            serve=["read"],
        )
        self.assertEqual(review(self.path, "serve").entries[0].name, "/api/v1/item")
        self.assertEqual(review(self.path, "run").entries[0].name, "parent items show")

    def test_explicit_aliases_ignore_exports_and_keep_python_calls(self):
        self.path.write_text("""import hug
__all__=[]
@hug.ui(name="local")
@hug.web("online")
@hug.tui("terminal")
@hug.mcp("remote")
@hug.cli("sum")
@hug.get()
def add(a:int,b:int): return a+b
""")
        module = _worker._load(self.path)
        self.assertEqual(module.add(4, 5), 9)
        for key, label in zip(
            SURFACES,
            ("sum", "/add", "local", "online", "terminal", "remote"),
            strict=True,
        ):
            plan = review(self.path, key, True)
            [(fn, entry)] = resolve(module, plan)
            self.assertIs(fn, module.add)
            self.assertEqual(entry.name, label)

"""Explicit inclusion snapshots only the selected CLI contracts."""

import sys
import unittest
from types import ModuleType

from hug._registry import bindings

import hug


class CommandComposition(unittest.TestCase):
    def module(self, body):
        module = ModuleType("operations")
        previous = sys.modules.get(module.__name__)
        if previous is None:
            self.addCleanup(sys.modules.pop, module.__name__, None)
        else:
            self.addCleanup(sys.modules.__setitem__, module.__name__, previous)
        sys.modules[module.__name__] = module
        exec("import hug\n" + body, vars(module))  # noqa: S102
        return module

    def test_select_functions_across_modules(self):
        ops = self.module("""
@hug.cli(result="status", defaults={"ok": False})
def check(ok: bool = True) -> bool:
    return ok

@hug.cli(result="silent")
def save() -> str:
    return "saved"
@hug.cli()
def unrelated():
    raise AssertionError
""")
        app = hug.Group()
        app.include(ops.check, ops.save)
        runner = hug.CliRunner(app)
        self.assertEqual([e.name for e in bindings(app)], ["check", "save"])
        self.assertTrue(ops.check())
        self.assertEqual(runner.invoke(["check"]).exit_code, 1)
        self.assertEqual(runner.invoke(["check", "--ok"]).exit_code, 0)
        self.assertEqual(ops.save(), "saved")
        self.assertEqual(runner.invoke(["save"]).stdout, "")
        self.assertEqual(runner.invoke(["unrelated"]).exit_code, 2)

    def test_failures_are_atomic(self):
        ops = self.module("""
@hug.cli()
def first():
    raise AssertionError
def other():
    raise AssertionError
""")
        app = hug.Group()
        for invalid in (ops.first, ops.other):
            with self.assertRaises(ValueError):
                app.include(ops.first, invalid)
            self.assertEqual(bindings(app), ())

    def test_provider_denial_is_preserved(self):
        ops = self.module("""
def deny(request):
    raise PermissionError
@hug.cli(provide={"_actor": deny})
def read(_actor):
    raise AssertionError
""")
        app = hug.Group()
        app.include(ops.read)
        result = hug.CliRunner(app).invoke(["read"])
        self.assertEqual(result.exit_code, 1, result)
        self.assertIn("Permission denied", result.stderr)

    def test_plain_batch_and_registration_local_defaults(self):
        def check() -> bool:
            return False

        def ready() -> bool:
            return True

        app = hug.Group(cli_result="status")
        app.cli(check, ready)
        app.cli("query", output="json")(check)
        app.cli("value", result="data")(check)
        runner = hug.CliRunner(app)
        self.assertIs(check(), False)
        self.assertEqual(runner.invoke(["check"]).exit_code, 1)
        self.assertEqual(runner.invoke(["ready"]).stdout, "")
        for name in ("query", "value"):
            response = runner.invoke([name])
            self.assertEqual((response.exit_code, response.stdout), (0, "false\n"))
        other = hug.Group()
        self.assertIs(other.cli(check), check)
        self.assertEqual(hug.CliRunner(other).invoke(["check"]).stdout, "false\n")

    def test_nearest_group_wins_without_changing_child(self):
        app = hug.Group(cli_result="silent")
        child = hug.Group("child", cli_result="data")
        leaf = hug.Group("leaf")

        @leaf.cli()
        def count() -> int:
            return 3

        child.include(leaf)
        app.include(child)
        self.assertIsNone(bindings(leaf)[0].command_result)
        result = hug.CliRunner(app).invoke(["child", "leaf", "count"])
        self.assertEqual(result.stdout, "3\n")

    def test_atomic_batch_and_invalid_policies(self):
        def check() -> bool:
            return False

        def count() -> int:
            return 3

        app = hug.Group(cli_result="status")
        with self.assertRaises(TypeError):
            app.cli(check, count)
        with self.assertRaises(ValueError):
            app.cli(check, check)
        self.assertEqual(bindings(app), ())
        with self.assertRaises(ValueError):
            hug.Group(cli_result="auto")
        with self.assertRaises(ValueError):
            app.cli(output="json", result="data")(check)

    def test_included_status_is_strict_and_silent_override_wins(self):
        ops = self.module("""
@hug.cli()
def wrong():
    return 1
@hug.cli(result="silent")
def save() -> str:
    return "result"
""")
        app = hug.Group(cli_result="status")
        app.include(ops.wrong, ops.save)
        runner = hug.CliRunner(app)
        self.assertNotEqual(runner.invoke(["wrong"]).exit_code, 0)
        result = runner.invoke(["save"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))

    def test_parent_status_does_not_change_http_or_other_parent(self):
        child = hug.Group()

        @child.get("/enabled")
        @child.cli()
        def enabled() -> bool:
            return False

        app = hug.Group(cli_result="status")
        app.include(child)
        data = hug.Group()
        data.include(child)
        self.assertEqual(hug.CliRunner(app).invoke(["enabled"]).exit_code, 1)
        self.assertEqual(hug.CliRunner(data).invoke(["enabled"]).stdout, "false\n")
        with hug.TestClient(app) as client:
            response = client.get("/enabled")
            self.assertEqual(response.status_code, 200)
            self.assertIs(response.json(), False)

    def test_declared_denial_survives_every_registration(self):
        ops = self.module("""
events = []
def deny(request):
    events.append("deny")
    raise PermissionError
@hug.cli(provide={"_actor": deny})
def read(_actor=None):
    events.append("handler")
""")
        for style in ("include", "direct", "factory", "nested"):
            app = hug.Group()
            if style == "include":
                app.include(ops.read)
            elif style == "direct":
                app.cli(ops.read)
            elif style == "factory":
                app.cli()(ops.read)
            else:
                child = hug.Group()
                child.cli(ops.read)
                app.include(child)
            result = hug.CliRunner(app).invoke(["read"])
            self.assertEqual(result.exit_code, 1, result)
            self.assertEqual(ops.events, ["deny"])
            ops.events.clear()
        with self.assertRaisesRegex(ValueError, "provider"):
            hug.Group().cli(provide={"_actor": lambda request: "admin"})(ops.read)

    def test_nested_guards_before_handler(self):
        events = []

        def outer(request):
            events.append("outer")
            return True

        def deny(request):
            events.append("deny")
            return False

        app = hug.Group(requires=outer)
        child = hug.Group(requires=deny)

        @child.cli()
        def run():
            self.fail("handler ran")

        app.include(child)
        self.assertEqual(hug.CliRunner(app).invoke(["run"]).exit_code, 1)
        self.assertEqual(events, ["outer", "deny"])

    def test_declaration_override_and_option_default_precedence(self):
        ops = self.module("""
from typing import Annotated
@hug.cli("save", result="silent", defaults={"quiet":True})
def write(quiet:Annotated[bool,hug.Option(default=False)]=True):
    return quiet
@hug.cli()
def query(quiet:Annotated[bool,hug.Option(default=False)]=True):
    return quiet
@hug.cli()
def empty(value:Annotated[str|None,hug.Option(default=None)]="original"):
    return value is None
""")
        app = hug.Group()
        app.cli(ops.write, ops.query, ops.empty)
        app.cli("loud", output="json")(ops.write)
        app.cli("override", result="data", defaults={"quiet": False})(ops.write)
        run = hug.CliRunner(app)
        for name, expected in [
            ("save", ""),
            ("query", "false\n"),
            ("loud", "true\n"),
            ("override", "false\n"),
            ("empty", "true\n"),
        ]:
            response = run.invoke([name])
            self.assertEqual(
                (response.exit_code, response.stdout), (0, expected), response
            )
        self.assertTrue(ops.query())
        self.assertFalse(ops.empty())
        with self.assertRaises(TypeError):
            hug.Option(default=[])

    def test_postponed_status_is_checked_before_effects(self):
        events = []
        app = hug.Group(cli_result="status")

        def count() -> "int":
            events.append("called")
            return 3

        with self.assertRaisesRegex(TypeError, "result='data'"):
            app.cli(count)
        self.assertEqual(events, [])

    def test_wrapper_cannot_drop_private_denial(self):
        ops = self.module("""
from functools import wraps
events = []
def deny(request):
    events.append('deny')
    raise PermissionError
def wrap(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        return fn(*args, **kwargs)
    return wrapped
@wrap
@hug.cli(provide={'_a': deny}, result='status')
def read(_a=None) -> bool:
    events.append('read')
    return True
def other(): pass
""")
        for attach in (
            lambda g: g.cli(ops.read),
            lambda g: g.cli(ops.other, ops.read),
            lambda g: g.cli("show")(ops.read),
            lambda g: g.include(ops.read),
        ):
            app = hug.Group()
            with self.assertRaisesRegex(ValueError, "outside the wrapper"):
                attach(app)
            self.assertEqual(bindings(app), ())
        self.assertEqual(ops.events, [])

    def test_incompatible_status_is_atomic(self):
        for hint in (
            "list[int]",
            "Alias",
            "'Alias'",
            "'list[int]'",
            "bool | int",
            "Optional[bool]",
            "Union[int, str]",
        ):
            with self.subTest(hint=hint):
                ops = self.module(f"""
from typing import Optional, Union
Alias = list[int]
events = []
def provider(request): events.append("provider")
def before(): events.append("callback")
def good() -> bool: return True
@hug.cli(provide={{'_a': provider}})
def bad(_a=None) -> {hint}:
    events.append("handler")
    return []
""")
                child = hug.Group()
                child.include(ops.bad)
                for register in (
                    lambda g, ops=ops: g.cli(ops.good, ops.bad),
                    lambda g, ops=ops: g.cli(result="status", callback=ops.before)(
                        ops.bad
                    ),
                    lambda g, ops=ops: g.include(ops.bad),
                    lambda g, child=child: g.include(child),
                ):
                    app = hug.Group(cli_result="status")
                    with self.assertRaisesRegex(TypeError, "requires bool"):
                        register(app)
                    self.assertEqual(bindings(app), ())
                self.assertEqual(ops.events, [])

    def test_bound_method_is_not_a_decorator(self):
        with self.assertRaisesRegex(TypeError, "bound methods"):
            hug.Group().cli(self.module)

    def test_wrappers_without_policy_are_ordinary_commands(self):
        from functools import lru_cache, wraps

        def logged(fn):
            @wraps(fn)
            def record(*args, **kwargs):
                return fn(*args, **kwargs)

            return record

        app = hug.Group()

        @app.cli()
        @logged
        def total(count: int) -> int:
            return count * 2

        @lru_cache
        def cached(count: int) -> int:
            return total(count)

        app.cli(cached)
        for name in ("total", "cached"):
            result = hug.CliRunner(app).invoke([name, "3"])
            self.assertEqual((result.exit_code, result.stdout), (0, "6\n"), result)

    def test_declarations_outside_defining_module_fail_closed(self):
        ops = self.module("""
events = []
def deny(request):
    events.append("deny")
    raise PermissionError
def read(_a=None) -> bool:
    events.append("handler")
    return True
def ready() -> bool: return False
""")
        declaring = ModuleType("_declaring_app")
        declaring.read = ops.read
        declaring.ready = ops.ready
        declaring.deny = ops.deny
        exec(  # noqa: S102
            "import hug\nhug.cli(provide={'_a':deny})(read)\nhug.cli(result='status')(ready)",
            vars(declaring),
        )
        app = hug.Group()
        for fn in (ops.read, ops.ready):
            with self.assertRaisesRegex(ValueError, "CLI policy"):
                app.cli(fn)
            with self.assertRaisesRegex(ValueError, "CLI policy"):
                app.cli()(fn)
        self.assertEqual(bindings(app), ())
        self.assertEqual(ops.events, [])

    def test_other_group_and_bound_method_cannot_drop_provider(self):
        calls = []

        def deny(request):
            raise PermissionError

        class Library:
            def read(self, _a=None):
                calls.append(_a)

        lib = Library()
        first = hug.Group()
        first.cli(provide={"_a": deny})(lib.read)
        with self.assertRaisesRegex(ValueError, "CLI policy"):
            hug.Group().cli()(lib.read)

        def show(_a=None):
            calls.append(_a)

        first.get("/show", provide={"_a": deny})(show)
        second = hug.Group()
        second.cli(show)
        result = hug.CliRunner(second).invoke(["show"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("CLI provide=", result.stderr)
        self.assertEqual(calls, [])

    def test_wrapped_http_providers_cannot_fall_back_to_defaults(self):
        from functools import lru_cache, wraps

        events = []

        def deny(request):
            raise PermissionError

        for before in (True, False):

            def read(_a=None):
                events.append(_a)

            routes = hug.Group()
            if before:
                routes.get("/read", provide={"_a": deny})(read)

            @wraps(read, updated=())
            def wrapped(*args, _fn=read, **kwargs):
                return _fn(*args, **kwargs)

            cached = lru_cache(read)
            if not before:
                routes.get("/read", provide={"_a": deny})(read)
            for fn in (wrapped, cached):
                for factory in (True, False):
                    group = hug.Group()
                    if factory:
                        group.cli()(fn)
                    else:
                        group.cli(fn)
                    result = hug.CliRunner(group).invoke(["read"])
                    self.assertEqual(result.exit_code, 2, result)
                    self.assertIn("CLI provide=", result.stderr)
        self.assertEqual(events, [])

    def test_two_names_can_restate_a_guarded_command(self):
        events = []

        def guard(request):
            events.append("guard")
            return True

        def actor(request):
            return True

        def read(_actor=None) -> bool:
            events.append(_actor)
            return _actor

        for group in (hug.Group(requires=guard), hug.Group(requires=guard)):
            group.cli("changed", result="status", provide={"_actor": actor})(read)
            group.cli("query", output="json", provide={"_actor": actor})(read)
            runner = hug.CliRunner(group)
            result = runner.invoke(["changed"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(runner.invoke(["query"]).stdout, "true\n")
        self.assertEqual(events, ["guard", True] * 4)

    def test_frozen_callables_do_not_need_declaration_attributes(self):
        ops = self.module("""
from dataclasses import dataclass
@dataclass(frozen=True)
class Job:
    def __call__(self): return 1
hug.cli("job")(Job())
hug.cli("number")(int)
""")
        self.assertEqual([e.name for e in bindings(ops)], ["job", "number"])

    def test_default_only_declarations_cannot_be_lost(self):
        ops = self.module("""
from functools import wraps
events = []
@hug.cli("purge", defaults={"dry_run":True})
def purge(dry_run: bool=False):
    events.append(dry_run)
@wraps(purge)
def wrapped(*args, **kwargs): return purge(*args, **kwargs)
def external(dry_run: bool=False):
    events.append(dry_run)
""")
        declaring = ModuleType("_external_defaults")
        declaring.external = ops.external
        exec(  # noqa: S102
            "import hug\nhug.cli(defaults={'dry_run':True})(external)", vars(declaring)
        )
        for fn in (ops.wrapped, ops.external):
            group = hug.Group()
            with self.assertRaisesRegex(ValueError, "CLI policy"):
                group.cli(fn)
            with self.assertRaisesRegex(ValueError, "CLI policy"):
                group.cli()(fn)
            self.assertEqual(bindings(group), ())
        self.assertEqual(ops.events, [])
        self.assertEqual(vars(ops.purge), {})
        self.assertEqual(vars(ops.external), {})
        group = hug.Group()
        group.cli(ops.purge)
        self.assertEqual(hug.CliRunner(group).invoke(["purge"]).exit_code, 0)
        self.assertEqual(ops.events, [True])

    def test_immutable_callable_cannot_leave_an_unguarded_entry(self):
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class Job:
            def __call__(self, _a=None):
                raise AssertionError

        group = hug.Group()
        for settings in (
            {"requires": lambda request: False},
            {"provide": {"_a": lambda request: None}},
        ):
            with self.assertRaisesRegex(TypeError, "Python function"):
                group.cli("job", **settings)(Job())
            self.assertEqual(bindings(group), ())

    def test_external_instance_policy_and_plain_import(self):
        class Job:
            def __call__(self, dry_run: bool = False):
                return dry_run

        def plain() -> bool:
            return True

        module = ModuleType("_imported_jobs")
        module.job = Job()
        module.plain = plain
        exec(  # noqa: S102
            "import hug\nhug.cli('purge', defaults={'dry_run':True})(job)\nhug.cli()(plain)",
            vars(module),
        )
        group = hug.Group()
        with self.assertRaisesRegex(ValueError, "Job: cannot recover"):
            group.cli("purge")(module.job)
        self.assertEqual(bindings(group), ())
        group.cli(plain)
        self.assertEqual(hug.CliRunner(group).invoke(["plain"]).stdout, "true\n")

    def test_untrackable_policy_fails_before_registration(self):
        class Job:
            __slots__ = ()

            def __call__(self, dry_run: bool = False):
                return dry_run

        module = ModuleType("_slotted_job")
        module.job = Job()
        with self.assertRaisesRegex(TypeError, "weak reference"):
            exec(  # noqa: S102
                "import hug\nhug.cli('purge', defaults={'dry_run':True})(job)",
                vars(module),
            )
        self.assertEqual(bindings(module), ())

    def test_name_alone_does_not_require_policy_tracking(self):
        class Job:
            __slots__ = ()

            def __call__(self) -> int:
                return 3

        module = ModuleType("_named_job")
        module.job = Job()
        exec("import hug\nhug.cli('show')(job)", vars(module))  # noqa: S102
        group = hug.Group()
        group.cli("other")(module.job)
        self.assertEqual(hug.CliRunner(module).invoke(["show"]).stdout, "3\n")
        self.assertEqual(hug.CliRunner(group).invoke(["other"]).stdout, "3\n")

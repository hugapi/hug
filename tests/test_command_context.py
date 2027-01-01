"""CLI context belongs to one invocation and follows the selected command."""

import asyncio
import unittest
import warnings
from types import ModuleType

from hug._registry import bindings, protected
from hug.console import command_name, context

import hug


class CommandContexts(unittest.TestCase):
    def test_a_group_can_be_filled_after_it_was_included(self):
        events = []
        parent, late = hug.CLI(), hug.CLI()
        parent.include(late)
        self.assertFalse(parent.commands)

        @late.callback
        def prepare():
            events.append("setup")

        @late.cli
        def work():
            return "ready"

        self.assertEqual(hug.test.invoke(parent, "--help").exit_code, 0)
        self.assertEqual(events, [])
        self.assertEqual(hug.test.invoke(parent, "work").stdout, "ready\n")
        self.assertEqual(events, ["setup"])
        with self.assertRaisesRegex(ValueError, "only once"):
            late.callback(prepare)
        with self.assertRaisesRegex(ValueError, "before registering"):
            parent.callback(prepare)

    def test_a_mounted_group_is_complete(self):
        """The module has its operations already and would miss another one."""
        root, child = hug.CLI(), hug.CLI("inner")
        root.include(child)
        source = ModuleType("mounted")
        source.root = root
        exec("import hug\nhug.mount(root)", vars(source))  # noqa: S102
        for declare in (
            lambda: child.cli(lambda: None),
            lambda: child.callback(print),
            lambda: root.include(hug.CLI("more")),
            lambda: child.get("/late")(lambda: None),
        ):
            with self.assertRaisesRegex(ValueError, "before mounting"):
                declare()

    def test_a_check_added_around_a_function_later_still_guards_it(self):
        """Adding to an inner group counts for every group around it at once."""
        inner = hug.Group("inner")
        outer = hug.Group(requires=lambda: False)
        outer.include(inner)

        @inner.cli
        def purge():
            self.fail("refused commands never run")

        self.assertTrue(protected(purge))
        self.assertEqual(hug.test.invoke(outer, "inner", "purge").exit_code, 1)

    def test_callback_decorator_precedes_commands_and_survives_inclusion(self):
        events = []
        parent = hug.commands(callback=lambda: events.append("parent"))
        child = hug.CLI()

        @child.callback
        def prepare():
            events.append("child")

        @child.cli
        def copy(count: int):
            events.append(count)

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            parent.include(child)
            self.assertEqual(hug.test.invoke(parent, "copy", "--help").exit_code, 0)
            self.assertEqual(hug.test.invoke(parent, "copy", "x").exit_code, 2)
            self.assertFalse(events)
            result = hug.test.invoke(parent, "copy", "3")
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(events, ["parent", "child", 3])
        copy(1)
        prepare()
        self.assertEqual(events[-2:], [1, "child"])
        with self.assertRaisesRegex(ValueError, "only once"):
            child.callback(prepare)

    def test_late_callback_cannot_change_executable_commands(self):
        app = hug.CLI()
        with self.assertRaisesRegex(TypeError, "callable"):
            app.callback(None)

        @app.cli
        def run():
            return "ok"

        for parent in (None, hug.CLI()):
            if parent is not None:
                parent.include(app)
            with self.assertRaisesRegex(ValueError, "before registering"):
                app.callback(self.fail)
            self.assertEqual(hug.test.invoke(parent or app, "run").stdout, "ok\n")

    def test_initial_commands_and_local_names(self):
        seen = []

        def greet(name: str):
            seen.append(name)

        self.assertEqual(hug.CLI(commands=None).commands, {})
        sub = hug.CLI("users", commands=[greet, lambda: seen.append("anonymous")])
        snapshot = sub.commands
        self.assertEqual(snapshot, {"greet": greet})
        with self.assertRaises(TypeError):
            snapshot["other"] = greet

        @sub.cli(aliases=("ls",))
        def show():
            seen.append("show")

        self.assertNotIn("show", snapshot)
        self.assertEqual(sub.commands, {"greet": greet, "show": show})
        app = hug.commands(callback=lambda: seen.append("setup"))
        app.include(sub)
        self.assertEqual(app.commands, {"users greet": greet, "users show": show})
        self.assertEqual(app.resolve_command(["users", "ls"]), ("users show", show, []))
        self.assertEqual(hug.test.invoke(app, "users", "greet", "--help").exit_code, 0)
        self.assertEqual(seen, [])
        self.assertEqual(hug.test.invoke(app, "users", "greet", "Ada").exit_code, 0)
        self.assertEqual(seen, ["setup", "Ada"])

    def test_initial_commands_reject_invalid_batches_before_registration(self):
        def greet():
            pass

        for commands, error in (
            ([greet, greet], ValueError),
            ([greet, 1], TypeError),
            ("greet", TypeError),
            ({"greet": greet}, TypeError),
        ):
            with self.subTest(commands=commands), self.assertRaises(error):
                hug.CLI(commands=commands)
        greet.__name__ = ""
        self.assertEqual(hug.CLI(commands=[greet]).commands, {})
        with self.assertRaisesRegex(ValueError, "nonempty command name"):
            hug.CLI().cli(greet)

    def test_initial_commands_keep_source_and_requirements(self):
        seen = []

        def greet():
            seen.append("hello")

        def deny(request):
            seen.append("denied")
            return False

        app = hug.commands(commands=(greet,), requires=deny)
        self.assertEqual(app.commands, {"greet": greet})
        self.assertIs(bindings(app)[0].declaring_namespace, globals())
        result = hug.test.invoke(app, "greet")
        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(seen, ["denied"])

    def test_root_and_intermediate_group_exist_without_callbacks(self):
        app = hug.commands()
        sub = hug.CLI("sub")
        calls = []

        @sub.cli
        def child():
            calls.append(context())

        app.include(sub)
        result = hug.test.invoke(app, "sub", "child")
        self.assertEqual(result.exit_code, 0, result)
        (ctx,) = calls
        self.assertEqual((ctx.name, ctx.parent.name), ("child", "sub"))
        self.assertIs(ctx.root, ctx.parent.parent)
        self.assertIsNone(ctx.root.name)
        self.assertIsNone(ctx.root.parent)
        self.assertIs(ctx.root.root, ctx.root)
        self.assertIsNone(context())
        child()
        self.assertIsNone(calls[-1])

    def test_async_callbacks_and_handler_share_their_own_level(self):
        class Marker:
            pass

        class Specific(Marker):
            pass

        outer, inner = Marker(), Specific()
        calls = []

        async def setup():
            await asyncio.sleep(0)
            calls.append((context(), command_name()))
            context().obj = outer

        async def prepare_group():
            await asyncio.sleep(0)
            calls.append((context(), command_name()))
            self.assertIs(context().find_object(Marker), outer)
            self.assertIsNone(context().obj)
            context().obj = inner

        def prepare_command():
            calls.append((context(), command_name()))
            self.assertIs(context().find_object(object), inner)
            context().obj = False

        app = hug.commands(callback=setup)
        sub = hug.CLI("users", callback=prepare_group)

        @sub.cli(aliases=("new",), callback=prepare_command)
        async def create():
            await asyncio.sleep(0)
            calls.append((context(), command_name()))
            self.assertIs(context().find_object(bool), False)
            self.assertIs(context().find_object(Marker), inner)
            self.assertIs(context().root.find_object(Marker), outer)
            self.assertIsNone(context().find_object(str))

        app.include(sub)
        result = hug.test.invoke(app, "users", "new")
        self.assertEqual(result.exit_code, 0, result)
        root, group, leaf, handler = [ctx for ctx, _ in calls]
        self.assertIs(root, leaf.root)
        self.assertIs(group, leaf.parent)
        self.assertIs(leaf, handler)
        self.assertEqual(leaf.name, "create")
        self.assertEqual([name for _, name in calls], ["users create"] * 4)
        self.assertIsNone(context())

    def test_nested_failure_restores_caller_and_repeated_invocations_start_clean(self):
        roots = []

        def nested():
            inner = context()
            self.assertIs(inner, inner.root)
            self.assertIsNone(inner.name)
            self.assertIsNone(inner.find_object(str))
            inner.obj = "nested state"
            raise RuntimeError("internal error")

        def prepare():
            roots.append(context())
            self.assertIsNone(context().obj)
            context().obj = "outer state"

        app = hug.commands(callback=prepare)

        @app.cli
        def child(count: int):
            caller = context()
            result = hug.test.invoke(nested)
            self.assertEqual(result.exit_code, 1, result)
            self.assertIsInstance(result.exception, RuntimeError)
            self.assertIs(context(), caller)
            self.assertEqual(caller.find_object(str), "outer state")
            if count == 0:
                raise hug.Abort()

        runner = hug.CliRunner(app)
        for args, code in [
            (["child", "--help"], 0),
            (["child", "bad"], 2),
            (["child", "0"], 1),
            (["child", "1"], 0),
        ]:
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, code, result)
            if code == 1:
                self.assertIsInstance(result.exception, hug.Abort)
            self.assertNotIn("state", result.stdout + result.stderr)
            self.assertIsNone(context())
        first, second = roots
        self.assertIsNot(first, second)

    def test_default_action_shares_root_with_setup(self):
        seen = []

        def prepare():
            seen.append(context())
            context().obj = 0

        def welcome():
            seen.append(context())
            self.assertEqual(context().find_object(int), 0)

        result = hug.test.invoke(hug.commands(callback=prepare, default=welcome))
        self.assertEqual(result.exit_code, 0, result)
        root, handler = seen
        self.assertIs(root, handler)
        self.assertIsNone(root.parent)
        self.assertIsNone(context())

    def test_resolve_and_dispatch_fold_only_registered_words(self):
        calls = []
        app = hug.commands(callback=lambda: calls.append("setup"), case_sensitive=False)
        sub = hug.CLI("users")

        @sub.cli("show", aliases=("ls",))
        def show(value: str):
            calls.append((command_name(), value))

        app.include(sub)
        words = ["USERS", "Ls", "Show"]
        self.assertEqual(app.resolve_command(words), ("users show", show, ["Show"]))
        with self.assertRaises(LookupError):
            app.resolve_command(["users", "other"])
        with self.assertRaises(TypeError):
            app.resolve_command("users show")
        self.assertEqual(calls, [])
        result = hug.test.invoke(app, *words)
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["setup", ("users show", "Show")])
        self.assertEqual(words, ["USERS", "Ls", "Show"])
        exact = hug.commands()
        exact.include(sub)
        self.assertEqual(hug.test.invoke(exact, *words).exit_code, 2)
        self.assertEqual(len(calls), 2)

    def test_ambiguous_folded_aliases_fail_before_setup(self):
        calls = []
        app = hug.commands(callback=lambda: calls.append("setup"), case_sensitive=False)

        @app.cli("show")
        def show():
            calls.append("show")

        @app.cli("other", aliases=("SHOW",), hidden=True)
        def other():
            calls.append("other")

        result = hug.test.invoke(app, "show")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Conflicting case-insensitive", result.stderr)
        self.assertEqual(calls, [])

    def test_invalid_group_settings(self):
        with self.assertRaises(TypeError):
            hug.commands(case_sensitive="no")
        with self.assertRaises(TypeError):
            hug.commands(finish=lambda: None)

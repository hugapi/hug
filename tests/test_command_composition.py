"""Explicit inclusion snapshots only the selected CLI contracts."""

import sys
import unittest
from types import ModuleType
from unittest.mock import patch

import hug
from hug._registry import bindings


class CommandComposition(unittest.TestCase):
    def module(self, body):
        module = ModuleType("operations")
        self.enterContext(patch.dict(sys.modules, {module.__name__: module}))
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

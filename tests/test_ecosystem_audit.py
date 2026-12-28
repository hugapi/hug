"""The compatibility audit must distinguish denials, failures and missing evidence."""

import ast
import gzip
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "ecosystem"
spec = importlib.util.spec_from_file_location("ecosystem_audit", ROOT / "audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class EcosystemAudit(unittest.TestCase):
    def test_frozen_inputs_have_independent_expectations_and_plain_wrappers(self):
        packages = audit.targets()
        cases = {
            name: args for group in packages.values() for name, args in group.items()
        }
        self.assertEqual((len(packages), len(cases)), (20, 54))
        self.assertEqual(sum(map(len, packages.values())), len(cases))
        expected = json.loads((ROOT / "expected.json").read_text())
        self.assertEqual(cases.keys(), expected.keys())
        for name, args in cases.items():
            with self.subTest(name=name):
                plain = ast.parse(audit.wrapper(name, args))
                fixture = ast.parse(audit.wrapper(name, args, expected[name]))
                self.assertFalse(plain.body[-1].decorator_list)
                self.assertEqual(len(fixture.body[-1].decorator_list), 1)
                self.assertEqual(
                    ast.unparse(plain.body[-1]),
                    ast.unparse(fixture.body[-1]).split("\n", 1)[1],
                )
                call = plain.body[-1].body[1].value
                self.assertEqual(ast.unparse(call.func), name)
                self.assertEqual(len(call.args), len(args))

    def test_checked_in_baseline_covers_every_target_and_recounts(self):
        with gzip.open(ROOT / "baseline.json.gz", "rt") as stream:
            report = json.load(stream)
        self.assertEqual(report["manifest_sha256"], audit.DIGEST)
        self.assertEqual(report["counts"], audit.summarize(report["rows"]))
        self.assertEqual(
            [(row["package"], row["target"]) for row in report["rows"]],
            [
                (pkg, target)
                for pkg, group in audit.targets().items()
                for target in group
            ],
        )
        for row in report["rows"]:
            self.assertEqual(
                set(row["wrapper"]),
                {"python", "cli", "tui", "http", "native", "browser", "mcp"},
            )

    def test_manifest_change_is_refused_before_commands(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(audit, "ROOT", Path(root)),
        ):
            Path(root, "targets.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Unexpected manifest"):
                audit.targets()

    def test_stub_only_is_not_a_form(self):
        review = {
            "items": [
                {
                    "target": "lib.foo",
                    "source": "stub-package",
                    "declarations": ["(n: int) -> str"],
                }
            ]
        }
        with patch.object(
            audit,
            "command",
            side_effect=[
                (None, "missing"),
                (json.dumps(review), None),
                (None, "missing"),
            ],
        ):
            row = audit.static(".", "lib.foo")
        self.assertTrue(row["typed_input"])
        self.assertFalse(row["library"])
        self.assertFalse(row["form"])
        self.assertFalse(row["enabled"])

    def test_form_with_reason_remains_disabled(self):
        form = {
            "target": "lib.foo",
            "signature": "(x: int)",
            "parameters": [{"name": "x", "required": True, "control": "integer"}],
            "reason": "review needed",
        }
        with patch.object(
            audit,
            "command",
            side_effect=[
                (None, "missing"),
                (None, "missing"),
                (json.dumps(form), None),
            ],
        ):
            row = audit.static(".", "lib.foo")
        self.assertTrue(row["form"])
        self.assertFalse(row["enabled"])

    def test_trust_is_separate_from_conversion_and_representation(self):
        reply = json.dumps({"result": 4, "display": "4", "truncated": False})
        with patch.object(
            audit, "command", side_effect=[(None, "use --trust-library"), (reply, None)]
        ) as run:
            row = audit.direct(".", "lib.first", [[4, 5]], "4")
        self.assertTrue(row["trust_denial"])
        self.assertTrue(row["cli"])
        self.assertTrue(row["result_match"])
        self.assertTrue(row["conversion_match"])
        self.assertEqual(
            run.call_args_list[0].args, (".", "run", "lib.first", "[4, 5]")
        )
        self.assertIn("--trust-library", run.call_args.args)

    def test_terminal_uses_one_json_array_for_variadic_arguments(self):
        values = [{"a": 1}, {"b": 2}]
        with (
            patch.object(audit, "static", return_value={"varargs_at": 0}),
            patch.object(audit, "command", return_value=(None, "missing")),
            patch.object(audit, "terminal", return_value="displayed") as terminal,
            patch.object(audit, "interfaces", return_value=({}, None)),
        ):
            audit.probe(("toolz", "toolz.merge", values, "merged", False))
        self.assertEqual(terminal.call_args.args[1], [values])

    def test_an_invocation_can_display_a_different_result(self):
        reply = json.dumps({"result": "4", "display": "4", "truncated": False})
        with patch.object(audit, "command", side_effect=[("4", None), (reply, None)]):
            row = audit.direct(".", "lib.foo", ["4"], "four")
        self.assertTrue(row["untrusted_success"])
        self.assertTrue(row["cli"])
        self.assertFalse(row["result_match"])
        self.assertIsNone(row["conversion_match"])

    def test_missing_or_malformed_response_is_not_a_result(self):
        for response in [(None, "timeout"), ("{}", None), ("oops", None)]:
            with patch.object(
                audit, "command", side_effect=[(None, "not found"), response]
            ):
                row = audit.direct(".", "lib.foo", [], "None")
            self.assertFalse(row["trust_denial"])
            self.assertFalse(row["cli"])
            self.assertIsNone(row["result_match"])
            self.assertTrue(row["error"])

    def test_denied_fixture_does_not_hide_plain_wrapper_results(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(
                audit,
                "command",
                side_effect=[("ok", None), ("case 1 http: FAIL", "failure")],
            ),
            patch.object(audit, "terminal", return_value="matched"),
        ):
            results, error = audit.interfaces(root, "lib.foo", ["x"], "ok")
        self.assertTrue(results["cli"])
        self.assertTrue(results["tui"])
        self.assertFalse(results["http"])
        self.assertIsNone(results["mcp"])
        self.assertEqual(error, "failure")

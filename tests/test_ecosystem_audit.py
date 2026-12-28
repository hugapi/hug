"""The compatibility audit must distinguish denials, failures and missing evidence."""

import ast
import gzip
import hashlib
import importlib.util
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "ecosystem"
spec = importlib.util.spec_from_file_location("ecosystem_audit", ROOT / "audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
spec = importlib.util.spec_from_file_location(
    "ecosystem_transports", ROOT / "transports.py"
)
transports = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transports)


class EcosystemAudit(unittest.TestCase):
    def test_holdout_is_independent_and_comparisons_preserve_types(self):
        runner = runpy.run_path(str(ROOT / "holdout.py"))
        for name, key in [("holdout.json", "DIGEST"), ("requirements.txt", "LOCK")]:
            self.assertEqual(
                hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), runner[key]
            )
        groups = json.loads((ROOT / "holdout.json").read_text())["cases"]
        names = {name for group in groups.values() for name in group}
        self.assertEqual(
            (len(groups), len(names), sum(map(len, groups.values()))), (22, 51, 51)
        )
        for group in audit.targets().values():
            self.assertTrue(names.isdisjoint(group))
        self.assertFalse(runner["matches"]([True], [1]))
        self.assertFalse(runner["matches"]("<Series>", [4, 2]))
        self.assertTrue(runner["matches"]({"b": 1, "a": 2}, {"a": 2, "b": 1}))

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

    def test_navigation_requires_visible_child_and_distribution(self):
        rows = [
            {"package": package, "target": name}
            for package, name in [
                ("Pillow", "PIL.Image.new"),
                ("Pillow", "PIL.Image.other"),
                ("Pillow", "PIL.private.new"),
                ("Other", "PIL.Image.new"),
            ]
        ]
        replies = [
            {"distributions": [{"name": "pillow", "roots": ["PIL"]}]},
            {"module": "PIL", "children": ["PIL.Image"], "symbols": []},
            {"module": "PIL.Image", "symbols": [{"name": "new"}]},
        ]
        with patch.object(
            audit, "command", side_effect=[(json.dumps(r), None) for r in replies]
        ):
            audit.navigation(".", rows)
        self.assertEqual([r["reachable"] for r in rows], [True, False, False, False])
        self.assertEqual(rows[0]["navigation"], ["PIL", "PIL.Image"])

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
                (
                    json.dumps(
                        {
                            "target": "lib.foo",
                            "symbols": [
                                {k: v for k, v in form.items() if k != "target"}
                            ],
                        }
                    ),
                    None,
                ),
            ],
        ):
            row = audit.static(".", "lib.foo")
        self.assertTrue(row["form"])
        self.assertTrue(row["shared_catalog_match"])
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
            patch.object(audit, "transport_results", return_value={}),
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

    def test_reversible_differences_do_not_change_literal_scores(self):
        expected = json.loads((ROOT / "expected.json").read_text())
        for name, output in [
            ("idna.encode", "b'example.com'"),
            ("msgpack.packb", repr(bytes.fromhex(expected["msgpack.packb"]))),
            ("toolz.partition_all", [[1, 2], [3]]),
            ("toolz.frequencies", {"a": 3, "b": 1, "n": 2}),
        ]:
            reply = json.dumps(
                {"result": output, "display": str(output), "truncated": False}
            )
            with patch.object(
                audit, "command", side_effect=[(None, "denied"), (reply, None)]
            ):
                row = audit.direct(".", name, [], expected[name])
            self.assertFalse(row["result_match"])
            self.assertTrue(row["semantic_match"])
            self.assertFalse(audit.semantic_match(name, output, expected[name], True))
        for name, output in [
            ("toolz.partition_all", [[True, 2], [3]]),
            ("toolz.frequencies", {"a": 3, "b": True, "n": 2}),
            ("toolz.partition_all", [1, 2, 3]),
            ("idna.encode", "b'example.org'"),
            ("jinja2.Template", "<Template>"),
            ("rich.color.Color.parse", ["red", 1, 1, None]),
            ("PIL.Image.new", "<PIL.Image.Image image mode=RGB size=2x3>"),
        ]:
            self.assertFalse(audit.semantic_match(name, output, expected[name]))

    def test_fields_follow_transport_schema_without_replacing_arguments(self):
        fields = [
            {"name": "n", "kind": "POSITIONAL_ONLY"},
            {"name": "tail", "kind": "VAR_POSITIONAL"},
            {"name": "option", "kind": "KEYWORD_ONLY"},
        ]
        args = [2, {"x": 1}, {"y": 2}]
        schema = {
            "properties": {
                "n": {"type": "integer"},
                "tail": {"type": ["string", "null"]},
            }
        }
        self.assertEqual(
            transports.arguments(fields, args), {"n": "2", "tail": json.dumps(args[1:])}
        )
        self.assertEqual(
            transports.arguments(fields, args, schema),
            {"n": 2, "tail": json.dumps(args[1:])},
        )
        schema["properties"]["tail"]["type"] = ["array", "null"]
        self.assertEqual(
            transports.arguments(fields, args, schema), {"n": 2, "tail": args[1:]}
        )
        with self.assertRaisesRegex(ValueError, "Too many"):
            transports.arguments(fields[:1] + fields[2:], args)

    def test_session_denial_does_not_dispatch_or_change_selection(self):
        opened = {"explorer": {"module": "idna", "symbol": "encode", "external": True}}
        blocked = {"symbols": [{"name": "encode", "reason": "blocked"}]}
        with patch.object(transports, "request", side_effect=[opened, blocked]) as send:
            with self.assertRaisesRegex(ValueError, "blocked"):
                transports.explorer(send, "idna.encode", ["example.com"])
            self.assertEqual(send.call_count, 2)
        with patch.object(transports, "request", return_value=opened) as send:
            with self.assertRaisesRegex(ValueError, "selection"):
                transports.explorer(send, "idna.decode", ["example.com"])
            send.assert_called_once_with({"action": "open"})

    def test_transport_missing_response_and_denial_stay_separate_from_mismatch(self):
        lines = [
            ["native_session", {"output": "b'example.com'"}],
            ["web_session", {"error": "blocked"}],
            ["http", {"output": "different"}],
        ]
        with patch.object(audit.subprocess, "Popen") as process:
            process.return_value.__enter__.return_value.communicate.return_value = (
                "\n".join(map(json.dumps, lines)),
                "",
            )
            results = audit.transport_results("/tmp/work", "idna.encode", "example.com")
        self.assertFalse(results["native_session"]["result_match"])
        self.assertTrue(results["native_session"]["semantic_match"])
        self.assertIsNone(results["web_session"]["semantic_match"])
        self.assertFalse(results["http"]["semantic_match"])
        self.assertFalse(results["mcp_call"]["success"])
        self.assertIn("stopped", results["mcp_call"]["error"])

    def test_worker_refuses_unreviewed_target_before_launch(self):
        with tempfile.TemporaryDirectory() as root:
            results = audit.transport_results(root, "unreviewed.example", "ignored")
        for key in audit.TRANSPORTS:
            self.assertIn("outside the reviewed manifest", results[key]["error"])
            self.assertFalse(results[key]["success"])

    def test_summary_keeps_transports_independent_of_original_counts(self):
        with gzip.open(ROOT / "baseline.json.gz", "rt") as stream:
            report = json.load(stream)
        for index, row in enumerate(report["rows"]):
            row["semantic_match"] = False
            row["transports"] = {
                key: {
                    "success": index <= number,
                    "result_match": False,
                    "semantic_match": index == number,
                }
                for number, key in enumerate(audit.TRANSPORTS)
            }
        counts = audit.summarize(report["rows"])
        self.assertEqual(counts.pop("semantic_match"), 0)
        scores = counts.pop("transports")
        self.assertEqual(counts, report["counts"])
        for index, key in enumerate(audit.TRANSPORTS):
            self.assertEqual(
                scores[key],
                {"success": index + 1, "result_match": 0, "semantic_match": 1},
            )

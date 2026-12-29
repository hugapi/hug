"""Only execute reviewed saved drafts and distinguish their CLI outcomes."""

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "ecosystem"
spec = importlib.util.spec_from_file_location("generated", ROOT / "generated.py")
generated = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generated)


class GeneratedEcosystem(unittest.TestCase):
    def test_frozen_scope(self):
        cases = {n for group in generated.audit.targets().values() for n in group}
        self.assertEqual(len(cases), 54)
        self.assertEqual(
            cases - generated.REVIEWED.keys(),
            {"msgpack.Packer", "pydantic.SecretStr"},
        )
        self.assertLessEqual(generated.SELECTED.keys(), generated.REVIEWED.keys())
        for digest in [
            *generated.REVIEWED.values(),
            *(d for _, d in generated.SELECTED.values()),
        ]:
            self.assertEqual(len(bytes.fromhex(digest)), 32)

    def test_receiver_match_is_distinct_from_conversion_success(self):
        outcome = {"cli": True, "match": False, "reviewed": True, "generated": True}
        record = {
            "default": outcome,
            "selected": None,
            "method": dict(outcome, match=True),
            "manual": outcome,
        }
        both = dict(record, default=dict(outcome, match=True))
        summary = generated.summarize([record, both])
        self.assertEqual(summary["default_or_selected"]["match"], 1)
        self.assertEqual(summary["default_or_selected_or_method"]["match"], 2)
        self.assertEqual(summary["manual"]["match"], 0)
        self.assertEqual(generated.arguments("pint.Unit", ["kilogram"]), ["kilogram"])

    def test_bindings_preserve_values(self):
        merge = [{"a": 1}, {"b": 2}]
        option, data = generated.arguments("toolz.merge", merge)
        self.assertEqual(option, "--dicts")
        self.assertEqual(json.loads(data), merge)
        self.assertEqual(
            generated.arguments("bs4.BeautifulSoup", ["<p>Hello</p>", "html.parser"]),
            ["--markup", "<p>Hello</p>", "--features", '"html.parser"'],
        )
        self.assertEqual(
            generated.arguments("PIL.Image.new", ["RGB", [2, 3], "blue"]),
            ["RGB", "[2, 3]", "--color", "blue"],
        )

    def test_refuse_changed_or_missing_source(self):
        for source, parsed in [
            (None, False),
            (b"def broken(", False),
            (b"def encode(s): return s\nextra()", True),
        ]:
            with self.subTest(source=source):

                def command(directory, *args, source=source):
                    self.assertEqual(args, ("adapt", "idna.encode"))
                    if source:
                        Path(directory, "idna_encode.py").write_bytes(source)
                    return "def encode(s): return s", None

                with patch.object(generated.audit, "command", command):
                    row = generated.adapt(
                        "idna.encode",
                        ["example.com"],
                        "example.com",
                        [],
                        generated.REVIEWED["idna.encode"],
                    )
                self.assertEqual(row["generated"], parsed)
                self.assertFalse(row["reviewed"])
                self.assertIsNone(row["cli"])
                self.assertIsNone(row["match"])
                self.assertTrue(row["error"])

    def test_only_exact_saved_bytes_and_distinct_outcomes(self):
        source = b"def encode(s): return s\n"
        digest = hashlib.sha256(source).hexdigest()
        flags = ["--bytes", "ascii"]
        for output, error, match in [
            ("example.com", None, True),
            ("wrong", None, False),
            (None, "timeout", None),
        ]:

            def command(directory, *args, output=output, error=error):
                path = Path(directory, "idna_encode.py")
                if args[0] == "adapt":
                    self.assertEqual(args, ("adapt", "idna.encode", *flags))
                    path.write_bytes(source)
                    Path(directory, "extra.py").touch()
                    return "", None
                self.assertEqual(args, ("run", "idna_encode.py:encode", "example.com"))
                self.assertEqual(path.read_bytes(), source)
                self.assertFalse(Path(directory, "extra.py").exists())
                return output, error

            with patch.object(generated.audit, "command", command):
                row = generated.adapt(
                    "idna.encode", ["example.com"], "example.com", flags, digest
                )
            self.assertTrue(row["reviewed"])
            self.assertEqual(row["cli"], error is None)
            self.assertIs(row["match"], match)

    def test_representation_and_counts(self):
        self.assertTrue(
            generated.matches("PIL.ImageColor.getrgb", "[128,64,32]", "(128, 64, 32)")
        )
        self.assertTrue(generated.matches("attrs.converters.to_bool", "true", "True"))
        self.assertFalse(generated.matches("more_itertools.first", "[", "4"))
        self.assertFalse(generated.matches("yaml.safe_load", '{"a":1}', "{'a': True}"))
        success = {"generated": True, "reviewed": True, "cli": True, "match": True}
        failure = dict(success, match=False)
        counts = generated.summarize(
            [
                {"default": failure, "selected": success, "manual": success},
                {"default": failure, "selected": None, "manual": success},
            ]
        )
        self.assertEqual(counts["default"]["match"], 0)
        self.assertEqual(counts["selected"]["cases"], 1)
        self.assertEqual(counts["manual"]["match"], 2)

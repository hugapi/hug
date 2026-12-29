"""Exercise the installed generator, then deliberately run reviewed examples."""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _adapt, _stdlib


class AdaptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="hug adapt ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        binary = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
        self.hug = Path(os.environ.get("HUG_BIN", binary))

    def command(self, *args, status=0, inputs=""):
        result = subprocess.run(
            args,
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            input=inputs,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr if status else result.stdout

    def adapt(self, *args, status=0):
        return self.command(
            sys.executable, "-IB", "-m", "hug._adapt", *args, status=status
        )

    @unittest.skipUnless(importlib.util.find_spec("pandas"), "requires pandas")
    def test_table_guidance_keeps_preview_and_file_identical(self):
        for choice in ("records", "columns"):
            with self.subTest(choice=choice):
                path = self.root / f"{choice}.py"
                args = [self.hug, "adapt", "pandas.DataFrame", "--result", choice]
                for flags in (["--preview"], ["--output", str(path)]):
                    reply = subprocess.run(
                        [*args, *flags],
                        check=False,
                        cwd=self.root,
                        capture_output=True,
                        timeout=30,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                    )
                    self.assertEqual(reply.returncode, 0, reply)
                    self.assertIn(b"omit the DataFrame index", reply.stderr)
                    self.assertIn(b".reset_index()", reply.stderr)
                    if "--preview" in flags:
                        self.assertFalse(path.exists())
                        preview = reply.stdout
                self.assertEqual(path.read_bytes(), preview)
                self.assertNotIn(b"omit the DataFrame index", preview)
                ast.parse(preview)

    def test_target_help_explains_table_index_loss(self):
        help_text = self.command(self.hug, "adapt", "pandas.DataFrame", "--help")
        self.assertIn("omit the DataFrame index", " ".join(help_text.split()))
        self.assertIn(".reset_index()", help_text)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_preview_is_exact_and_saves_never_replace(self):
        preview = self.adapt("math.sqrt", "--preview")
        self.assertIn("def sqrt(x: float) -> float:", preview)
        self.assertIn("return _call(x)", preview)
        self.assertEqual(list(self.root.iterdir()), [])
        self.adapt("math.sqrt")
        path = self.root / "math_sqrt.py"
        self.assertEqual(path.read_bytes(), preview.encode())
        self.assertIn("number", self.command(self.hug, "inspect", "math_sqrt.py:sqrt"))
        self.assertEqual(
            self.command(self.hug, "run", "math_sqrt.py:sqrt", "9").strip(), "3.0"
        )
        path.write_bytes(b"# my edits\n")
        self.assertIn("already exists", self.adapt("math.sqrt", status=2))
        self.assertEqual(path.read_bytes(), b"# my edits\n")

    @unittest.skipIf(os.name == "nt", "symlink privilege varies")
    def test_fallback_guidance_is_visible_on_preview_and_save(self):
        preview = self.adapt("builtins.reversed", "--preview")
        saved = self.command(self.hug, "adapt", "builtins.reversed")
        for output in (preview, saved):
            self.assertIn("sequence stays text", output)
            self.assertIn("--json-input sequence", output)
            self.assertIn("--result items", output)
            self.assertIn("100", output)
            self.assertIn("--result text", output)
            self.assertIn("--result array", output)
        self.assertEqual((self.root / "builtins_reversed.py").read_text(), preview)
        self.assertIn("return _call(sequence)", preview)
        self.assertNotIn("_json.loads", preview)
        self.assertNotIn("_islice", preview)

        selected = self.adapt(
            "builtins.reversed",
            "--preview",
            "--json-input",
            "sequence",
            "--result",
            "items",
        )
        self.assertNotIn("stays text", selected)
        self.assertNotIn("--result text", selected)
        self.assertIn("_json.loads(sequence)", selected)
        self.assertIn("_islice(_result, 100)", selected)
        self.assertNotIn("--result", self.adapt("math.sqrt", "--preview"))

    def test_text_control_and_scalar_overload_can_hide_other_shapes(self):
        module, form = _adapt._select("math.sqrt")
        value = dict(
            form["parameters"][0],
            annotation="Scalar",
            resolved="str | int",
            control="text",
        )
        form.update(parameters=[value], variants=[{"returns": "Array"}], overloads=2)
        source = _adapt._render(module, form)
        self.assertIn("--json-input x", source)
        self.assertIn("--overload N", source)
        self.assertIn("--result array", source)
        self.assertIn("return _call(x)", source)
        self.assertNotIn(
            "--json-input", _adapt._render(module, form, json_inputs=["x"])
        )

    def test_each_opaque_input_has_a_separate_choice(self):
        source = self.adapt("operator.getitem", "--json-input", "a", "--preview")
        self.assertNotIn("--json-input a", source)
        self.assertIn("--json-input b", source)
        self.assertIn("return _call(_json.loads(a), b)", source)

    def test_dangling_link_is_not_followed(self):
        (self.root / "out.py").symlink_to("missing.py")
        self.assertIn(
            "already exists", self.adapt("math.sqrt", "--output", "out.py", status=2)
        )
        self.assertFalse((self.root / "missing.py").exists())

    def test_no_writes_on_bad_selection_or_shadow(self):
        for target in (
            "math",
            "math.pi",
            "math.absent",
            "math._private",
            "datetime.date.isoformat",
            "math.sqrt()",
        ):
            with self.subTest(target=target):
                self.adapt(target, status=2)
        self.adapt("math.sqrt", "--output", "math.py", status=2)
        self.adapt("math.sqrt", "--output", "missing/app.py", status=2)
        self.assertEqual(list(self.root.iterdir()), [])
        (self.root / "math.py").write_text("raise RuntimeError()")
        self.assertIn("shadows", self.adapt("math.sqrt", status=2))

    def test_collections_variadic_and_stub_ellipsis(self):
        self.adapt("statistics.mean", "--output", "average.py")
        source = (self.root / "average.py").read_text()
        self.assertIn("sample arithmetic mean", source)
        self.assertEqual(
            self.command(self.hug, "run", "average.py:mean", "[10,20,30]").strip(), "20"
        )
        self.adapt("math.hypot")
        self.assertEqual(
            self.command(
                self.hug, "run", "math_hypot.py:hypot", "--coordinates", "[3,4]"
            ).strip(),
            "5.0",
        )
        self.adapt("math.log")
        self.assertIn("base omitted", (self.root / "math_log.py").read_text())
        self.assertEqual(
            self.command(self.hug, "run", "math_log.py:log", "1").strip(), "0.0"
        )

    def test_constructor_and_bytes_are_plain_text(self):
        self.adapt("datetime.date")
        self.assertEqual(
            self.command(
                self.hug, "run", "datetime_date.py:date", "2024", "2", "29"
            ).strip(),
            "2024-02-29",
        )
        self.adapt("base64.b64encode")
        self.assertEqual(
            self.command(
                self.hug, "run", "base64_b64encode.py:b64encode", "Hi"
            ).strip(),
            "53476b3d",
        )

    def test_overload_and_byte_projection_are_explicit(self):
        first = self.adapt("re.findall", "--preview", "--overload", "1")
        second = self.adapt("re.findall", "--preview", "--overload", "2")
        self.assertNotEqual(first, second)
        self.assertIn("overload", self.adapt("math.sqrt", "--overload", "1", status=2))
        self.assertIn(
            ".decode('ascii')",
            self.adapt("base64.b64encode", "--bytes", "ascii", "--preview"),
        )

    def test_untrusted_doc_and_default_stay_inert(self):
        marker = self.root / "called"
        path = self.root / "library.py"
        expression = f"__import__('pathlib').Path({str(marker)!r}).touch()"
        path.write_text(f'''
{expression}
def pick(value: str, /, option={expression}, *, side: Literal["left", "right"]="left") -> str:
    """Pick an item.\n    ' ; {expression} #"""
    {expression}
''')
        entry = _stdlib._entry("math", "source", str(path))
        with patch.object(_stdlib, "_catalog", return_value={"math": entry}):
            module, form = _adapt._select("math.pick")
        source = _adapt._render(module, form)
        self.assertIn("option omitted", source)
        self.assertIn("side: Literal['left', 'right'] = 'left'", source)
        self.assertIn("_call(value, side=side)", source)
        calls = [
            node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)
        ]
        self.assertEqual([ast.unparse(node.func) for node in calls], ["_call"])
        (self.root / "wrapper.py").write_text(source)
        self.command(sys.executable, "-IB", "wrapper.py")
        self.assertFalse(marker.exists())

    @unittest.skipUnless(
        importlib.util.find_spec("more_itertools"), "optional more_itertools"
    )
    def test_bounded_iterator(self):
        self.adapt("more_itertools.chunked")
        output = self.command(
            self.hug,
            "run",
            "more_itertools_chunked.py:chunked",
            json.dumps(list(range(101))),
            "1",
        )
        self.assertEqual(json.loads(output), [[i] for i in range(100)])

    @unittest.skipUnless(importlib.util.find_spec("idna"), "optional installed idna")
    def test_installed_reexport_example_and_bundle(self):
        self.command(self.hug, "adapt", "idna.encode", "--bytes", "ascii")
        path = self.root / "idna_encode.py"
        source = path.read_text()
        self.assertIn("from idna import encode as _call", source)
        self.assertIn("strict: bool = False", source)
        target = "idna_encode.py:encode"
        self.assertEqual(
            self.command(self.hug, "run", target, "bücher.org").strip(),
            "xn--bcher-kva.org",
        )
        self.command(
            self.hug,
            "example",
            target,
            inputs='Domain\n"bücher.org"\n\n\n\n\n"xn--bcher-kva.org"\nRUN\nAPPROVE\nSAVE\n',
        )
        self.assertIn(
            "PASS", self.command(self.hug, "test", target, "--example", "Domain")
        )
        self.command(self.hug, "build", target, "--output", "domains.hug")
        self.command(self.hug, "install", "domains.hug", "--to", "Domains")
        self.assertEqual((self.root / "Domains" / path.name).read_text(), source)
        self.assertEqual(path.read_text(), source)

"""Only an explicit static project export adds reviewed examples to references."""

import json
import os
import shlex
import shutil
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

SOURCE = '''from pathlib import Path
Path("imported").touch()
import hug
import missing_package

@hug.example(weight=10, international=True).named("Overseas <draft>").returns(45)
@hug.example(weight=-1).raises(ValueError)
def quote(weight: float, international: bool = False, *, note: str | None = None):
    """Shipping.

    >>> quote(2)
    2.5
    """
    raise RuntimeError("body-canary")
'''
CASE = {
    "id": "local",
    "name": "Local & small",
    "inputs": {"weight": 1.5, "note": None},
    "expectation": {"kind": "input"},
}
REFERENCE = "reference/file/quote/index.html"


class DocumentedExamples(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.cli = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE, encoding="utf-8")
        self.companion = self.root / "file.quote.examples.json"
        self.cases(CASE)

    def cases(self, *cases):
        self.companion.write_text(json.dumps({"version": 1, "cases": cases}))

    def invoke(self, *args, rejected=False):
        result = subprocess.run(
            [self.cli, "docs", ".", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            timeout=10,
            check=False,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(result.returncode, 2 if rejected else 0, result)
        return result

    def build(self, folder, *, examples=True, rejected=False):
        args = ["--examples"] if examples else []
        result = self.invoke(*args, "--build", folder, rejected=rejected)
        dest = self.root / folder
        if rejected:
            self.assertFalse(dest.exists())
            self.assertNotIn("CANARY", result.stdout + result.stderr)
            return {}
        return {
            p.relative_to(dest).as_posix(): p.read_bytes()
            for p in dest.rglob("*")
            if p.is_file()
        }

    def review(self, *args, rejected=False):
        result = self.invoke(*args, "--explain", rejected=rejected)
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        if rejected:
            self.assertEqual(result.stdout, "")
            return result.stderr
        return result.stdout

    def test_quotes_export_and_review_with_examples_before_or_after_mode(self):
        self.root = shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples/quotes",
            self.root / "quotes",
        )
        reference = "reference/file/quote_shipping/index.html"
        ordinary = self.build("ordinary", examples=False)[reference]
        published = self.build("reviewed")[reference]
        self.invoke("--build", "another site", "--examples")
        self.assertEqual(
            (self.root / "another site" / reference).read_bytes(), published
        )
        for text in (
            b"Domestic",
            b"International",
            b"Empty",
            b"Negative",
            b"12.5",
            b"ValueError",
        ):
            self.assertNotIn(text, ordinary)
            self.assertIn(text, published)
        review = self.invoke("--explain", "--examples").stdout
        self.assertEqual(review, self.review("--examples"))
        self.assertIn("Examples selected for export: 4", review)

    def test_conflicting_modes_and_duplicate_opt_in_do_not_export(self):
        before = set(self.root.iterdir())
        for args in (
            ("--build", "site", "--explain"),
            ("--no-open", "--build", "site", "--examples"),
            ("--build", "--examples"),
            ("--build", "--no-open"),
            ("--examples", "--build", "site", "--examples"),
            ("--build", "--examples", "site"),
        ):
            with self.subTest(args=args):
                error = self.invoke(*args, rejected=True).stderr
                self.assertIn("Usage: hug docs .", error)
                self.assertIn("--build site --examples", error)
                self.assertEqual(set(self.root.iterdir()), before)

    def test_review_shows_publication_scope_without_values_or_execution(self):
        (self.root / "pyproject.toml").write_text(
            '[tool.hug.docs]\nmodules = ["file"]\n'
        )
        (self.root / "other.py").write_text("def ignored(n: int): pass\n")
        (self.root / "other.ignored.examples.json").write_text("CANARY")
        self.cases(
            CASE
            | {
                "id": "CANARY",
                "name": "CANARY label",
                "inputs": {"weight": 5, "note": "CANARY input"},
                "expectation": {"kind": "returns", "value": "CANARY output"},
            }
        )
        before = set(self.root.rglob("*"))
        ordinary = self.review()
        report = self.review("--examples")
        self.assertEqual(set(self.root.rglob("*")), before)
        self.assertNotIn("hug inspect", ordinary)
        self.assertEqual(
            report.removeprefix(ordinary),
            "\nhug inspect file.py:quote --examples\n"
            "  Decorators 2 · Doctests 1 · Companion cases 1\n"
            "  Inputs only 0 · Expected results 3 · Expected exceptions 1\n\n"
            "Examples selected for export: 4. Review labels, inputs and expectations before sharing.\n"
            "Guides and docstrings are included even without --examples.\n",
        )
        self.assertIn(b"CANARY label", self.build("site")[REFERENCE])

    def test_review_handles_empty_and_stale_cases_without_partial_results(self):
        self.source.write_text("def quote(weight: float): pass\n")
        self.cases()
        self.assertIn("Examples selected for export: 0", self.review("--examples"))
        self.cases(CASE | {"inputs": {"weight": 2}})
        (self.root / "more rates.py").write_text("def quote(weight: float): pass\n")
        companion = self.root / "more rates.quote.examples.json"
        companion.write_text(self.companion.read_text())
        command = 'hug inspect "more rates.py:quote" --examples'
        report = self.review("--examples")
        self.assertIn(command, report)
        result = subprocess.run(
            [self.cli, *shlex.split(command)[1:]],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            timeout=10,
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertIn("Local & small", result.stdout)
        companion.write_text("CANARY")
        self.assertIn(command, self.review("--examples", rejected=True))
        self.review()

    def test_no_shell_punctuation_in_review_commands_or_errors(self):
        (self.root / "more;$CANARY.py").write_text(SOURCE)
        self.assertIn(
            "Unsupported module path", self.review("--examples", rejected=True)
        )
        self.build("rejected", rejected=True)
        (self.root / "pyproject.toml").write_text(
            '[tool.hug.docs]\nmodules = ["more;$CANARY"]\n'
        )
        self.assertIn("Invalid local module", self.review("--examples", rejected=True))

    def test_exact_calls_expectations_and_origins_without_changing_search(self):
        ordinary = self.build("ordinary", examples=False)
        site = self.build("site")
        self.assertEqual(site, self.build("again"))
        self.assertEqual(set(site), set(ordinary))
        for filename in site.keys() - {REFERENCE}:
            self.assertEqual(site[filename], ordinary[filename], filename)
        expected = (
            "<h2>Examples</h2><p>From source. No examples were run.</p><ol>"
            "<li><strong>Overseas &lt;draft&gt;</strong> <small>Decorator on line 6</small>"
            "<pre><code>quote(weight=10, international=True)</code></pre>"
            "<p>Expected result <code>45</code></p></li>"
            "<li><small>Decorator on line 7</small><pre><code>quote(weight=-1)</code></pre>"
            "<p>Expected exception <code>ValueError</code></p></li>"
            "<li><small>Doctest on line 11</small><pre><code>quote(weight=2)</code></pre>"
            "<p>Expected result <code>2.5</code></p></li>"
            "<li><strong>Local &amp; small</strong> <small>Companion · local</small>"
            "<pre><code>quote(weight=1.5, note=None)</code></pre><p>Inputs only</p></li></ol>"
        ).replace("<pre>", '<pre tabindex="0" role="group" aria-label="Code example">')
        self.assertIn(expected, site[REFERENCE].decode())
        self.assertEqual(
            site[REFERENCE].decode().replace(expected, ""), ordinary[REFERENCE].decode()
        )
        self.assertNotIn(b"body-canary", b"".join(site.values()))
        for marker in (b"Overseas", b"Local &amp; small"):
            self.assertNotIn(marker, b"".join(ordinary.values()))

    def test_strings_stay_inert_in_python_call_and_expected_value(self):
        s = '<img src=x> "sample"\n![image](missing.png)'
        self.cases(
            CASE
            | {
                "inputs": {"weight": 3, "note": s},
                "expectation": {"kind": "returns", "value": "<b>literal</b>"},
            }
        )
        html = self.build("site")[REFERENCE].decode()
        self.assertNotIn("<img src=x>", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertIn("![image](missing.png)", html)
        self.assertIn("&quot;&lt;b&gt;literal&lt;/b&gt;&quot;", html)

    def test_single_function_markdown_treats_examples_as_literal_text(self):
        self.cases(
            CASE
            | {
                "name": "![label](missing-label.png)",
                "inputs": {"weight": 1, "note": "![note](missing-note.png)"},
                "expectation": {"kind": "returns", "value": "``` <b>literal</b>"},
            }
        )
        result = subprocess.run(
            [self.cli, "docs", "quote"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            timeout=10,
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertIn("\n## Examples\n\n    Overseas <draft>", result.stdout)
        (self.root / "README.md").write_text(result.stdout, encoding="utf-8")
        html = self.build("site", examples=False)["index.html"].decode()
        for literal in [
            "![label](missing-label.png)",
            "![note](missing-note.png)",
            "``` &lt;b&gt;literal&lt;/b&gt;",
        ]:
            self.assertIn(literal, html)
        self.assertNotIn("<b>literal</b>", html)

    def test_invalid_sibling_never_leaves_a_partial_export(self):
        for bad in [
            CASE | {"inputs": {"stale": 1}},
            CASE | {"inputs": {"weight": 1, "note": "Bearer CANARY"}},
            CASE | {"inputs": {"weight": 10, "international": True}},
        ]:
            self.cases(bad)
            self.build("rejected", rejected=True)
        self.companion.write_text("CANARY")
        self.build("rejected", rejected=True)
        self.build("ordinary", examples=False)

    def test_ineligible_function_and_private_publication_boundary(self):
        self.source.write_text(
            SOURCE.replace("def quote", '@hug.get("/rates")\ndef quote')
        )
        self.build("rejected", rejected=True)
        self.source.write_text(SOURCE.replace("def quote", "def _quote"))
        self.companion.rename(self.root / "file._quote.examples.json")
        self.assertNotIn(b"Overseas", b"".join(self.build("private").values()))

    def test_example_publication_respects_the_existing_module_selection(self):
        (self.root / "pyproject.toml").write_text(
            '[tool.hug.docs]\nmodules = ["file"]\n'
        )
        (self.root / "other.py").write_text("def sample(n: int): pass\n")
        (self.root / "other.sample.examples.json").write_text("CANARY")
        site = self.build("site")
        self.assertIn(b"Overseas", site[REFERENCE])
        self.assertNotIn("reference/other/sample/index.html", site)
        self.assertNotIn(b"CANARY", b"".join(site.values()))

    def test_preview_rebuild_keeps_opt_in_and_last_good_example(self):
        from test_preview import preview

        with preview(self.root, "docs", ".", "--examples", "--no-open") as get:
            self.assertIn("Local &amp; small", get("/" + REFERENCE)[1])
            self.cases(CASE | {"inputs": {"weight": "Bearer CANARY"}})
            stale = get("/" + REFERENCE)[1]
            self.assertIn('id="hug-stale"', stale)
            self.assertIn("Local &amp; small", stale)
            self.assertNotIn("CANARY", stale)
            self.cases(CASE | {"name": "Updated"})
            fresh = get("/" + REFERENCE)[1]
            self.assertIn("Updated", fresh)
            self.assertNotIn('id="hug-stale"', fresh)
            self.assertFalse((self.root / "imported").exists())
        with preview(self.root, "docs", ".", "--no-open", "--examples") as get:
            self.assertEqual(get("/" + REFERENCE)[1], fresh)

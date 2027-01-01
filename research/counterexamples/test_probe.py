"""Run with python -I test_probe.py against an installed hug-dev wheel."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _fixtures as fixtures

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from probe import CLI, options, prepare

SOURCE = (HERE / "discount.py").read_text()
FIXED = SOURCE.replace("cents - 10 if cents else 0", "max(0, cents - 10)")


class Probe(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "file.py"
        self.calls = root / "calls"
        self.imports = root / "imports"
        self.write(SOURCE)

    def write(self, source):
        self.path.write_text(
            f"from pathlib import Path\nPath({str(self.imports)!r}).touch()\n"
            + source.replace(
                "    return discounted(cents)",
                f"    with Path({str(self.calls)!r}).open('a') as stream:\n"
                "        print(cents, file=stream)\n"
                "    return discounted(cents)",
            )
        )

    def probe(
        self, *options, code=0, adapters="python,cli,http", budget=12, effects="pure"
    ):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                HERE / "probe.py",
                "file.py:price",
                "--adapters",
                adapters,
                "--seed",
                "2",
                "--budget",
                str(budget),
                "--effects",
                effects,
                *options,
            ],
            cwd=self.path.parent,
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        self.assertNotIn("PRIVATE", proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, code, proc)
        return json.loads(proc.stdout)

    def reviewed(self, *args, code=0, **kwargs):
        plan = self.probe(*args, "--plan", **kwargs)
        self.assertEqual(plan["calls"], 0)
        return self.probe(*args, "--review", plan["revision"], code=code, **kwargs)

    def test_agreement_alone(self):
        # This synthetic, public calculation has no guarantee. Observe once,
        # then compare both transports. Never promote this to an expectation.
        from discount import discounted

        observed = discounted(1)
        case = {"cli": ["--", "1"], "http": {"cents": 1}, "expect": observed}
        for adapter in ("cli", "http"):
            self.assertTrue(
                fixtures._check(
                    CLI,
                    SOURCE.encode(),
                    "discounted",
                    adapter,
                    case,
                    None,
                    stub=None,
                    extensions=None,
                )
            )
        self.assertLess(observed, 0)
        print(
            json.dumps(
                {
                    "input": {"cents": 1},
                    "agreement": ["python", "cli", "http"],
                    "observed": observed,
                }
            )
        )

    def test_shrink_replay_and_fix(self):
        result = self.reviewed(code=1)
        self.assertEqual(result["status"], "rule_violation")
        self.assertEqual(result["first"], {"cents": 7})
        self.assertEqual(result["counterexample"], {"cents": 1})
        self.assertTrue(result["replayed"])
        self.assertEqual(result["calls"], 9)
        self.assertEqual(
            self.calls.read_text().splitlines(),
            ["0"] * 3 + ["100"] * 3 + ["7", "1", "1"],
        )
        replay = ("--values", json.dumps(result["replay_values"]))
        self.assertEqual(self.reviewed(*replay, code=1)["status"], "rule_violation")
        self.write(FIXED)
        self.assertEqual(self.reviewed(*replay)["passed"], 1)
        self.assertEqual(self.reviewed()["passed"], 4)

    def test_ordinary_example_and_exhaustion(self):
        subprocess.run(
            [CLI, "test", "file.py:price", "--example", "decorator:18"],
            cwd=self.path.parent,
            check=True,
            capture_output=True,
        )
        self.assertEqual(self.calls.read_text().splitlines(), ["100"])
        result = self.reviewed(
            "--values", '{"cents":[7]}', adapters="python", budget=1, code=1
        )
        self.assertIsNone(result["replayed"])
        self.assertEqual(self.calls.read_text().splitlines(), ["100", "7"])

    def test_denial(self):
        revision = self.probe("--plan")["revision"]
        self.probe("--review", "wrong", code=2)
        self.probe("--review", revision, effects="local", code=2)
        self.probe("--review", revision, budget=10, code=2)
        self.write(FIXED)
        self.probe("--review", revision, code=2)
        self.write(SOURCE.replace("@hug.ensure(affordable)", ""))
        self.assertIn("No applicable rule", self.probe("--plan", code=2)["diagnostic"])
        self.assertFalse(self.imports.exists())
        self.assertFalse(self.calls.exists())

    def test_failure_during_shrink_keeps_initial_evidence(self):
        self.write(
            SOURCE.replace(
                "    return discounted(cents)",
                "    if cents == 1:\n        raise RuntimeError('PRIVATE')\n    return discounted(cents)",
            )
        )
        result = self.reviewed(code=2)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["counterexample"], {"cents": 7})
        self.assertIsNone(result["replayed"])
        self.assertEqual(result["calls"], 8)

    def test_nested_input_error_after_a_pass_stops_the_search(self):
        self.write(
            SOURCE.replace(
                "return discounted(cents)",
                "return hug.prepare(inner).call({'x': -1}) if cents else cents",
            )
            + """
def inner(x: Annotated[int, hug.Range(ge=0)]) -> int:
    return x
"""
        )
        result = self.reviewed(
            "--values", '{"cents":[0,1]}', adapters="python", budget=2, code=2
        )
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(
            (result["calls"], result["passed"], result["rejected"]), (2, 1, 0)
        )
        self.assertIn("after handler entry", result["diagnostic"])

    def test_nested_guarantee_is_not_the_selected_rule(self):
        self.write(
            SOURCE.replace(
                "return discounted(cents)",
                "return hug.prepare(inner).call({'cents': cents})",
            )
            + """
@hug.ensure(lambda result: result > 0)
def inner(cents: int) -> int:
    return 0
"""
        )
        result = self.reviewed(code=2)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["calls"], 1)
        self.assertNotIn("counterexample", result)

    def test_replay_must_fail_on_the_same_adapter(self):
        args = [
            "probe.py",
            f"{self.path}:price",
            "--adapters",
            "python,cli,http",
            "--effects",
            "pure",
            "--budget",
            "6",
            "--seed",
            "2",
            "--plan",
        ]
        with patch.object(sys, "argv", args):
            settings = options()
        report = {"attempts": 0, "calls": 0, "explore": 0, "replay": 0}
        plan = report.copy()
        prepare(settings, plan)
        settings.plan = False
        settings.review = plan["revision"]
        check = fixtures._check

        def disagree_on_http(*args, **kwargs):
            self.assertTrue(check(*args, **kwargs))
            return False

        with (
            patch.object(fixtures, "_cli_matches", side_effect=[False, True]),
            patch.object(fixtures, "_check", side_effect=disagree_on_http),
        ):
            prepare(settings, report)
        self.assertEqual(report["failed_adapter"], "cli")
        self.assertEqual(report["replay_adapter"], "http")
        self.assertFalse(report["replayed"])

    def test_disagreement(self):
        self.write(
            FIXED.replace(
                "    return discounted(cents)",
                "    print('PRIVATE')\n    return discounted(cents)",
            )
        )
        result = self.reviewed(code=1)
        self.assertEqual(result["status"], "adapter_disagreement")
        self.assertEqual(result["attempts_by_adapter"]["http"], 0)

    def test_negative(self):
        result = self.reviewed("--reject", adapters="cli,http")
        self.assertEqual(
            (result["rejected"], result["attempts"], result["calls"]), (2, 4, 0)
        )
        self.assertFalse(self.calls.exists())

    def test_local_reset_and_private_failure(self):
        self.write(
            SOURCE.replace(
                "    return discounted(cents)",
                "    Path('row').touch(exist_ok=False)\n    return discounted(cents)",
            )
        )
        result = self.reviewed("--reset", "empty-dir", effects="local", code=1)
        self.assertTrue(result["replayed"])
        self.write(
            SOURCE.replace("return discounted(cents)", "raise RuntimeError('PRIVATE')")
        )
        self.assertEqual(self.reviewed(code=2)["calls"], 1)
        self.write(SOURCE.replace("cents", "password"))
        self.probe("--plan", code=2)


if __name__ == "__main__":
    unittest.main()

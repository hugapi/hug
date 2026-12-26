"""Run the portable reporting loop with fake interpreters, without Docker."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging/portable.sh"


@unittest.skipUnless(
    sys.platform == "linux" and SCRIPT.is_file(), "requires the Linux checkout"
)
class PortableReport(unittest.TestCase):
    def exercise(self, failure=""):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        summary = work / "job summary"
        summary.write_text("Earlier step\n")
        engine = work / "engine"
        engine.write_text(
            r"""#!/usr/bin/env bash
set -eu
if [[ $* == *build-manylinux.sh* ]]; then
    for arg in "$@"; do
        if [[ $arg == *:/source:ro,Z ]]; then
            cmp packaging/owner-guide.md "${arg%:/source:ro,Z}/packaging/owner-guide.md"
            for script in tools/beta/*.py tools/beta/*.bash; do
                cmp "$script" "${arg%:/source:ro,Z}/$script"
            done
            exit 0
        fi
    done
    exit 1
fi
[[ $* == *"--network none"* && $* == *":/output:ro,Z"* ]]
program=${@: -2:1}
program=${program//\/upgrade\//$TMPDIR\/upgrade\/}
probe() {
    if [[ $1 == --version ]]; then echo "Python 3.${version:1}.7"; return; fi
    [[ $* == *"--forms /output --receipt "* ]] || return 9
    echo "private test log"
    [[ $failure == check && $version == 313 ]] && return 8
    echo '{"manual":"same"}' > "${!#}"
    if [[ $failure == diff && $version == 314 ]]; then
        echo '{"manual":"different"}' > "${!#}"
    fi
}
export -f probe
exec bash -ec "${program//\$python/probe}" verify
"""
        )
        engine.chmod(0o700)
        result = subprocess.run(
            ["bash", SCRIPT],
            check=False,
            cwd=ROOT,
            env=dict(
                os.environ,
                TMPDIR=str(work),
                CONTAINER_ENGINE=str(engine),
                GITHUB_STEP_SUMMARY=str(summary),
                failure=failure,
            ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        report = summary.read_text()
        self.assertTrue(report.startswith("Earlier step\n"))
        self.assertNotIn("private test log", report)
        self.assertIn("private test log", result.stderr)
        return result, report

    def test_one_receipt_for_five_matching_interpreters(self):
        result, report = self.exercise()
        self.assertEqual(result.returncode, 0, result.stderr)
        for version in range(11, 16):
            self.assertIn(f"Python 3.{version}.7 passed", report)
        self.assertEqual(report.count('{"manual":"same"}'), 1)

    def test_failure_preserves_exit_status_and_keeps_diff_in_log(self):
        result, report = self.exercise("check")
        self.assertEqual(result.returncode, 8, result.stderr)
        self.assertIn("Python 3.13.7 during offline wheel and form checks", report)
        self.assertNotIn("Python 3.14", report)
        result, report = self.exercise("diff")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Python 3.14.7 during receipt comparison", report)
        self.assertIn("different", result.stderr)
        self.assertNotIn("manual", report)

"""Only a successful, explicit save may hand a local wrapper to Studio."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from hug import _adapt, _stdlib


class AdaptDesignTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.launch = self.enterContext(patch.object(_adapt.subprocess, "run"))
        self.launch.return_value.returncode = 0

    def adapt(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", ["adapt", *args]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            if status:
                with self.assertRaises(SystemExit) as failure:
                    _adapt.main()
                self.assertEqual(failure.exception.code, status)
                return err.getvalue()
            _adapt.main()
        return out.getvalue()

    def test_exact_preview_then_inert_handoff(self):
        fixture = Path("fixture.py").absolute()
        fixture.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def pick(value: str) -> bytes:\n    Path("called").touch()\n'
        )
        entry = _stdlib._entry("math", "source", str(fixture))
        path = Path("my tool.py")
        args = ("math.pick", "--bytes", "ascii", "--output", str(path))
        with patch.object(_stdlib, "_catalog", return_value={"math": entry}):
            preview = self.adapt(*args, "--preview")
            self.launch.assert_not_called()
            self.assertFalse(path.exists())

            def open_design(argv, *, env, check):
                self.assertEqual(path.read_bytes(), preview.encode())
                cli = Path(sys.executable).with_name(
                    "hug.exe" if os.name == "nt" else "hug"
                )
                self.assertEqual(argv, [cli, "design", "my tool.py:pick"])
                self.assertEqual(env["HUG_PYTHON"], sys.executable)
                return _adapt.subprocess.CompletedProcess(argv, 0)

            self.launch.side_effect = open_design
            report = self.adapt(*args, "--design")
        self.launch.assert_called_once()
        self.assertIn(str(fixture), report)
        self.assertIn("math.pick(value: str) -> bytes", report)
        self.assertIn("def pick(value: str) -> str", preview)
        self.assertFalse(Path("imported").exists())
        self.assertFalse(Path("called").exists())

    def test_preview_conflict_save_only_and_failed_saves(self):
        self.adapt("math.sqrt", "--preview", "--design", status=2)
        self.assertFalse(Path("math_sqrt.py").exists())
        self.adapt("math.sqrt")
        for output in ("math_sqrt.py", "missing/file.py", "../other.py", "-option.py"):
            self.adapt("math.sqrt", "--design", "--output", output, status=2)
        self.launch.assert_not_called()

    def test_failed_launch_preserves_wrapper_and_status(self):
        preview = self.adapt("math.sqrt", "--preview")
        self.launch.return_value.returncode = 7
        error = self.adapt("math.sqrt", "--design", status=7)
        self.assertIn("Retry with hug design math_sqrt.py:sqrt", error)
        self.assertEqual(Path("math_sqrt.py").read_text(), preview)
        self.launch.side_effect = FileNotFoundError("missing CLI")
        error = self.adapt("math.sqrt", "--design", "--output", "other.py", status=2)
        self.assertIn("Wrapper saved", error)
        self.assertEqual(Path("other.py").read_text(), preview)

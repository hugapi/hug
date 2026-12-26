"""Built-in inventory runs only the explicitly trusted interpreter."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

TRUST = "--trust-interpreter"


class Builtins(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug inventory "))
        )
        self.marker = self.root / "imported"
        for module in ("sitecustomize", "usercustomize", "math", "json", "hug"):
            (self.root / f"{module}.py").write_text(
                f"open({str(self.marker)!r}, 'w').close()\nraise RuntimeError('CANARY')\n",
                encoding="utf-8",
            )

    def invoke(self, *args, python=sys.executable, status=0):
        proc = subprocess.run(
            [HUG, "library", "--builtins", *args],
            env=dict(os.environ, HUG_PYTHON=str(python), PYTHONPATH=str(self.root)),
            cwd=self.root,
            capture_output=True,
            timeout=15,
            check=False,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, status, proc)
        self.assertNotIn("CANARY", proc.stdout + proc.stderr)
        self.assertFalse(self.marker.exists())
        if status:
            self.assertEqual(proc.stdout, "")
            self.assertTrue(proc.stderr)
            return proc.stderr
        self.assertEqual(proc.stderr, "")
        return proc.stdout

    def test_read_names_without_project_imports_or_authority(self):
        result = json.loads(self.invoke(TRUST, "--json"))
        names = sorted(
            n
            for n in sys.builtin_module_names
            if n.isascii() and n.isidentifier() and not n.startswith("_")
        )
        self.assertEqual(
            result,
            {
                "version": 1,
                "kind": "builtin",
                "interpreter": sys.executable,
                "implementation": "cpython",
                "python": ".".join(map(str, sys.version_info[:3])),
                "modules": names,
            },
        )
        self.assertEqual(result, json.loads(self.invoke("--json", TRUST)))
        text = self.invoke(TRUST)
        self.assertIn("CPython", text)
        self.assertEqual(text.splitlines()[2:], names)

    def test_require_separate_authorization_and_no_target(self):
        for flags in (
            (),
            ("--json",),
            ("--trust-library",),
            (TRUST, TRUST),
            (TRUST, "math.sqrt"),
            (TRUST, "--inspect"),
            (TRUST, "--builtin"),
            (TRUST, "--json", "--json"),
            (TRUST, "--root", "."),
            (TRUST, "--trust-library"),
        ):
            with self.subTest(flags=flags):
                message = self.invoke(*flags, python=self.root / "absent", status=2)
                self.assertIn(TRUST, message)
        self.assertIn("absolute", self.invoke(TRUST, python="python", status=2))

    @unittest.skipUnless(
        os.name == "posix" and Path("/usr/bin/python3").is_file(),
        "Requires a system Python script launcher",
    )
    def test_refuse_noisy_oversized_and_blocked_interpreters(self):
        executable = self.root / "fake python"
        for action in (
            "print('CANARY')",
            "print('CANARY' * 11000)",
            "import time\ntime.sleep(30)",
        ):
            with self.subTest(action=action):
                executable.write_text("#!/usr/bin/python3 -I\n" + action + "\n")
                executable.chmod(0o700)
                message = self.invoke(TRUST, "--json", python=executable, status=2)
                if "sleep" in action:
                    self.assertIn("timed out", message)

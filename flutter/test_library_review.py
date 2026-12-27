"""Use fresh Rust library selections with the installed local Flutter bridge."""

import calendar
import json
import math
import runpy
import subprocess
import sys
import unittest
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]


class ReviewedLibrary(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.cli = Path(sys.executable).with_name("hug")
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def quote(weight):\n    Path("calls").touch()\n    return weight * 1.25\n'
            "shipping = quote\n"
        )

    def flags(self, target, root):
        selected = json.loads(
            subprocess.check_output(
                [self.cli, "library", target, "--root", root, "--json"], cwd=self.root
            )
        )
        entry = next(
            c for c in selected["callables"] if c["name"] == selected["function"]
        )
        return [
            "--trust-library",
            "--library-root",
            str(root),
            "--library-review",
            entry["review"],
        ]

    def reject(self, target, flags):
        result = subprocess.run(
            [*self.command, target, *flags],
            cwd=self.root,
            capture_output=True,
            check=False,
            timeout=5,
        )
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse(self.calls.exists())
        return result.stderr

    def run_one(self, target, flags, key, value):
        self.command.extend(flags)
        self.start(target)
        view = self.send(OPEN)["root"]
        self.assertEqual(view["id"], target.rsplit(".", 1)[1])
        self.assertEqual([f["name"] for f in view["fields"]], [key])
        self.assertFalse(self.calls.exists())
        reply = self.send(
            {"action": "submit", "id": view["id"], "values": {key: value}}
        )
        return reply["result"]

    def test_dotted_name_is_never_a_shortcut_to_a_local_import(self):
        self.source.rename(self.root / "calendar.py")
        self.assertIn(b"FILE.py:FUNCTION", self.reject("calendar.quote", []))

    def test_explicit_review_and_current_origin_for_alias(self):
        target = "file.shipping"
        flags = self.flags(target, self.root)
        for bad in (
            flags[1:],
            flags[:3],
            flags[:1] + flags[3:],
            flags + ["--sign-in"],
            flags + ["--library-review", "x"],
        ):
            self.reject(target, bad)
        self.reject("file.quote", flags)
        with self.source.open("a") as handle:
            handle.write("# changed\n")
        self.assertIn(b"changed", self.reject(target, flags))
        valid = self.flags(target, self.root) + ["--type", "weight=float"]
        self.assertEqual(self.run_one(target, valid, "weight", "10"), "12.5")
        self.assertTrue(self.calls.exists())

    def test_registered_and_private_inputs_refused_before_import(self):
        for declaration in (
            "import hug\n@hug.cli('cmd')\ndef guarded(weight: float): pass\n",
            "def guarded(weight: float, *, _actor: str): pass\n",
        ):
            self.source.write_text(
                'from pathlib import Path\nPath("imported").touch()\n' + declaration
            )
            target = "file.guarded"
            self.assertIn(
                b"registered interfaces",
                self.reject(target, self.flags(target, self.root)),
            )

    def test_explicit_stdlib_despite_local_shadow(self):
        self.source.rename(self.root / "calendar.py")
        target = "calendar.isleap"
        flags = self.flags(target, Path(calendar.__file__).parent) + [
            "--type",
            "year=int",
        ]
        self.assertEqual(self.run_one(target, flags, "year", "2024"), "true")
        self.assertFalse((self.root / "imported").exists())

    @unittest.skipIf(
        "math" in sys.builtin_module_names, "No file-backed math extension"
    )
    def test_compiled_review_requires_trust_and_positional_binding(self):
        target = "math.sqrt"
        flags = self.flags(target, Path(math.__file__).parent)
        self.reject(target, flags[1:])
        self.reject(target, [*flags[:-1], "stale"])
        self.assertEqual(
            self.run_one(target, flags + ["--type", "x=float"], "x", "81"), "9.0"
        )


if __name__ == "__main__":
    unittest.main()

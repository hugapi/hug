"""Portable build boundaries, without a network or a local interpreter tree."""

import base64
import csv
import hashlib
import io
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from itertools import product
from pathlib import Path
from unittest.mock import patch

from hug import _portable
from hug._bundle import _launcher


@unittest.skipUnless(
    sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64 runtime"
)
class Portable(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "sender"
        (self.source / "bin").mkdir(parents=True)
        (self.source / "bin/python").touch()
        self.output = self.root / "recipient"
        self.wheels = [
            self.root / f"{n}-1-py3-none-any.whl"
            for n in ("hug", "hug_cli", "hug_storage", "hug_tui", "hug_dev")
        ]
        for wheel in self.wheels:
            wheel.write_bytes(b"invalid")
        self.bundle = {
            "target": "work.py",
            "files": {"work.py": "raise AssertionError", "items.csv": "a,b\n"},
        }

    def build(self):
        _portable.build(
            self.output, self.source, self.wheels, self.bundle, b"{}", _launcher
        )

    def test_clean_copy_and_explicit_resources(self):
        with patch.object(_portable, "_install", return_value=({}, [])):
            self.build()
        self.assertEqual((self.output / "app/items.csv").read_text(), "a,b\n")
        self.assertNotIn(str(self.root), (self.output / "launch").read_text())
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertTrue((self.output / "launch").is_file())

    def test_review_direct_imports_without_loading_app_or_packages(self):
        self.bundle["target"] = "work.py:sample"
        marker = self.root / "imported"
        effect = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        self.bundle["files"].update(
            {
                "work.py": "from __future__ import annotations\n"
                + effect
                + """
import sys, pathlib, local, cloud.tools, native
from PIL import Image
import babel.numbers as money, absent
from babel import Locale
try:
    import optional
except ImportError:
    pass
if TYPE_CHECKING:
    import types_only
if sys.platform == "win32":
    import windows_only
def sample():
    import deferred
""",
                "local.py": effect,
                "absent.pyi": "import stub_only",
            }
        )

        def install(runtime, wheels):
            (runtime / "bin/python").unlink()
            (runtime / "bin/python").symlink_to(sys.executable)
            site = runtime / "lib/python3.12/site-packages"
            (site / "PIL").mkdir(parents=True)
            (site / "PIL/__init__.py").write_text(effect)
            (site / "pillow.dist-info").mkdir()
            (site / "babel.dist-info").mkdir()
            (site / "hook.pth").write_text(
                f"import pathlib; pathlib.Path({str(marker)!r}).touch()\n"
            )
            plat = runtime / "lib64/python3.12/site-packages"
            (plat / "cloud").mkdir(parents=True)
            (plat / "native.abi3.so").touch()
            return {}, []

        with (
            patch.object(_portable, "_install", install),
            redirect_stderr(io.StringIO()) as errors,
        ):
            self.build()
        self.assertFalse(marker.exists())
        report = (self.output / "IMPORTS.txt").read_text()
        self.assertIn(report, errors.getvalue())
        self.assertEqual(
            report.splitlines()[1:-1],
            ["  work.py:7  'babel'", "  work.py:7  'absent'"],
        )
        self.assertIn("--include", report)
        self.assertIn("--wheel", report)
        self.assertNotIn(str(self.root), report)

    def test_failed_import_probe_is_advisory_and_redacted(self):
        self.bundle["files"]["work.py"] = "import something"
        failure = subprocess.CompletedProcess(
            [], 1, b"private output", b"private error"
        )
        with (
            patch.object(_portable, "_install", return_value=({}, [])),
            patch.object(subprocess, "run", return_value=failure),
            redirect_stderr(io.StringIO()) as errors,
        ):
            self.build()
        self.assertTrue((self.output / "launch").is_file())
        self.assertIn("Could not check direct imports", errors.getvalue())
        self.assertNotIn("private", errors.getvalue())
        self.assertNotIn("private", (self.output / "IMPORTS.txt").read_text())

    def test_moved_launcher_forwards_interface_requests_to_selected_target(self):
        self.bundle["target"] = "work.py:sample"
        with patch.object(_portable, "_install", return_value=({}, [])):
            self.build()
        moved = self.output.rename(self.root / "Moved app")
        client = moved / "runtime/bin/hug"
        client.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        client.chmod(0o700)
        for options in ((), ("--example",), ("--plan",)):
            denied = subprocess.run(
                [moved / "launch", "test", *options],
                capture_output=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(denied.returncode, 2)
            self.assertIn(b"--interfaces", denied.stderr)
        for flags in (["--plan", "--json"], [], ["--json"]):
            args = ["test", "--interfaces", *flags]
            actual = subprocess.check_output(
                [moved / "launch", *args], text=True, timeout=5
            )
            self.assertEqual(
                actual.splitlines(), ["test", "work.py:sample", "--interfaces", *flags]
            )

    def test_reject_outside_link_and_unrelated_packages(self):
        link = self.source / "external"
        link.symlink_to("../sender-private")
        with self.assertRaisesRegex(ValueError, "link"):
            self.build()
        self.assertFalse(self.output.exists())
        link.unlink()
        site = self.source / "site-packages"
        site.mkdir()
        (site / "private.py").touch()
        with self.assertRaisesRegex(ValueError, "clean runtime"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_decline_a_runtime_using_the_sender_python(self):
        (self.source / "bin/python").unlink()
        (self.source / "bin/python").symlink_to(sys.executable)
        with self.assertRaisesRegex(ValueError, "self-contained"):
            _portable._runtime_libraries(self.source)

    def test_missing_library_stops_before_client_even_if_host_has_python(self):
        library = "lib with spaces/libpython3.12.so.1.0"
        with patch.object(_portable, "_install", return_value=({}, [library])):
            self.build()
        moved = self.output.rename(self.root / "Recipient copy")
        client = moved / "runtime/bin/hug"
        client.write_text("#!/bin/sh\necho ran\n")
        client.chmod(0o700)
        command = [moved / "launch", "run"]
        path = moved / "runtime" / library
        path.parent.mkdir()
        path.touch()
        self.assertEqual(subprocess.check_output(command), b"ran\n")
        path.unlink()
        stopped = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(stopped.returncode, 1)
        self.assertEqual(stopped.stdout, b"")
        self.assertIn(b"Missing bundled Python library", stopped.stderr)

    def test_install_failure_cleans_new_tree(self):
        with self.assertRaises(OSError):
            self.build()
        self.assertFalse(self.output.exists())
        self.assertTrue(self.source.exists())

    def test_dependency_scripts_follow_the_runtime_and_match_installed_record(self):
        for library, name in product(
            ("lib", "lib64"), ("short", "with spaces", "long" * 40)
        ):
            with self.subTest(library=library, name=name):
                runtime = self.root / library / name
                scripts = runtime / "bin"
                scripts.mkdir(parents=True)
                python = scripts / "python"
                python.symlink_to(sys.executable)
                script = scripts / "convert"
                command = f'"{python}"' if " " in str(python) else str(python)
                header = (
                    f"#!{python}\n"
                    if name == "short"
                    else f"""#!/bin/sh
'''exec' {command} "$0" "$@"
' '''
"""
                )
                script.write_text(header + "import sys\nprint(sys.argv[1:])\n")
                script.chmod(0o755)
                other = scripts / "tool"
                other.write_text("#!/bin/sh\nexit 1\n")
                record = (
                    runtime / library / "python3.12/site-packages/tool.dist-info/RECORD"
                )
                record.parent.mkdir(parents=True)
                record.write_text("../../../bin/convert,,\n../../../bin/tool,,\n")

                _portable._relocate_scripts(runtime)
                data = script.read_bytes()
                self.assertNotIn(os.fsencode(runtime), data)
                self.assertEqual(other.read_text(), "#!/bin/sh\nexit 1\n")
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                with record.open(newline="") as stream:
                    self.assertEqual(
                        list(csv.reader(stream)),
                        [
                            [
                                "../../../bin/convert",
                                "sha256=" + digest.decode().rstrip("="),
                                str(len(data)),
                            ],
                            ["../../../bin/tool", "", ""],
                        ],
                    )
                moved = runtime.rename(runtime.parent / ("Recipient " + name))
                self.assertEqual(
                    subprocess.check_output(
                        [moved / "bin/convert", "a b", "$x"], text=True, timeout=5
                    ).strip(),
                    "['a b', '$x']",
                )

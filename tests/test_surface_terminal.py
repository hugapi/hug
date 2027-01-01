"""Exercise the terminal launch boundary without importing the selected project."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug.surface import terminal_entry


@unittest.skipUnless(sys.platform == "linux", "Linux terminal application")
class Terminal(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="terminal "))
        )
        self.source = self.root / "app.py"
        self.source.write_text('raise RuntimeError("imported app")\n')
        self.output = self.root / "out"

    def reject(self, *options, error):
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "hug._bundle",
                "build",
                ".",
                "--platform",
                "linux",
                "--terminal",
                "org.example.demo",
                "--output",
                self.output,
                "--runtime",
                self.root / "absent",
                "--wheel",
                "hug-1-py3-none-any.whl",
                "--wheel",
                "hug_cli-1-py3-none-any.whl",
                "--wheel",
                "hug_storage-1-py3-none-any.whl",
                "--wheel",
                "hug_tui-1-py3-none-any.whl",
                "--wheel",
                "hug_dev-1-py3-none-any.whl",
                *options,
            ],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(error, result.stderr)
        self.assertNotIn("imported app", result.stderr)
        self.assertFalse(self.output.exists())

    def test_preflight(self):
        self.reject("--include", "../settings.toml", error="seed")
        self.reject("--include", "secrets.env", error="seed")
        self.reject(
            "--trusted-action", "https://example.org/api/save", error="renderer grants"
        )
        self.reject("--build-number", "0", error="positive")
        self.reject("--terminal", "../demo", error="reverse-domain")
        self.reject(error="runtime directory")
        (self.root / "data.json").symlink_to(self.source)
        self.reject("--include", "data.json", error="symbolic links")
        self.source.write_text("def broken(")
        self.reject(error="never closed")

    def test_first_launch_and_rollback_data(self):
        seeds = self.root / "seeds"
        seeds.mkdir()
        (seeds / "inbox.json").write_text("first")
        seeds.chmod(0o755)
        (seeds / "inbox.json").chmod(0o644)
        (self.root / ".surface").write_text("org.example.demo\n1\n")
        (self.root / "entry.py").write_bytes(Path(terminal_entry.__file__).read_bytes())
        self.source.write_text("""import sys
from pathlib import Path
assert sys.argv[1:] == ['argument with spaces']
path = Path('inbox.json')
print(path.read_text() if path.exists() else 'deleted')
if path.exists(): path.write_text('edited')
""")

        def launch():
            return subprocess.check_output(
                [sys.executable, "-IB", self.root / "entry.py", "argument with spaces"],
                env={**os.environ, "XDG_DATA_HOME": str(self.root / "user")},
                cwd=self.root,
                stderr=subprocess.PIPE,
                text=True,
            ).strip()

        base = self.root / "user/hug/terminal/org.example.demo"
        base.mkdir(parents=True)
        base.chmod(0o755)
        self.assertEqual(launch(), "first")
        data = base / "1"
        self.assertEqual(data.stat().st_mode & 0o777, 0o700)
        self.assertEqual((data / "inbox.json").stat().st_mode & 0o777, 0o600)
        (seeds / "inbox.json").write_text("upgrade")
        self.assertEqual(launch(), "edited")
        data.chmod(0o755)
        with self.assertRaises(subprocess.CalledProcessError):
            launch()
        self.assertEqual(data.stat().st_mode & 0o777, 0o755)
        data.chmod(0o700)
        (data / "inbox.json").unlink()
        self.assertEqual(launch(), "deleted")
        self.assertEqual((seeds / "inbox.json").read_text(), "upgrade")

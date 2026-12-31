"""Exercise the native manual in a directory with no usable Python project."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class Manual(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.work / "pyproject.toml").write_text("invalid =", encoding="utf-8")
        (self.work / "--manual").mkdir()
        (self.work / "--manual" / "README.md").write_text("unrelated", encoding="utf-8")

    def cli(self, *args, succeeds=True, project=False):
        result = subprocess.run(
            [HUG, *args],
            cwd=ROOT if project else self.work,
            capture_output=True,
            check=False,
            env=dict(
                os.environ,
                HUG_PYTHON="missing",
                PYTHONHOME="missing",
                TMPDIR=str(self.work / "absent"),
            ),
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return (result.stdout + result.stderr).decode()

    def test_launcher_help_panels_are_optional_without_python(self):
        def help_text(setting, width="80", term="xterm"):
            with patch.dict(
                os.environ, HUG_HELP_PANELS=setting, COLUMNS=width, TERM=term
            ):
                return self.cli("--help")

        plain = help_text("0")
        self.assertNotIn("╭", plain)
        self.assertIn("hug run double 21", plain)
        for setting in ("off", "FALSE", " no ", ""):
            self.assertEqual(help_text(setting), plain)
        self.assertEqual(help_text("true", "42"), plain)
        self.assertEqual(help_text("true", term="dumb"), plain)
        for setting in ("1", "True", "unknown"):
            panel = help_text(setting)
            self.assertIn("╭─ Commands", panel)
            self.assertIn("hug run double 21", panel)
            self.assertNotIn("\x1b", panel)
            self.assertIn("Only run or open trusted files.", panel)

    @unittest.skipUnless(os.name == "posix", "requires a pseudo-terminal")
    def test_launcher_reads_terminal_width(self):
        import select
        import termios

        for columns in (42, 60, 79, 105, 132):
            with self.subTest(columns=columns):
                master, slave = os.openpty()
                self.addCleanup(os.close, master)
                self.addCleanup(os.close, slave)
                termios.tcsetwinsize(slave, (24, columns))
                with subprocess.Popen(
                    [HUG, "--help"],
                    cwd=self.work,
                    stdout=slave,
                    env=dict(
                        os.environ, TERM="xterm", COLUMNS="80", HUG_HELP_PANELS="1"
                    ),
                ) as process:
                    data = bytearray()
                    try:
                        while b"hug studio." not in data:
                            self.assertTrue(select.select([master], [], [], 5)[0])
                            data.extend(os.read(master, 8192))
                        self.assertEqual(process.wait(timeout=5), 0)
                    finally:
                        if process.poll() is None:
                            process.kill()
                widths = {
                    len(line)
                    for line in data.decode().splitlines()
                    if line.startswith(("╭", "│", "╰"))
                }
                self.assertEqual(widths, set() if columns < 60 else {min(106, columns)})

    def test_same_searchable_site_without_checkout(self):
        # Both renders share the checkout. CRLF can add a second space inside
        # wrapped inline code on the home page while still passing equality.
        self.assertEqual(
            (ROOT / "README.md").read_bytes().count(b"\r\n"),
            0,
            "Keep the manual's README.md in LF format on every platform",
        )
        source = self.work / "source"
        copy = self.work / "my copy"
        self.cli("docs", ".", "--build", source, project=True)
        self.cli("docs", "--manual", "--build", copy)

        def files(root):
            return {p.relative_to(root) for p in root.rglob("*") if p.is_file()}

        self.assertEqual(files(source), files(copy))
        self.assertIn(Path("_hug/index.js"), files(copy))
        home = (copy / "index.html").read_text(encoding="utf-8")
        self.assertEqual(home.count("<h1"), 1)
        self.assertIn("embrace simplicity.", home)
        for name in ("banner.png", "logo.png", "icon.png"):
            asset = Path("artwork/hug-3") / name
            self.assertIn(f"_hug/assets/{asset.as_posix()}", home)
            self.assertEqual(
                (copy / "_hug/assets" / asset).read_bytes(), (ROOT / asset).read_bytes()
            )
        for name in files(source):
            with self.subTest(path=name):
                self.assertTrue(
                    (copy / name).read_bytes() == (source / name).read_bytes(),
                    f"Update the bundled manual inputs for {name}",
                )

    def test_manual_discovery_and_bad_arguments(self):
        self.assertIn("--manual", self.cli("--help"))
        self.assertIn("--manual", self.cli("docs", "--help"))
        for args in [("--explain",), ("--build",), ("--no-open", "--build", "site")]:
            with self.subTest(args=args):
                self.assertIn(
                    "Usage: hug docs --manual",
                    self.cli("docs", "--manual", *args, succeeds=False),
                )
        self.assertFalse((self.work / "site").exists())
        self.assertIn(
            "already exists",
            self.cli("docs", "--manual", "--build", "--manual", succeeds=False),
        )
        self.assertEqual(
            (self.work / "--manual" / "README.md").read_text(encoding="utf-8"),
            "unrelated",
        )

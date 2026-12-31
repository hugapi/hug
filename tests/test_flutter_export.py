import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug.flutter_project import export, generate


class Export(unittest.TestCase):
    def test_regenerate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"

            def create(*args, **kwargs):
                for directory in ("lib", "web", "test"):
                    (Path(args[0][-1]) / directory).mkdir(parents=True)

            with patch("hug.flutter_project.subprocess.run", side_effect=create):
                export(root, [])
            main = root / "lib/main.dart"
            main.write_text("// authored")
            export(root, [])
            self.assertEqual(main.read_text(), "// authored")
            client = root / "generated/lib/client.dart"
            client.write_text("// conflict")
            with self.assertRaisesRegex(ValueError, "Edited generated"):
                export(root, [])
            self.assertEqual(client.read_text(), "// conflict")
            self.assertEqual(main.read_text(), "// authored")

    def test_duplicate(self):
        with (
            patch(
                "hug.flutter_project.widget_files",
                return_value=("demo", {"name": "demo"}, {}),
            ),
            self.assertRaisesRegex(ValueError, "Duplicate"),
        ):
            generate(["a", "b"])

    def test_create_failure_leaves_destination_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            with (
                patch("hug.flutter_project.subprocess.run", side_effect=OSError()),
                self.assertRaises(OSError),
            ):
                export(root, [])
            self.assertFalse(root.exists())

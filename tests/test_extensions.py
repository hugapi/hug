import json
import tempfile
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import hug
from hug import extensions


class Contract(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "meter/hug-extension.json"
        self.path.parent.mkdir()
        dist = SimpleNamespace(
            name="demo",
            files=["meter/hug-extension.json"],
            locate_file=lambda p: root / p,
        )
        ep = SimpleNamespace(name="demo", value="meter", dist=dist)
        self.enterContext(
            patch.object(extensions.metadata, "entry_points", return_value=[ep])
        )
        self.enterContext(
            patch.object(extensions, "_settings", return_value=(set(), set()))
        )

    def write(self, *names, api=(1, 1)):
        self.path.write_text(
            json.dumps(
                {
                    "api": api,
                    "hooks": [
                        {"kind": "decorator", "name": name, "target": "meter:mark"}
                        for name in names
                    ],
                }
            )
        )

    def test_metadata(self):
        self.write("measure")
        with patch.object(extensions, "import_module", side_effect=AssertionError):
            self.assertIn("measure", dir(hug))
            self.assertEqual(extensions.discover()[0].name, "measure")
            for names in (("run", "run"), ("get",), ("progress",), ("bad.name",)):
                self.write(*names)
                with self.assertRaises(ValueError):
                    extensions.discover()
            self.write("measure", api=(2, 3))
            with self.assertRaisesRegex(ValueError, "incompatible"):
                extensions.discover()
            with patch.object(
                extensions, "_settings", return_value=({"demo"}, {"demo"})
            ):
                self.assertFalse(extensions.discover())

    def test_progress(self):
        events = []
        with extensions.execution(events.append):
            self.assertEqual(list(hug.progress(range(2))), [0, 1])
            with (
                extensions.execution(events.append, lambda: True),
                self.assertRaises(CancelledError),
            ):
                hug.progress(0)
            hug.progress(1, "done")
        self.assertEqual([e.fraction for e in events], [0.5, 1, 1])
        with self.assertRaises(ValueError):
            hug.progress(float("nan"))

    def test_bad_metadata_is_local(self):
        self.write("broken", api=(2, 3))
        self.assertFalse(hasattr(hug, "broken"))
        self.assertNotIn("broken", dir(hug))
        from hug import rendering

        self.assertEqual(rendering.API, 1)
        self.assertIn("incompatible", extensions.inventory()[1][0])

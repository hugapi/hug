import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from hug_review import dispatch, preview


class Provider(unittest.TestCase):
    def test_dispatch(self):
        provider = Mock(return_value="untrusted")
        payload = preview({"findings": [{"id": "HFR004", "why": "PRIVATE"}]})
        plan = dispatch(payload, None, provider)
        with self.assertRaises(ValueError):
            dispatch(payload, "wrong", provider)
        provider.assert_not_called()
        dispatch(payload, plan["confirm"], provider)
        provider.assert_called_once_with(payload)
        self.assertNotIn("PRIVATE", payload)

    def test_extension(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        hug = Path(sys.executable).with_name("hug")

        def run(*args):
            return subprocess.run(
                [hug, "ai_review", *args],
                check=False,
                input='{"findings":[{"id":"HFR004","path":"PRIVATE"}]}',
                capture_output=True,
                text=True,
                cwd=root,
                timeout=15,
            )

        self.assertNotEqual(run().returncode, 0)
        (root / "pyproject.toml").write_text(
            '[tool.hug.extensions]\nenabled=["hug-review"]\n[tool.hug.authoring.review]\nprovider="fake"'
        )
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("PRIVATE", result.stdout)
        self.assertIn(
            "untrusted",
            json.loads(run("--confirm", json.loads(result.stdout)["confirm"]).stdout),
        )
        self.assertEqual(len(list(root.iterdir())), 1)

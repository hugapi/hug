"""Exercise the installed browser CLI and real shipping functions."""

import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from test_runtime import FIXTURE, HUG, request, server_process


class WebShipping(unittest.TestCase):
    def test_explicit_web_shipping(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="hug web ")))
        for example in ("shipping", "express"):
            with self.subTest(example=example):
                source = (FIXTURE.parents[1] / example / "file.py").read_bytes()
                (root / "file.py").write_bytes(source)
                output, errors = root / "stdout", root / "stderr"
                with server_process(
                    [HUG, "ui", "--web", "--no-open", "calculate_shipping"],
                    cwd=root,
                    output=output,
                    errors=errors,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                ) as child:
                    deadline = time.monotonic() + 10
                    while "\n" not in output.read_text():
                        if child.poll() is not None or time.monotonic() > deadline:
                            self.fail(errors.read_text())
                        time.sleep(0.01)
                    url = urlsplit(output.read_text().splitlines()[0])
                    self.assertEqual((url.scheme, url.hostname), ("http", "127.0.0.1"))
                    status, cookie, page = request(url.netloc)
                    self.assertEqual(status, 200)
                    cases = [
                        ({"weight": "bad"}, None),
                        ({"weight": "10"}, "12.5"),
                        ({"weight": "10", "international": "true"}, "45.0"),
                    ]
                    if example == "express":
                        cases.append((dict(cases[-1][0], speed="express"), "53.0"))
                    for values, answer in cases:
                        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                        status, _, page = request(
                            url.netloc,
                            dict(values, _hug_csrf=token),
                            Cookie=cookie.split(";")[0],
                        )
                        if answer is None:
                            self.assertEqual(status, 400)
                        else:
                            self.assertEqual(status, 200)
                            self.assertIn(f'<pre id="hug-result">{answer}</pre>', page)

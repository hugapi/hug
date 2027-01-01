"""An explicit standalone file selection supplies bytes to exactly one call."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import dataclass
from http.client import HTTPConnection
from pathlib import Path
from typing import Annotated

from hug._pages import describe
from hug._signatures import signature
from hug._worker import _handler, fixture_ui

import hug
from test_runtime import HUG, request, server
from test_utilities import EXAMPLES, HAS_IMAGES

Upload = Annotated[bytes, hug.File(max_bytes=8)]


def inspect_bytes(data: Upload, /, count: int = 1):
    raise AssertionError("Planning invoked the file handler")


def plan(fn, context="ui"):
    return _handler(fn, signature(fn), context, None, None)


class FilePlanning(unittest.TestCase):
    def test_explicit_byte_limit_and_single_media_type(self):
        with self.assertRaises(TypeError):
            hug.File()
        with self.assertRaises(TypeError):
            hug.File(1)
        for size in [0, 49_153, -2, True, 4.5, "5"]:
            with (
                self.subTest(size=size),
                self.assertRaisesRegex(ValueError, "max_bytes"),
            ):
                hug.File(max_bytes=size)
        for mime in [
            "",
            "image/*",
            ".png",
            "Image/PNG",
            "a/é",
            "a/b\n",
            "a/b,c/d",
            "a/" + "b" * 126,
            2,
        ]:
            with self.subTest(mime=mime), self.assertRaisesRegex(ValueError, "MIME"):
                hug.File(max_bytes=1, accept=mime)

        def choose(
            *, data: Annotated[bytes, hug.File(max_bytes=49152, accept="image/png")]
        ):
            pass

        self.assertEqual(
            plan(inspect_bytes)[3][0],
            ("data", "file", ["8", ""], None, False, False, True),
        )
        self.assertEqual(
            plan(choose)[3][0],
            ("data", "file", ["49152", "image/png"], None, True, False, True),
        )

    def test_no_cli_http_page_or_fixture_upload(self):
        for action in ["run", "dev", "command", "serve"]:
            with (
                self.subTest(action=action),
                self.assertRaisesRegex(ValueError, "hug ui"),
            ):
                plan(inspect_bytes, action)
        with self.assertRaisesRegex(ValueError, "hug ui"):
            describe(lambda: hug.form(inspect_bytes), None, _handler)()
        with self.assertRaisesRegex(ValueError, "hug ui"):
            fixture_ui(inspect_bytes, lambda _: self.fail("Fixture started"))

    def test_one_required_top_level_file_with_scalar_siblings(self):
        @dataclass
        class Attachment:
            data: Upload

        @dataclass
        class Options:
            size: int

        def two(first: Upload, second: Upload):
            pass

        def nested(item: Attachment):
            pass

        def sibling(data: Upload, options: Options):
            pass

        def repeats(data: Upload, tags: list[str]):
            pass

        def unmarked(data: bytes):
            pass

        def text(data: Annotated[str, hug.File(max_bytes=3)]):
            pass

        def nullable(data: Upload | None):
            pass

        def default(data: Upload = b"sample"):
            pass

        def mixed(data: Annotated[Upload, hug.NonEmpty()]):
            pass

        for function in [
            two,
            nested,
            sibling,
            repeats,
            unmarked,
            text,
            nullable,
            default,
            mixed,
        ]:
            with (
                self.subTest(fn=function.__name__),
                self.assertRaisesRegex(ValueError, "hug.File"),
            ):
                plan(function)


BOUNDARY = "HugBoundary7"
SOURCE = """from pathlib import Path
from typing import Annotated
import hug

def check(data: Annotated[bytes, hug.File(max_bytes=8)], /, count: int = 1):
    assert type(data) is bytes
    Path('called').write_bytes(data)
    return len(data) * count
"""


def multipart(parts):
    body = bytearray()
    for name, value, filename in parts:
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if filename is not None:
            disposition += f'; filename="{filename}"\r\nContent-Type: image/png'
        body.extend(f"--{BOUNDARY}\r\n{disposition}\r\n\r\n".encode())
        body.extend(value)
        body.extend(b"\r\n")
    body.extend(f"--{BOUNDARY}--\r\n".encode())
    return body


class FileInput(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def start(self, name="check", *, source=SOURCE, stderr_path=None):
        if source is not None:
            (self.root / "file.py").write_text(source, encoding="utf-8")
        self.host = self.enterContext(server(self.root, name, stderr_path=stderr_path))
        status, cookie, page = request(self.host)
        self.assertEqual(status, 200)
        self.assertIn('enctype="multipart/form-data"', page)
        self.assertIn('type="file"', page)
        self.cookie = cookie.split(";")[0]
        self.csrf = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1].encode()
        return page

    def submit(self, *parts, token=None, truncate=False, epilogue=b""):
        body = multipart(
            [("_hug_csrf", self.csrf if token is None else token, None), *parts]
        )
        if truncate:
            body = body[:-10]
        body.extend(epilogue)
        connection = HTTPConnection(self.host, timeout=5)
        try:
            connection.request(
                "POST",
                "/",
                body,
                {
                    "Cookie": self.cookie,
                    "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
                },
            )
            response = connection.getresponse()
            return response.status, response.read().decode()
        finally:
            connection.close()

    def test_review_matches_the_enforced_limit_and_advisory_mime(self):
        # The client declares image/png in both requests. The file hint
        # guides selection, while the byte limit governs admission.
        chosen = ("data", b"12345678", "sample.png")
        for size, mime, status in ((7, "image/png", 400), (8, "text/plain", 200)):
            source = SOURCE.replace("max_bytes=8", f'max_bytes={size}, accept="{mime}"')
            page = self.start(source=source)
            self.assertIn(f'accept="{mime}"', page)
            snapshot = subprocess.check_output(
                [HUG, "inspect", "file.py:check", "--json"], cwd=self.root, timeout=10
            )
            (self.root / f"{size}.json").write_bytes(snapshot)
            self.assertFalse((self.root / "called").exists())
            self.assertEqual(self.submit(chosen)[0], status)
        self.assertEqual((self.root / "called").read_bytes(), chosen[1])
        result = subprocess.run(
            [HUG, "diff", "--strict", "--json", "7.json", "8.json"],
            check=False,
            cwd=self.root,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1, result)
        changes = json.loads(result.stdout)["changes"]
        self.assertEqual({c["kind"] for c in changes}, {"file_limit", "file_accept"})

    def test_guide_rejects_invalid_encoding_and_accepts_a_new_selection(self):
        guide = Path(__file__).resolve().parents[1] / "docs/file-input.md"
        source = (
            guide.read_text(encoding="utf-8")
            .split("```python\n", 1)[1]
            .split("```", 1)[0]
        )
        self.start("count_lines", source=source)
        status, page = self.submit(
            ("document", b"\xff", "private.txt"), ("skip_blank", b"true", None)
        )
        self.assertEqual(status, 400)
        self.assertIn("Choose a UTF-8 text file.", page)
        self.assertIn("Select the file again", page)
        self.assertRegex(page, r'name="skip_blank"[^>]*checked')
        for extra, expected in [((), 3), ((("skip_blank", b"true", None),), 2)]:
            status, page = self.submit(
                ("document", b"first\n\nsecond", "test.txt"), *extra
            )
            self.assertEqual(status, 200)
            self.assertIn(f'<pre id="hug-result">{expected}</pre>', page)

    def test_unexpected_error_hides_filename_and_bytes_even_on_local_stderr(self):
        errors = self.root / "stderr"
        source = SOURCE.replace(
            "return len(data) * count", "raise ValueError('private error', data)"
        )
        self.start(source=source, stderr_path=errors)
        status, page = self.submit(("data", b"marker42", "private.png"))
        self.assertEqual(status, 500)
        self.assertNotIn("Check the terminal", page)
        self.assertEqual((self.root / "called").read_bytes(), b"marker42")
        for secret in ["private error", "marker42", "private.png", "Traceback"]:
            self.assertNotIn(secret, page)
            self.assertNotIn(secret.encode(), errors.read_bytes())

    def test_binary_and_empty_file_reach_python_without_filename(self):
        self.start()
        for content in [b"", b"\x00\xff\r\n\x80abc"]:
            with self.subTest(content=content):
                status, page = self.submit(
                    ("data", content, "private.png"), ("count", b"3", None)
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{len(content) * 3}</pre>', page)
                self.assertEqual((self.root / "called").read_bytes(), content)
                self.assertNotIn("private.png", page)

    def test_missing_and_oversized_files_explain_how_to_retry(self):
        self.start()
        self.assertEqual(self.submit()[0], 400)
        for data, name, code in [
            (b"", "", "required"),
            (b"canary123", "private.png", "file_too_large"),
        ]:
            with self.subTest(code=code):
                status, page = self.submit(("data", data, name))
                self.assertEqual(status, 400)
                self.assertIn(f'data-code="{code}"', page)
                self.assertIn('aria-invalid="true"', page)
                self.assertIn('href="#hug-field-data"', page)
                self.assertNotIn("private.png", page)
                self.assertNotIn("canary", page)
        self.assertFalse((self.root / "called").exists())

    def test_invalid_transport_or_scalar_never_calls_the_handler(self):
        self.start()
        part = ("data", b"canary", "private.png")
        for parts in [
            (part, part),
            (("unknown", b"x", "extra.png"),),
            (part, ("count", b"bad", None)),
            (part, ("count", b"\xff", None)),
            (part, ("_hug_edit", b"add:data", None)),
            (part, ("count", b"1", None), ("count", b"2", None)),
            (("data", b"canary", None),),
        ]:
            with self.subTest(parts=parts):
                status, page = self.submit(*parts)
                self.assertEqual(status, 400)
                self.assertNotIn("canary", page)
        self.assertEqual(self.submit(part, token=b"wrong")[0], 403)
        self.assertEqual(self.submit(part, truncate=True)[0], 400)
        self.assertEqual(self.submit(part, epilogue=b"x" * 65_536)[0], 413)
        self.assertEqual(self.submit(("data", b"0" * 65_536, "large.png"))[0], 413)
        self.assertEqual(
            request(
                self.host, {"_hug_csrf": self.csrf, "data": "path"}, Cookie=self.cookie
            )[0],
            415,
        )
        self.assertFalse((self.root / "called").exists())

    @unittest.skipUnless(HAS_IMAGES, "requires hug[scripts] and Pillow")
    def test_png_picker_revalidates_contents_and_retains_no_file(self):
        from base64 import b64decode

        from test_image_adapter import padded

        for name in ["file.py", "app.py", "app.hug.toml"]:
            shutil.copy(EXAMPLES / "image_tool" / name, self.root)
        form = self.start("upload_thumbnail", source=None)
        self.assertIn('accept="image/png"', form)
        self.assertIn("Send PNG and convert", form)
        status, page = self.submit(("png", b"not a PNG", "private.png"))
        self.assertEqual(status, 400)
        self.assertIn("Choose a still PNG", page)
        self.assertIn(
            'aria-describedby="hug-field-png-error hug-field-png-file-info hug-field-png-hint"',
            page,
        )
        self.assertNotIn("private.png", page)
        self.assertNotIn("not a PNG", page)
        for fill in ("A", "ÿ"):
            data = b64decode(padded(24_000, fill))
            self.assertEqual(len(data), 24_000)
            status, page = self.submit(("png", data, "image.png"))
            self.assertEqual(status, 200)
            self.assertIn(">@@</pre>", page)
        status, page = self.submit(("png", b64decode(padded(24_001)), "image.png"))
        self.assertEqual(status, 400)
        self.assertIn('data-code="file_too_large"', page)

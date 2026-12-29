"""Exercise bounded file descriptors against the real local Flutter bridge."""

import base64
import io
import runpy
import unittest
from pathlib import Path

examples = Path(__file__).resolve().parents[1] / "examples/composition"
bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]
UPLOAD = """from typing import Annotated
from pathlib import Path
import hug

Path("imported").touch()

def length(blob: Annotated[bytes, hug.File(max_bytes=49_152, accept="image/png")], offset: int=0):
    assert type(blob) is bytes
    with Path("calls").open("a") as stream:
        print(len(blob),file=stream)
    if blob == b"bad":
        raise hug.InputError("blob","Choose a different file.")
    return len(blob)+offset
"""


class Upload(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send
    refuse = bridge["InstalledBridge"].refuse

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.source.write_text(UPLOAD)

    def submit(self, **values):
        return self.send({"action": "submit", "id": "length", "values": values})

    def test_resize(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("requires Pillow")
        self.source.write_text((examples / "resize.py").read_text())
        self.start("resize")
        root = self.send(OPEN)["root"]
        self.assertEqual(root["fields"][0]["kind"], "file")
        data = io.BytesIO()
        Image.new("RGB", (2, 2), "blue").save(data, "PNG")
        result = self.send(
            {
                "action": "submit",
                "id": "resize",
                "values": {
                    "png": {"base64": base64.b64encode(data.getvalue()).decode()},
                    "size": "10",
                },
            }
        )
        self.assertIn("10 × 10", str(result))

    def test_groups(self):
        self.source.write_text((examples / "journey.py").read_text())
        self.start("journey")
        root = self.send(OPEN)["root"]
        self.assertEqual(
            [v["group"] for v in root["fields"]],
            ["Origin", "Origin", "Destination", "Destination"],
        )
        self.assertIn(
            "Portland, US to Vancouver, US",
            str(
                self.send(
                    {
                        "action": "submit",
                        "id": "journey",
                        "values": {"from_code": "1", "to_code": "2"},
                    }
                )
            ),
        )

    def test_opaque_snapshot_and_full_bound(self):
        self.start("length")
        root = self.send(OPEN)["root"]
        file = root["fields"][0]
        self.assertEqual(file["kind"], "file")
        self.assertEqual(file["max_bytes"], 49152)
        self.assertEqual(file["accept"], "image/png")
        self.assertFalse(self.calls.exists())
        self.assertNotIn("examples", root)
        for invalid in (
            "./private-canary",
            None,
            ["abc"],
            {"path": "private-canary"},
            {"base64": "YWJj", "name": "private-canary"},
            {"base64": "!@#$"},
            {"base64": "A" * 65540},
        ):
            result = self.submit(blob=invalid)
            self.assertIn("blob", result["errors"])
            self.assertNotIn("private-canary", str(result))
        self.assertIn("blob", self.submit()["errors"])
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            self.submit(
                blob={"base64": base64.b64encode(bytes(range(256)) * 192).decode()},
                offset="1",
            ),
            {"result": "49153"},
        )
        self.assertIn("blob", self.submit()["errors"])
        self.assertEqual(self.calls.read_text(), "49152\n")
        self.assertEqual(self.send(OPEN)["root"], root)

    def test_missing_empty_invalid_and_explicit_resubmission(self):
        self.start("file.py:length")
        self.assertEqual(self.submit(blob={"base64": ""}), {"result": "0"})
        invalid = self.submit(blob={"base64": "YmFk"})
        self.assertEqual(invalid["errors"]["blob"], "Choose a different file.")
        self.assertIn("blob", self.submit()["errors"])
        self.assertEqual(self.submit(blob={"base64": "b2s="}), {"result": "2"})
        self.assertEqual(self.calls.read_text(), "0\n3\n2\n")

    def test_plain_bytes_unguarded_and_automatic_misuse_refused(self):
        for name, source in [
            (".", UPLOAD),
            ("file.py", UPLOAD),
            ("length", UPLOAD.replace("def length", "@hug.get('/')\ndef length")),
            ("length", UPLOAD.replace("49_152", "49_153")),
            ("length", UPLOAD.replace("offset: int=0", "_actor:str")),
            (
                "length",
                UPLOAD.replace(
                    "offset: int=0", "second: Annotated[bytes, hug.File(max_bytes=8)]"
                ),
            ),
            ("length", UPLOAD.replace("offset: int=0", "tags: list[str]")),
            (
                "length",
                UPLOAD.replace(
                    'Annotated[bytes, hug.File(max_bytes=49_152, accept="image/png")]',
                    "bytes",
                ),
            ),
        ]:
            with self.subTest(target=name, source=source):
                self.refuse(name, source)
                self.assertFalse((self.root / "imported").exists())

    def test_mixed_source_automatic_excludes_upload(self):
        self.source.write_text(UPLOAD + "\ndef add(x:int):return x+1\n")
        self.start(".")
        self.assertEqual(self.send(OPEN)["root"]["id"], "add")
        self.send(b" " * 65537, status=400)
        self.assertIn("error", self.submit(blob={"base64": "b2s="}))
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()

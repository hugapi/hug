"""Editor overlays over the installed CLI or an opt-in native build."""

import io
import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

DEFAULT = Path(sysconfig.get_path("scripts")) / (
    "hug.exe" if os.name == "nt" else "hug"
)
HUG = Path(os.environ.get("HUG_BIN", DEFAULT)).resolve()
SOURCE = """from pathlib import Path
Path("imported").touch()
import missing_dependency
def label(text: str, _token="hidden-value"): pass
note = "🦘"; __all__ = ["label", "label"]
"""


def frame(message):
    body = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


def unpack(data):
    stream = io.BytesIO(data)
    while header := stream.readline():
        assert header.startswith(b"Content-Length: ")
        assert stream.readline() == b"\r\n"
        yield json.loads(stream.read(int(header.partition(b":")[2])))


class EditorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hug editor ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def cli(self, *args, data=b"", status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="does-not-exist", PATH=""),
            input=data,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        self.assertNotIn(b"hidden-value", result.stdout + result.stderr)
        return result

    def test_unsaved_and_disk_have_identical_diagnostics(self):
        source = SOURCE.replace("\n", "\r\n").encode()
        overlay = self.cli(
            "check", "--stdin", "new.py", "--json", data=source, status=1
        )
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(
            json.loads(overlay.stdout)["diagnostics"][0]["code"], "HUG-EXPORT-001"
        )
        path = self.root / "new.py"
        path.write_bytes(source)
        disk = self.cli("check", "--json", "new.py", status=1)
        self.assertEqual(disk.stdout, overlay.stdout)
        fixed = self.cli(
            "check", "--stdin", "--json", "new.py", data=b"def changed(): pass"
        )
        self.assertEqual(json.loads(fixed.stdout)["diagnostics"], [])
        self.assertEqual(path.read_bytes(), source)

    def test_stdin_errors_and_strict_mode(self):
        for flags, data in (
            (("--stdin", "--runtime", "new.py"), SOURCE.encode()),
            (("--stdin",), b""),
            (("--stdin", "new.py"), b"\xff"),
        ):
            self.cli("check", *flags, data=data, status=2)
        result = self.cli(
            "check",
            "--stdin",
            "new.py",
            "--strict",
            data=b"__all__ = dynamic()",
            status=1,
        )
        self.assertIn(b"HUG-EXPORT-002", result.stderr)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_versions_utf16_rename_and_cli_parity(self):
        uri = (self.root / "new file.py").as_uri()

        def document(version):
            return {"uri": uri, "version": version}

        def change(version, text):
            return {
                "method": "textDocument/didChange",
                "params": {
                    "textDocument": document(version),
                    "contentChanges": [{"text": text}],
                },
            }

        messages = [
            {"method": "initialize", "id": "editor", "params": {"capabilities": {}}},
            {"method": "initialized", "params": {}},
            {
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        **document(1),
                        "languageId": "python",
                        "text": SOURCE,
                    }
                },
            },
            change(2, "def broken("),
            change(4, "def renamed(): pass\n__all__ = ['renamed']"),
            change(3, SOURCE),
            {
                "method": "textDocument/didClose",
                "params": {"textDocument": {"uri": uri}},
            },
            change(5, SOURCE),
            {"method": "shutdown", "id": 2},
            {"method": "exit"},
        ]
        result = self.cli("lsp", data=b"".join(map(frame, messages)))
        init, opened, broken, fixed, closed, shutdown = unpack(result.stdout)
        self.assertEqual(
            init["result"]["capabilities"]["textDocumentSync"]["change"], 1
        )
        self.assertEqual(shutdown, {"jsonrpc": "2.0", "id": 2, "result": None})
        for reply in (opened, broken, fixed, closed):
            self.assertEqual(reply["method"], "textDocument/publishDiagnostics")
            self.assertEqual(reply["params"]["uri"], uri)
        raw = self.cli(
            "check", "--json", "--stdin", "new.py", data=SOURCE.encode(), status=1
        )
        cli = json.loads(raw.stdout)["diagnostics"][0]
        diagnostic = opened["params"]["diagnostics"][0]
        self.assertEqual(diagnostic["code"], cli["code"])
        self.assertEqual(diagnostic["data"]["correction"], cli["correction"])
        self.assertIn(cli["reason"], diagnostic["message"])
        # One non-BMP character precedes the span, adding a second UTF-16 unit.
        self.assertEqual(
            diagnostic["range"]["start"],
            {"line": cli["line"] - 1, "character": cli["column"]},
        )
        self.assertEqual(broken["params"]["diagnostics"][0]["code"], "HUG-SOURCE-001")
        self.assertEqual(fixed["params"]["version"], 4)
        self.assertEqual(fixed["params"]["diagnostics"], [])
        self.assertEqual(closed["params"]["diagnostics"], [])
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_protocol_recovery_and_limits(self):
        invalid = b"Content-Length: 1\r\n\r\n?"
        result = self.cli(
            "lsp",
            data=invalid
            + frame({"id": 1, "method": "unknown"})
            + frame({"method": "exit"}),
            status=1,
        )
        self.assertEqual(
            [m["error"]["code"] for m in unpack(result.stdout)], [-32700, -32002]
        )
        self.cli("lsp", data=b"Content-Length: 999999999\r\n\r\n", status=2)

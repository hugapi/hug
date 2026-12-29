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

    def hovers(self, *operations):
        uri = "untitled:unsaved.py"
        requests = [{"id": "init", "method": "initialize"}]
        for index, op in enumerate(operations):
            if op is None:
                requests.append(
                    {
                        "method": "textDocument/didClose",
                        "params": {"textDocument": {"uri": uri}},
                    }
                )
            elif isinstance(op[1], str):
                version, text = op
                doc = {"uri": uri, "version": version}
                if index == 0:
                    doc.update(text=text, languageId="python")
                    requests.append(
                        {
                            "method": "textDocument/didOpen",
                            "params": {"textDocument": doc},
                        }
                    )
                else:
                    requests.append(
                        {
                            "method": "textDocument/didChange",
                            "params": {
                                "textDocument": doc,
                                "contentChanges": [{"text": text}],
                            },
                        }
                    )
            else:
                line, column, *action = op
                requests.append(
                    {
                        "method": "textDocument/" + (action[0] if action else "hover"),
                        "id": index,
                        "params": {
                            "textDocument": {"uri": uri},
                            "position": {"line": line, "character": column},
                        },
                    }
                )
        requests.extend(({"method": "shutdown", "id": "end"}, {"method": "exit"}))
        responses = list(
            unpack(self.cli("lsp", data=b"".join(map(frame, requests))).stdout)
        )
        self.assertTrue(responses[0]["result"]["capabilities"]["hoverProvider"])
        return [reply for reply in responses if isinstance(reply.get("id"), int)]

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_nested_record_resets_follow_the_owning_parameter(self):
        line = 'hug.form(save, clear_on_success=["parcel.weight", "parcel.address.zip_code"])'
        source = (
            """from dataclasses import dataclass
import hug
@dataclass
class Address:
    zip_code: str
    _hidden: str = 'hidden-value'
@dataclass
class Parcel:
    weight: int
    address: Address
def save(parcel: Parcel, label: str): pass
"""
            + line
        )
        position = (11, line.index("zip_code"))
        linked, edited, group, following, stale = self.hovers(
            (1, source),
            (*position, "definition"),
            (2, source.replace("address.zip_code", "address.zip")),
            (*position, "completion"),
            (10, 10),
            (10, 26),
            (3, source.replace("zip_code: str", "zip_code: Unknown")),
            (*position, "completion"),
        )
        self.assertEqual(
            linked["result"]["range"]["start"], {"line": 10, "character": 9}
        )
        self.assertEqual(
            [item["label"] for item in edited["result"]],
            ["parcel.address.zip_code", "label"],
        )
        self.assertIn("required record", group["result"]["contents"]["value"])
        self.assertIn("label", following["result"]["contents"]["value"])
        self.assertIsNone(stale["result"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_form_target_navigation_and_reviewed_suggestions(self):
        line = 'label = "📦"; hug.form(save, clear_on_success=["email", "te"], focus_on_success="text")'
        source = (
            "import hug\r\ndef save(email: str, text: str, _actor=None): pass\r\n"
            + line
        )
        partial = line.index('"te"') + 3
        focus = line.index('"text"') + 2
        completion = (2, partial, "completion")
        definition = (2, focus, "definition")
        proposed, linked, renamed, stale, broken, hidden, closed = self.hovers(
            (1, source),
            completion,
            definition,
            (2, source.replace("text: str", "message: str")),
            completion,
            (1, source),
            definition,
            (3, "def save("),
            completion,
            (4, "__all__ = []\n" + source),
            (3, partial, "completion"),
            None,
            definition,
        )
        (item,) = proposed["result"]
        self.assertEqual(item["label"], "text")
        self.assertEqual(
            item["textEdit"]["range"]["start"], {"line": 2, "character": partial - 1}
        )
        self.assertEqual(item["textEdit"]["range"]["end"]["character"], partial + 1)
        self.assertEqual(linked["result"]["uri"], "untitled:unsaved.py")
        self.assertEqual(
            linked["result"]["range"]["start"], {"line": 1, "character": 21}
        )
        self.assertEqual([item["label"] for item in renamed["result"]], ["message"])
        for reply in (stale, broken, hidden, closed):
            self.assertIsNone(reply["result"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_composed_parameter_hover(self):
        source = """import hug
def lookup(number:int, *, _actor="hidden-value")->str: pass
@hug.inject(item=hug.bind(lookup, prefix="from_"))
def show(item:str)->str: return item
"""
        (hover,) = self.hovers((1, source), (3, 10))
        value = hover["result"]["contents"]["value"]
        self.assertIn("show.item <- lookup", value)
        self.assertIn("from_number", value)
        self.assertNotIn("_actor", value)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_hover_latest_valid_coordinates_and_inspection_parity(self):
        text = (
            'from pathlib import Path\r\nPath("imported").touch()\r\n'
            "def quote(𐐀: str, poids: float, *,\r\n"
            "          enabled=False): return poids\r\n"
        )
        # The non-BMP identifier before poids occupies two UTF-16 units.
        line = text.splitlines()[2]
        column = len(line[: line.index("poids")].encode("utf-16-le")) // 2
        name = (2, column)
        first, last, end, inferred, body, changed, broken, closed, invalid = (
            self.hovers(
                (1, text),
                name,
                (2, column + 4),
                (2, column + 5),
                (3, 10),
                (3, 33),
                (3, text.replace("poids: float", "label: str")),
                (2, text),
                name,
                (4, "def quote("),
                name,
                None,
                name,
                (2, -1),
            )
        )
        self.assertEqual(first["result"], last["result"])
        self.assertEqual(
            first["result"]["range"],
            {
                "start": {"line": 2, "character": column},
                "end": {"line": 2, "character": column + 5},
            },
        )
        for response in [end, body, broken, closed]:
            self.assertIsNone(response["result"])
        self.assertEqual(invalid["error"]["code"], -32602)
        self.assertIn("label — text", changed["result"]["contents"]["value"])
        self.assertEqual(list(self.root.iterdir()), [])
        (self.root / "file.py").write_bytes(text.encode())
        fields = json.loads(self.cli("inspect", "file.py:quote", "--json").stdout)[
            "fields"
        ]
        for response, field in [(first, fields[1]), (inferred, fields[2])]:
            contents = response["result"]["contents"]
            self.assertEqual(contents["kind"], "plaintext")
            for key in ["name", "binding", "control", "reason"]:
                self.assertIn(field[key], contents["value"])
            self.assertIn(
                "required" if field["required"] else "optional", contents["value"]
            )
            self.assertIn("Inferred from source", contents["value"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_file_hover_distinguishes_required_and_defaulted_private_inputs(self):
        line = "def attach(data: Annotated[bytes, hug.File(max_bytes=64)], *, _owner): pass"
        source = "from typing import Annotated\nimport hug\n" + line
        field = (2, line.index("data"))
        required, private, defaulted = self.hovers(
            (1, source),
            field,
            (2, line.index("_owner")),
            (2, source.replace("_owner", "_owner=None")),
            field,
        )
        text = required["result"]["contents"]["value"]
        self.assertIn("private inputs", text)
        self.assertNotIn("_owner", text)
        self.assertNotIn("hug ui", text)
        self.assertIsNone(private["result"])
        self.assertIn("Use hug ui", defaulted["result"]["contents"]["value"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_hover_private_hidden_rebound_and_sensitive_fields(self):
        text = (
            "def show(_actor, *,\n"
            '    token: str="hidden-value",\n'
            '    mode: Literal["hidden-value"]="hidden-value"):\n'
            '    """hidden-value"""\n'
            "def _local(value): pass\n"
            "def hidden(value): pass\n"
            '__all__ = ["show"]\n'
        )
        private, token, choice, local, hidden, dynamic, rebound, duplicate = (
            self.hovers(
                (1, text),
                (0, 9),
                (1, 4),
                (2, 4),
                (4, 11),
                (5, 11),
                (2, text.replace('["show"]', "compute()")),
                (2, 4),
                (3, text + "show = replaced\n"),
                (2, 4),
                (4, text + "def show(): pass\n"),
                (2, 4),
            )
        )
        for response in [private, local, hidden, dynamic, rebound, duplicate]:
            self.assertIsNone(response["result"])
        self.assertIn(
            "Secret inputs require a custom interface",
            token["result"]["contents"]["value"],
        )
        self.assertIn("choices omitted", choice["result"]["contents"]["value"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_hover_all_binding_kinds_unicode_and_sensitive_literals(self):
        source = (
            "def send(\n"
            "    𐐀: int, _private, /,\n"
            "    cafe\u0301: str,\n"
            "    *args,\n"
            "    _other: str,\n"
            '    password: Literal["hidden-value"]="hidden-value",\n'
            '    key: Literal["hidden-value"]="hidden-value",\n'
            "    **options\n"
            "): pass\n"
        )
        pos, arg, args, private, password, key, options, invalid = self.hovers(
            (1, source),
            (1, 4),
            (2, 8),
            (3, 5),
            (4, 4),
            (5, 4),
            (6, 4),
            (7, 6),
            (2, source + "# /// script\n"),
            (1, 4),
        )
        self.assertEqual(pos["result"]["range"]["end"]["character"], 6)
        self.assertEqual(arg["result"]["range"]["end"]["character"], 9)
        for message, binding in [
            (pos, "positional_only"),
            (arg, "positional_or_keyword"),
            (args, "var_positional"),
            (password, "keyword_only"),
            (key, "keyword_only"),
            (options, "var_keyword"),
        ]:
            self.assertIn(binding, message["result"]["contents"]["value"])
        self.assertIn("Secret inputs", password["result"]["contents"]["value"])
        self.assertIn("unresolved", key["result"]["contents"]["value"])
        self.assertIsNone(private["result"])
        self.assertIsNone(invalid["result"])

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_nullable_controls_follow_unsaved_typing_edits(self):
        text = (
            'from pathlib import Path\nPath("imported").touch()\n'
            "import missing_dependency\n"
            "def quote(\n"
            '    speed: typing.Literal["ground", "air"] | None,\n'
            "    notes: Optional[Annotated[str, hug.TextArea(rows=5)]] = None,\n"
            "    discount: typing.Optional[float] = None,\n"
            '    key: typing.Union[None, Literal["hidden-value"]] = "hidden-value",\n'
            "): pass\n"
        )
        edited = text.replace('typing.Literal["ground", "air"] | None', "float | None")
        responses = self.hovers(
            (1, text),
            (4, 4),
            (5, 4),
            (6, 4),
            (7, 4),
            (3, edited),
            (2, text),
            (4, 4),
        )
        speed, notes, discount, key, revised = [
            reply["result"]["contents"]["value"] for reply in responses
        ]
        self.assertIn("nullable_select (required", speed)
        self.assertIn("choices omitted", speed)
        self.assertNotIn("ground", speed)
        self.assertIn("nullable_textarea (optional", notes)
        self.assertIn("TextArea(rows=5)", notes)
        self.assertIn("nullable_number (optional", discount)
        self.assertIn("unresolved", key)
        self.assertIn("nullable_number (required", revised)
        self.assertEqual(list(self.root.iterdir()), [])
        (self.root / "shipping.py").write_text(text)
        summary = json.loads(self.cli("inspect", "quote", "--json").stdout)
        for item, explanation in zip(
            summary["fields"], (speed, notes, discount, key), strict=True
        ):
            self.assertIn(item["control"] or "unresolved", explanation)

    def test_nullable_inspection_docs_and_flag_completion(self):
        text = (
            'from pathlib import Path\nPath("imported").touch()\n'
            "import typing, datetime, hug\n"
            "from typing import Literal, Optional, Annotated\n"
            "def quote(\n"
            '    speed: Literal["ground", "air"] | None,\n'
            "    notes: Optional[Annotated[str, hug.TextArea(rows=5)]] = None,\n"
            "    discount: typing.Optional[float] = None,\n"
            "    pickup: typing.Union[None, datetime.date] = None,\n"
            '    secret: None | typing.Literal["hidden-value"] = "hidden-value",\n'
            "): pass\n"
        )
        (self.root / "shipping.py").write_text(text)
        fields = json.loads(self.cli("inspect", "quote", "--json").stdout)["fields"]
        self.assertEqual(
            [f["control"] for f in fields],
            [
                "nullable_select",
                "nullable_textarea",
                "nullable_number",
                "nullable_date",
                None,
            ],
        )
        self.assertEqual(fields[0]["choices"], ["ground", "air"])
        self.assertEqual(fields[-1]["choices"], [])
        for command in ("inspect", "docs"):
            output = self.cli(command, "quote").stdout.decode()
            for field in fields[:-1]:
                self.assertIn(field["control"], output)
                self.assertIn(field["reason"], output)
        self.assertEqual(
            self.cli("completion", "--", "run", "quote", "--null-").stdout.splitlines(),
            [b"--null-discount", b"--null-notes", b"--null-pickup", b"--null-speed"],
        )

"""Public execution descriptions, single submissions and inert discovery."""

import argparse
import json
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _destination as client
from hug import _execution as service


class Execution(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "file.py"
        self.path.write_text("""from pathlib import Path
from dataclasses import dataclass
from typing import Annotated
import hug

calls=Path(__file__).with_name("calls")
Path(__file__).with_name("imported").touch()

@dataclass
class Label:
    label:str
    _note:str

def valid(name,count):
    return name!="wrong" or count>1

@hug.require(valid,field="count",message="Use more.")
def ticket(name:Annotated[str,hug.Length(min=1)],count:int=1,*, extra: int|None=None)->Label:
    with calls.open("a") as stream:
        stream.write("+")
    if name=="fail":
        raise ValueError("PRIVATE")
    return Label(name*count,"PRIVATE")
""")
        self.contract = service.describe(self.path, "ticket")
        self.loaded = {}
        self.info = self.send({"action": "describe", "name": "ticket"})

    def send(self, event):
        return service._dispatch(self.path, self.contract, event, "first", self.loaded)

    def invoke(self, **values):
        return self.send(
            {
                "action": "invoke",
                "name": "ticket",
                "id": self.info["id"],
                "values": values,
            }
        )

    def test_public_result_failure_and_authoritative_validation(self):
        self.assertFalse((self.root / "imported").exists())
        self.assertNotIn("PRIVATE", json.dumps(self.info))
        self.assertEqual(self.invoke(name="")["status"], "invalid")
        self.assertEqual(self.invoke(name="wrong")["status"], "correction")
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual(
            self.invoke(name="P", count=2, extra=None),
            {"status": "ok", "value": {"label": "PP"}},
        )
        self.assertEqual(self.invoke(name="fail"), {"status": "failed"})
        self.assertEqual((self.root / "calls").read_text(), "++")

    def test_refuse_unknown_generation_or_changed_source_without_import(self):
        event = {
            "action": "invoke",
            "name": "ticket",
            "id": self.info["id"],
            "values": {"name": "P"},
        }
        self.assertEqual(
            service._dispatch(self.path, self.contract, event, "next", {})["status"],
            "refused",
        )
        self.path.write_text("raise RuntimeError()")
        self.assertEqual(self.send(event)["status"], "refused")
        self.assertFalse((self.root / "imported").exists())

    def test_rebound_function_cannot_replace_reviewed_definition(self):
        self.path.write_text(
            "def ticket(name:str): return name\nif True:\n    def ticket(name:str): return 'changed'\n"
        )
        self.contract = service.describe(self.path, "ticket")
        self.info = self.send({"action": "describe", "name": "ticket"})
        self.assertEqual(self.invoke(name="test")["status"], "refused")

    def test_duplicate_keys_are_never_submitted(self):
        a, b = socket.socketpair()
        with a, b:
            a.sendall(b'{"values":{"name":"first","name":"other"}}')
            a.shutdown(socket.SHUT_WR)
            with self.assertRaises(ValueError):
                client._read(b)

    def bind(self, **extra):
        args = argparse.Namespace(
            aws=True,
            account="123456789012",
            region="us-east-2",
            profile="test",
            function=None,
            remote_only=True,
        )
        with patch("hug._aws.pinned", return_value=lambda event: self.info | extra):
            return client.connect(args, "ticket")

    def test_reject_unrecognized_envelopes_and_malformed_description(self):
        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.bind(unexpected="private")
        self.contract["fields"][0][1] = "callable"
        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.bind()

    def test_reject_injected_text_or_unprojected_private_data(self):
        args = argparse.Namespace(
            aws=True,
            account="123456789012",
            region="us-east-2",
            profile="test",
            function=None,
            remote_only=True,
        )
        responses = iter(
            [
                self.info,
                {
                    "status": "ok",
                    "value": {"labels": [{"x": "public", "_private": "secret"}]},
                },
                {"status": "ok", "value": "\x1b[2J"},
            ]
        )
        with patch("hug._aws.pinned", return_value=lambda event: next(responses)):
            plan, _, _ = client.connect(args, "ticket")
            self.assertEqual(plan[0](None, name="P"), {"labels": [{"x": "public"}]})
            with self.assertRaisesRegex(RuntimeError, "withheld"):
                plan[0](None, name="P")


class ExecutionArguments(unittest.TestCase):
    def test_local_flags(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "file.py").write_text(
            "def toggle(on:str='no', aws:bool=False, socket:str='off'):\n    return on + socket + str(aws)\n"
        )
        for args, expected in (
            (["toggle", "--socket", "ok"], "nookFalse"),
            (["--local", "toggle", "--on", "yes", "--aws"], "yesoffTrue"),
        ):
            result = subprocess.run(
                ["hug", "run", *args],
                check=False,
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(expected, result.stdout)

    def test_remote_flags(self):
        reply = {
            "contract": {
                "fields": [["remote_only", "bool", [], False, False, False, False]]
            }
        }
        with (
            patch.object(client, "connect", return_value=(None, None, reply)),
            patch.object(client._native, "execute") as execute,
        ):
            with self.assertRaises(SystemExit):
                client.run(["run", "toggle", "--on", "sock", "--remote-only"])
            execute.assert_not_called()
            client.run(["run", "--on", "sock", "toggle", "--", "--remote-only"])
            self.assertEqual(execute.call_args.args[2], ["--remote-only"])

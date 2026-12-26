"""Exercise the private native parent/child protocol in disposable projects."""

import json
import socket
import subprocess
import sys
import tomllib
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    DIRECT,
    EDIT,
    HUG,
    NAME,
    SCRIPTS,
    SUFFIX,
    TRIPWIRE,
    Project,
    protocol_args,
    source_argument,
)

BINARY = Path(DIRECT).resolve() if DIRECT else SCRIPTS / f"hug-studio{SUFFIX}"
PROJECT = b'{"op":"project"}'


def message(op, **data):
    return json.dumps(
        {"op": op, **data}, ensure_ascii=False, separators=(",", ":")
    ).encode()


@unittest.skipUnless(BINARY.is_file(), "Install hug studio or set GUIBUILDER_BIN")
class NativePipe(Project):
    def command(self, *selection):
        if not selection:
            selection = ("--source", source_argument(self.source), "--function", NAME)
        return [BINARY, "--studio-pipe", *selection, "--hug", HUG, *protocol_args()]

    def batch(self, data, *selection):
        result = subprocess.run(
            self.command(*selection),
            input=data,
            cwd=self.project,
            capture_output=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(result.stderr, b"")
        self.assertTrue(not result.stdout or result.stdout.endswith(b"\n"))
        return [json.loads(line) for line in result.stdout.splitlines()]

    @contextmanager
    def session(self, *selection):
        with subprocess.Popen(
            self.command(*selection),
            cwd=self.project,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as child:
            # A lost flush or unsolicited greeting must fail the test, never hang CI.
            watchdog = Timer(25, child.kill)
            watchdog.start()

            def ask(op, *, ok=True, **data):
                child.stdin.write(message(op, **data) + b"\n")
                child.stdin.flush()
                line = child.stdout.readline()
                self.assertTrue(line.endswith(b"\n"))
                reply = json.loads(line)
                self.assertIs(reply["ok"], ok, reply)
                self.assertEqual(set(reply), {"ok", "result" if ok else "error"})
                if not ok:
                    self.assertTrue(reply["error"])
                    return reply["error"]
                self.assertNotIn("html", reply["result"])
                return reply["result"]

            try:
                yield ask
            finally:
                child.stdin.close()
                child.wait()
                watchdog.cancel()
            self.assertEqual(child.returncode, 0, child.stderr.read())
            self.assertEqual(child.stdout.read(), b"")

    def test_no_greeting_and_handoff_checks_before_dispatch(self):
        self.assertEqual(self.batch(b""), [])
        self.source.write_bytes(TRIPWIRE + b"\ndef _private(): pass\n")
        args = self.command()
        for bad in (
            args[:-2],
            args[:-1] + ["wrong-protocol"],
            args[:1] + args[2:-2] + ["--studio-pipe", *args[-2:]],
            self.command(
                "--source", source_argument(self.source), "--function", "_private"
            ),
            self.command("--source", "file.py"),
        ):
            with self.subTest(args=bad):
                result = subprocess.run(
                    bad,
                    check=False,
                    cwd=self.project,
                    input=PROJECT + b"\n",
                    capture_output=True,
                    timeout=5,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_malformed_and_oversized_lines_do_not_desynchronize(self):
        limit = 256 * 1024
        exact = PROJECT.ljust(limit)
        lines = [
            b"",
            b"{",
            b'{"op":"\xff"}',
            b'{"op":"other"}',
            PROJECT + PROJECT,
            message("open", target=0, path="other.py"),
            exact + b" ",
            exact * 3 + PROJECT,
            exact + b"\r",
            PROJECT,
        ]
        replies = self.batch(b"\n".join(lines) + b"\n")
        self.assertEqual(len(replies), len(lines))
        for reply in replies[:-2]:
            self.assertFalse(reply["ok"])
            self.assertTrue(reply["error"])
        self.assertIn("256 KiB", replies[-3]["error"])
        self.assertEqual(replies[-1], replies[-2])
        self.assertTrue(replies[-1]["ok"])
        self.assertEqual(replies[-1]["result"]["targets"][0]["name"], NAME)

    def test_file_function_and_directory_scopes_remain_distinct(self):
        self.source.write_bytes(
            TRIPWIRE + b"\ndef other(): pass\ndef _private(): pass\n"
        )
        sibling = self.project / "extra.py"
        sibling.write_bytes(b"def sibling(): pass\n")
        for args, names in (
            ((), [NAME]),
            (("--source", source_argument(self.source)), [NAME, "other"]),
            (("--project", self.project), [NAME, "other", "sibling"]),
        ):
            with self.session(*args) as ask:
                for op in ("project", "rescan"):
                    self.assertCountEqual(
                        [x["name"] for x in ask(op)["targets"]], names
                    )
                ask("open", target=len(names), ok=False)
        self.assertCountEqual(self.project.iterdir(), [self.source, sibling])

    def test_form_requires_current_review_and_complete_save_line(self):
        source = b'from pathlib import Path\nPath("imported").touch()\n' + self.original
        self.source.write_bytes(source)
        edit = EDIT | {"button": "料金を計算"}
        with self.session() as ask:
            ask("project")
            opened = ask("open", target=0)
            self.assertEqual(
                [f["name"] for f in opened["fields"]], ["weight", "international"]
            )
            self.assertIn("button", opened["defaults"])
            draft = {"target": 0, "revision": opened["revision"], "overrides": edit}
            self.assertEqual(ask("preview", **draft), {})
            review = ask("review", **draft)
            self.assertIn(edit["button"], review["diff"])
            save = draft | {"digest": review["digest"]}
            ask("save", ok=False, **(save | {"overrides": EDIT}))
            self.source.write_bytes(source + b"# external change\n")
            self.assertIn("changed", ask("save", ok=False, **save))
        self.assertEqual(list(self.project.iterdir()), [self.source])
        self.source.write_bytes(source)
        # An interrupted frame can already contain a complete valid action.
        [refused] = self.batch(message("save", **save))
        self.assertFalse(refused["ok"])
        self.assertFalse(self.settings.exists())
        with self.session() as ask:
            saved = ask("save", **save)
            self.assertEqual(saved["overrides"], edit)
            self.assertNotEqual(saved["revision"], opened["revision"])
            self.assertEqual(ask("open", target=0), saved)
        self.assertEqual(tomllib.loads(self.settings.read_text("utf-8")), {NAME: edit})
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_page_preview_review_and_save_return_static_layout(self):
        before = b"""import hug
from pathlib import Path
Path("imported").touch()

@hug.page("/")
def home():
    return hug.column(hug.heading("North"))
"""
        self.source.write_bytes(before)
        with self.session(
            "--source", source_argument(self.source), "--function", "home"
        ) as ask:
            opened = ask("open", target=0)
            self.assertEqual(opened["page"]["root"]["children"][0]["kind"], "heading")
            change = {
                "target": 0,
                "revision": opened["revision"],
                "edits": [{"op": "text", "path": [0], "value": "South"}],
            }
            preview = ask("layout", mode="preview", **change)
            review = ask("layout", mode="review", **change)
            self.assertEqual(preview["page"], review["page"])
            self.assertIn("South", review["diff"])
            self.assertEqual(self.source.read_bytes(), before)
            saved = ask("layout", mode="save", digest=review["digest"], **change)
            self.assertEqual(saved["page"], preview["page"])
        self.assertEqual(self.source.read_bytes(), before.replace(b"North", b"South"))
        self.assertEqual(list(self.project.iterdir()), [self.source])

    @unittest.skipUnless(
        BINARY.parent == SCRIPTS, "Run needs a co-installed trusted Hug"
    )
    def test_explicit_run_requires_trust_and_stops_on_eof(self):
        self.assertEqual(self.source.read_bytes(), self.original)
        with self.session() as ask:
            self.assertEqual(ask("runstatus"), {"running": False})
            choice = {"target": 0, "revision": ask("open", target=0)["revision"]}
            review = ask("runreview", **choice)
            ask("run", trust=False, approval=review["approval"], ok=False, **choice)
            self.assertEqual(ask("runstatus"), {"running": False})
            review = ask("runreview", **choice)
            run = ask("run", trust=True, approval=review["approval"], **choice)
            self.assertTrue(run["running"])
            self.assertEqual(ask("runstatus"), run)
            app = urlsplit(run["url"])
            self.assertEqual(app.hostname, "127.0.0.1")
        with (
            self.assertRaises(OSError),
            socket.create_connection((app.hostname, app.port), timeout=1),
        ):
            self.fail("Application still running after native pipe closed")


if __name__ == "__main__":
    unittest.main()

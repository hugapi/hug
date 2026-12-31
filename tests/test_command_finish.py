"""Group finish hooks transform public command data before publication."""

import json
import unittest
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from unittest.mock import patch

import hug


@dataclass
class Item:
    sku: int
    cost: int
    _token: str


class CommandFinishTests(unittest.TestCase):
    def test_optional_finish_receives_none_once_with_selected_command(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                self.check_optional_finish(enabled)

    def check_optional_finish(self, enabled):
        events = []

        def finish(value):
            events.append(("finish", hug.console.command_name(), value))
            return value

        app = hug.commands(finish=finish if enabled else None)

        @app.cli
        def child():
            events.append(("child", hug.console.command_name()))

        result = hug.test.invoke(app, "child")
        self.assertEqual((result.exit_code, result.stdout), (0, ""), result)
        self.assertIsNone(result.return_value)
        expected = [("child", "child")]
        if enabled:
            expected.append(("finish", "child", None))
        self.assertEqual(events, expected)
        self.assertIsNone(hug.console.command_name())

    def test_nested_hooks_receive_only_public_data_and_leave_http_alone(self):
        events = []

        async def inner(value):
            events.append(("inner", value))
            return {"item": value, "_token": "private"}

        def outer(value):
            events.append(("outer", value))
            return [{"sku": value["item"]["sku"] + 1, "_cost": "private"}]

        child = hug.Group("items", finish=inner)
        app = hug.CLI(finish=outer)

        @child.get("/read", include=["sku"])
        @child.cli("read", aliases=("show",))
        def read() -> hug.Response[Item]:
            return hug.Response(Item(5, 80, "private"))

        app.include(child, http=False)
        self.assertEqual(read().body, Item(5, 80, "private"))
        with hug.TestClient(child) as client:
            self.assertEqual(client.get("/read").json(), {"sku": 5})
        self.assertEqual(events, [])
        result = hug.CliRunner(app).invoke(["items", "show"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            events, [("inner", {"sku": 5}), ("outer", {"item": {"sku": 5}})]
        )
        self.assertEqual(result.return_value, [{"sku": 6}])
        self.assertEqual(json.loads(result.stdout), result.return_value)
        self.assertNotIn("private", repr(result))

    def test_default_action_and_runner_results_are_scoped(self):
        events = []

        def default():
            events.append("default")

        def finish(value):
            events.append(value)
            return "done"

        runner = hug.CliRunner(hug.commands(default=default, finish=finish))
        result = runner.invoke([])
        self.assertEqual((result.exit_code, result.stdout), (0, "done\n"), result)
        self.assertEqual(result.return_value, "done")
        self.assertIsNone(runner.invoke(["--help"]).return_value)
        self.assertEqual(events, ["default", None])

    def test_return_value_without_finish_is_projected_not_parsed_stdout(self):
        app = hug.CLI()

        @app.cli
        def inspect_item():
            print("progress")
            return {"item": {"sku": 5, "_token": "private"}}

        result = hug.test.invoke(app, "inspect_item")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.stdout, 'progress\n{"item":{"sku":5}}\n')
        self.assertEqual(result.return_value, {"item": {"sku": 5}})

    def test_formatter_text_is_the_public_result(self):
        seen = []

        def format_item(value):
            seen.append(value)
            return f"SKU {value['sku']}"

        child = hug.CLI()

        @child.cli(output=format_item)
        def read() -> Item:
            return Item(5, 80, "private")

        result = hug.test.invoke(child, "read")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(result.return_value, "SKU 5")
        self.assertEqual(result.stdout, "SKU 5\n")

        def finish(value):
            seen.append(value)
            return value.lower()

        app = hug.commands(finish=finish)
        app.include(child)
        transformed = hug.test.invoke(app, "read")
        self.assertEqual(transformed.exit_code, 0, transformed)
        self.assertEqual(transformed.return_value, "sku 5")
        self.assertEqual(transformed.stdout, "sku 5\n")
        public = {"sku": 5, "cost": 80}
        self.assertEqual(seen, [public, public, "SKU 5"])

    def test_finish_return_annotation_is_enforced(self):
        def finish(value) -> int:
            return value

        app = hug.commands(finish=finish)

        @app.cli
        def read():
            return "private"

        result = hug.test.invoke(app, "read")
        self.assertEqual((result.exit_code, result.stdout), (1, ""), result)
        self.assertIsNone(result.return_value)
        self.assertNotIn("private", repr(result))

    def test_stdout_policy_skips_result_hooks_and_preserves_errors(self):
        finished = []
        app = hug.Group(finish=finished.append, cli_result="stdout")

        @app.cli
        def show(fail: bool = False):
            if fail:
                raise hug.CommandError("Unable to display.")
            print("public message")
            return "internal value"

        result = hug.test.invoke(app, "show")
        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr),
            (0, "public message\n", ""),
        )
        self.assertIsNone(result.return_value)
        error = hug.test.invoke(app, "show", "--fail")
        self.assertEqual((error.exit_code, error.stdout), (1, ""))
        self.assertIn("Unable to display.", error.stderr)
        self.assertEqual(finished, [])
        with self.assertRaises(ValueError):
            app.cli(output="json", result="stdout")

    def test_no_hook_or_runner_value_on_skipped_or_unsuccessful_dispatch(self):
        events = []
        app = hug.CLI(finish=events.append)

        @app.cli(result="silent")
        def silent():
            return "suppressed"

        @app.cli(result="status")
        def status(ok: bool = False) -> bool:
            return ok

        @app.cli
        def stop():
            raise hug.Exit(0)

        @app.cli
        def denied():
            raise PermissionError("internal-detail")

        @app.cli
        def fail():
            raise RuntimeError("internal-detail")

        for args, code in (
            (["--help"], 0),
            (["--completion", "bash"], 0),
            (["silent", "--bad"], 2),
            (["silent"], 0),
            (["status"], 1),
            (["status", "--ok"], 0),
            (["stop"], 0),
            (["denied"], 1),
            (["fail"], 1),
        ):
            with self.subTest(args=args):
                result = hug.CliRunner(app).invoke(args, prog_name="app")
                self.assertEqual(result.exit_code, code, result)
                self.assertIsNone(result.return_value)
                self.assertNotIn("internal-detail", repr(result))
                self.assertNotIn("suppressed", result.stdout)
                self.assertEqual(events, [])

    def test_http_error_keeps_public_stderr_and_skips_finish(self):
        events = []
        app = hug.Group(finish=events.append)

        @app.get("/read", status=503, include=["sku"])
        @app.cli("read")
        def read() -> hug.Response[Item]:
            return hug.Response(Item(5, 80, "private"))

        result = hug.test.invoke(app, "read")
        self.assertEqual((result.exit_code, result.stdout), (1, ""), result)
        self.assertEqual(json.loads(result.stderr), {"sku": 5})
        self.assertIsNone(result.return_value)
        self.assertEqual(events, [])

    def test_hook_failure_withholds_atomic_write_and_never_retries(self):
        for error in (SystemExit(0), hug.Exit(0), RuntimeError("private"), None):
            with self.subTest(error=error), TemporaryDirectory() as directory:
                self.check_failed_finish(error, directory)

    def check_failed_finish(self, error, directory):
        target = Path(directory) / "output"
        target.write_text("original")
        events = []

        def finish(value):
            events.append(value)
            if error is not None:
                raise error
            return object()  # Unsupported public shape.

        app = hug.commands(finish=finish)

        @app.cli
        def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            events.append("save")
            out.write("replacement")
            return "pending"

        result = hug.test.invoke(app, "save", "--out=output", cwd=directory)
        self.assertEqual((result.exit_code, result.stdout), (1, ""), result)
        self.assertIsNone(result.return_value)
        self.assertTrue(result.stderr)
        self.assertNotIn("private", repr(result))
        self.assertEqual(events, ["save", "pending"])
        self.assertEqual(target.read_text(), "original")
        self.assertEqual(list(target.parent.iterdir()), [target])

    def test_publication_failure_discards_transformed_value(self):
        app = hug.CLI(finish=lambda value: value + 1)

        @app.cli
        def save(out: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
            out.write("replacement")
            return 1

        with TemporaryDirectory() as directory:
            with patch("os.replace", side_effect=OSError("private")):
                result = hug.test.invoke(app, "save", "--out=output", cwd=directory)
            self.assertEqual((result.exit_code, result.stdout), (1, ""), result)
            self.assertIsNone(result.return_value)
            self.assertNotIn("private", repr(result))
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()

"""Replay reviewed histories after the original worker and its handles are gone."""

import subprocess
import sys
import unittest

from hug._workspace import Workspace


class ExportFidelityTests(unittest.TestCase):
    def setUp(self):
        self.worker = Workspace()
        self.addCleanup(self.worker.close)

    def request(self, op, **fields):
        reply = self.worker.request(dict(op=op, **fields))
        self.assertTrue(reply["ok"], reply)
        return reply

    def call(self, module, name, args, label, **kwargs):
        return self.request(
            "call",
            module=module,
            name=name,
            args=args,
            kwargs=kwargs,
            approval="once",
            label=label,
        )["result"]["token"]

    def replay(self, source, checks):
        subprocess.run(
            [sys.executable, "-I", "-S", "-c", source + checks],
            check=True,
            timeout=10,
        )

    def test_select_mutate_release_and_edit(self):
        record = self.call("json", "loads", ['{"sales":[3,4]}'], "operator")
        args = [{"$ref": record}, "sales"]
        denied = self.worker.request(
            {"op": "call", "module": "operator", "name": "getitem", "args": args}
        )
        self.assertFalse(denied["ok"])
        sales = self.call("operator", "getitem", args, "asyncio")
        alias = self.call("asyncio", "sleep", [0], "sales", result={"$ref": sales})
        self.request("release", token=sales)
        self.request(
            "invoke",
            token=alias,
            name="append",
            args=[5],
            approval="once",
            label="change",
        )
        total = self.call("builtins", "sum", [{"$ref": alias}], "total")
        self.assertEqual(
            self.request("inspect", token=total)["result"]["preview"]["text"], "12"
        )
        source = self.request("source")["source"]
        self.worker.close()
        for handle in (record, sales, alias, total):
            self.assertNotIn(handle, source)
        identity = "assert operator['sales'] is asyncio is sales and change is None\n"
        self.replay(source, identity + "assert sales == [3, 4, 5] and total == 12")
        edited = source.replace("append(5)", "append(9)")
        self.replay(edited, identity + "assert sales == [3, 4, 9] and total == 16")

    def test_import_aliases_do_not_leak_into_function_controls(self):
        self.call("builtins", "str", ["warmup"], "asyncio")
        self.call("asyncio", "sleep", [0], "response", result="ready")
        options = self.request("function_options")["options"]
        field = options["inputs"][-1]
        self.assertEqual(field["operation"], "asyncio.sleep")
        preview = self.request(
            "function_preview",
            name="echo",
            parameters={field["id"]: "message"},
            projection="text",
            result="response",
            revision=options["revision"],
        )
        self.replay(preview["source"], "assert echo('hello') == 'hello'")

    def test_bounded_pages_keep_one_iterator(self):
        stream = self.call("builtins", "iter", [[3, 4, 5]], "itertools")
        page = {"op": "take", "token": stream, "limit": 2, "label": "first"}
        self.assertFalse(self.worker.request(page)["ok"])
        first = self.request(**page, approval="once")
        self.assertEqual(first["result"]["preview"]["rows"], [["0", "3"], ["1", "4"]])
        self.request("take", token=stream, limit=1, label="last", approval="once")
        self.request("release", token=stream)
        source = self.request("source")["source"]
        self.worker.close()
        self.replay(
            source, "assert first == [3, 4] and last == [5] and list(itertools) == []"
        )

    def test_dotted_import_after_release_preserves_history(self):
        address = self.call("builtins", "str", ["https://example.test/path"], "urllib")
        self.request("release", token=address)
        self.call("urllib.parse", "urlsplit", ["https://example.test/path"], "parts")
        history = self.request("history")["history"]
        self.assertEqual(history[-1]["callable"], "urllib.parse.urlsplit")
        source = self.request("source")["source"]
        self.worker.close()
        self.replay(source, "assert parts.geturl() == urllib")

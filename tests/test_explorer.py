"""Installed explorer checks, including the isolated invocation worker."""

import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from hug._explorer import Explorer, _control, explorer_target
from hug._explorer_call import _present


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def describe(self, module):
        data = self.app.request({"action": "describe", "module": module})
        return {s["name"]: s for s in data["symbols"]}

    def run_form(self, module, symbol, values, **options):
        return self.app.request(
            dict(action="run", module=module, symbol=symbol, values=values, **options)
        )

    def test_review_before_call(self):
        with patch("hug._explorer.subprocess.run") as launch:
            self.assertIn("error", self.run_form("math", "sqrt", {"x": "4"}))
            self.describe("math")
            self.assertIn("error", self.run_form("math", "_private", {}))
            self.assertIn("error", self.run_form("math", "sqrt", {"x": 4}))
            self.assertIn(
                "error", self.run_form("math", "sqrt", {"x": "4", "another": "1"})
            )
            self.app.request({"action": "inventory"})
            self.assertIn("error", self.run_form("math", "sqrt", {"x": "4"}))
            self.describe("os")
            self.assertIn("error", self.run_form("os", "system", {}))
            launch.assert_not_called()

    def test_union_controls_keep_outer_text_distinct_from_element_types(self):
        for annotation, expected in [
            ("str | Pattern[str]", "text"),
            ("Union[float, str, tuple[int, ...]]", "text"),
            ("list[bytes | str]", "json"),
            ("Sequence[float | str]", "auto"),
            ("Iterable[bytes] | None", "auto"),
        ]:
            with self.subTest(annotation):
                self.assertEqual(
                    _control({"kind": "POSITIONAL_ONLY", "annotation": annotation}),
                    expected,
                )

    def test_incomplete_library_result_preserves_reviewed_selection(self):
        self.app.external = True
        self.app.modules = {"example": {"available": True}}
        form = {
            "kind": "method",
            "name": "Box.show",
            "reason": "",
            "variant": 0,
            "variants": [{}, {}],
            "parameters": [],
        }
        self.app.current = (
            "example",
            {"Box.show": form},
            {"origin": "file", "revision": "rev"},
        )
        with patch("hug._explorer._run", return_value={"truncated": True}) as call:
            result = self.run_form("example", "Box.show", {}, trust=True, variant=1)
        call.assert_called_once()
        self.assertIn(
            "hug adapt example.Box.show --preview --construct --overload 2",
            result["guidance"],
        )

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux address-space limit")
    def test_stdlib_worker_avoids_locale_archive_and_preserves_unicode(self):
        self.describe("base64")
        with (
            patch.dict(os.environ, LC_ALL="C.UTF-8"),
            patch("hug._explorer.subprocess.run", wraps=subprocess.run) as launch,
        ):
            reply = self.run_form("base64", "b64encode", {"s": "café"})
            self.assertEqual(os.environ["LC_ALL"], "C.UTF-8")
        self.assertEqual(reply.get("result"), "b'Y2Fmw6k='", reply)
        self.assertEqual(launch.call_args.kwargs["env"]["LC_ALL"], "C")

    def test_data_forms(self):
        for module, symbol, values, expected in [
            ("decimal", "Decimal", {"value": "0.1"}, "0.1"),
            ("re", "findall", {"pattern": "1", "string": "111"}, ["1"] * 3),
            ("urllib.parse", "quote", {"string": "2024"}, "2024"),
            ("unicodedata", "name", {"chr": "A"}, "LATIN CAPITAL LETTER A"),
            ("zlib", "crc32", {"data": "hello"}, 907060870),
            ("base64", "b64encode", {"s": "hello"}, "b'aGVsbG8='"),
            (
                "pathlib",
                "PurePath.parts",
                {"new.args": '["one","two"]'},
                ["one", "two"],
            ),
        ]:
            with self.subTest(module=module):
                self.describe(module)
                reply = self.run_form(module, symbol, values)
                self.assertEqual(reply.get("result"), expected, reply)

    def test_alternatives_and_limits(self):
        forms = self.describe("itertools")
        reply = self.run_form("itertools", "count", {})
        self.assertTrue(reply["truncated"])
        self.assertEqual(reply["result"], list(range(50)))
        index = next(
            i
            for i, v in enumerate(forms["repeat"]["variants"])
            if any(p["name"] == "times" for p in v["parameters"])
        )
        for bad in (True, -1, 999):
            self.assertIn(
                "error", self.run_form("itertools", "repeat", {}, variant=bad)
            )
        reply = self.run_form(
            "itertools", "repeat", {"object": "hi", "times": "2"}, variant=index
        )
        self.assertEqual(reply.get("result"), ["hi", "hi"], reply)
        self.describe("collections")
        self.assertEqual(
            self.run_form("collections", "Counter", {}, variant=0)["result"], {}
        )

    def test_missing_input_then_recover(self):
        self.describe("math")
        self.assertIn("required", self.run_form("math", "sqrt", {"x": ""})["error"])
        self.assertEqual(self.run_form("math", "sqrt", {"x": "81"})["result"], 9)
        fields = self.describe("json")["loads"]["parameters"]
        self.assertFalse({"cls", "object_hook"} & {p["name"] for p in fields})
        self.assertIn("error", self.run_form("json", "loads", {"s": "1", "cls": "str"}))

    def test_lossy_keys_mark_truncation(self):
        response = _present({"a" * 300: 1, "a" * 301: 2})
        self.assertTrue(response["truncated"])
        self.assertEqual(list(response["result"].values()), [1])

    def test_slow_local_index_does_not_fall_back_to_stdlib(self):
        with (
            patch(
                "hug._explorer.subprocess.run",
                side_effect=subprocess.TimeoutExpired("hug", 15),
            ),
            self.assertRaisesRegex(ValueError, "timed out"),
        ):
            explorer_target(["calendar"])

    def test_declaration_backed_receivers(self):
        for module, name, values, result in [
            (
                "string",
                "Formatter.parse",
                {"format_string": "Hello {who}"},
                [["Hello ", "who", "", None]],
            ),
            ("encodings.rot_13", "Codec.encode", {"input": "abc"}, ["nop", 3]),
            (
                "calendar",
                "TextCalendar.formatday",
                {"day": "1", "weekday": "1", "width": "2"},
                " 1",
            ),
        ]:
            self.describe(module)
            reply = self.run_form(module, name, values)
            self.assertEqual(reply.get("result"), result, reply)

    def test_bounded_buffers_and_opaque_objects(self):
        import array

        self.assertEqual(_present(array.array("i", [1, 2]))["result"], [1, 2])
        self.assertTrue(_present(array.array("i", range(500)))["truncated"])
        self.assertEqual(_present(b"abc")["bytes"]["utf8"], "abc")
        self.assertEqual(_present(b"\xff")["bytes"]["hex"], "ff")
        self.assertNotIn("0x", _present(object())["display"])

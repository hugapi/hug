"""Keyboard interactions with the selected local object worker."""

import threading
import unittest
from unittest.mock import Mock, patch

from hug._tui_objects import Objects


class TerminalWorkspace(unittest.TestCase):
    def setUp(self):
        self.s = Mock(rows=[])
        self.worker = Mock()
        self.view = Objects(self.worker)
        self.view.symbol = {"name": "probe", "signature": "()"}
        self.view.module = "sample"
        self.view.base = {"revision": "selected"}
        self.view.prepare()
        self.view.result = {"token": "opaque", "label": "selected", "type": "Sample"}
        self.view.objects = [self.view.result]

    def test_expiry_is_structured_and_drops_the_method_and_approval(self):
        self.view.grants.add(("opaque", "resize"))
        self.view.prepare("resize")
        self.worker.request.return_value = {
            "ok": False,
            "expired": True,
            "objects": [],
            "error": "Export earlier Python before resetting.",
        }
        self.assertIsNone(self.view.request(self.s, "history"))
        self.assertFalse(self.view.objects)
        self.assertFalse(self.view.grants)
        self.assertIsNone(self.view.result)
        self.assertIsNone(self.view.method)
        self.worker.request.assert_called_once_with({"op": "history"})

    def test_stop_discards_all_approvals_and_objects_without_replay(self):
        stopped = threading.Event()

        def request(message):
            if message["op"] == "stop":
                stopped.set()
                return {"ok": True, "objects": []}
            self.assertTrue(stopped.wait(3))
            return {"ok": False, "error": "interrupted"}

        self.worker.request.side_effect = request
        self.s.window.get_wch.return_value = "\x1b"
        self.view.grants.add(("sample", "probe"))
        self.view.run(self.s)
        self.assertEqual(
            [c.args[0]["op"] for c in self.worker.request.call_args_list],
            ["call", "stop"],
        )
        self.assertEqual(self.view.objects, [])
        self.assertFalse(self.view.grants)
        self.assertIsNone(self.view.result)
        self.assertIn("Stopped", self.s.message)

    def test_take_and_decode_are_deliberate(self):
        self.s.ask.return_value = "51"
        self.view.convert(self.s, "iterator")
        self.s.ask.return_value = "3"
        self.s.confirm.return_value = False
        self.view.convert(self.s, "iterator")
        self.s.choose.return_value = 1
        self.view.convert(self.s, "bytes")
        self.worker.request.assert_not_called()
        self.s.confirm.return_value = True
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.view.convert(self.s, "iterator")
        self.worker.request.assert_called_with(
            {"op": "take", "token": "opaque", "limit": 3, "approval": "once"}
        )
        self.view.convert(self.s, "bytes")
        self.worker.request.assert_called_with(
            {"op": "decode", "token": "opaque", "encoding": "ascii", "approval": "once"}
        )

    def test_parameter_editing_and_named_references_hide_tokens(self):
        self.view.description = {
            "signature": "(size, *, image)",
            "revision": "reviewed",
            "requires_once": True,
            "parameters": [
                {
                    "name": "size",
                    "kind": "POSITIONAL_ONLY",
                    "required": True,
                    "control": "integer",
                },
                {
                    "name": "image",
                    "kind": "KEYWORD_ONLY",
                    "required": True,
                    "control": "auto",
                },
            ],
        }
        self.s.choose.side_effect = [0, 1, 0]
        self.s.ask.return_value = "4"
        self.view.field(self.s)
        self.view.field(self.s, True)
        self.assertEqual(self.view.draft, {"size": "4", "image": {"$ref": "selected"}})
        self.assertNotIn("opaque", str(self.s.mock_calls))
        self.s.confirm.return_value = False
        self.view.run(self.s)
        self.worker.request.assert_not_called()
        self.s.confirm.return_value = True
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.view.run(self.s)
        self.s.confirm_library.assert_not_called()
        self.worker.request.assert_called_once_with(
            {
                "op": "call",
                "module": "sample",
                "name": "probe",
                "revision": "reviewed",
                "args": [4],
                "kwargs": {"image": {"$ref": "opaque"}},
                "approval": "once",
            }
        )

    def test_nested_reference_must_use_a_live_label(self):
        self.view.args = [[{"image": {"$ref": "selected"}}]]
        self.assertEqual(self.view.inputs()[0], [[{"image": {"$ref": "opaque"}}]])
        self.view.objects = []
        self.view.run(self.s)
        self.worker.request.assert_not_called()
        self.assertIn("live object label", self.s.message)

    def test_wrong_field_type_preserves_draft(self):
        self.view.description = {
            "parameters": [
                {
                    "name": "year",
                    "kind": "POSITIONAL_ONLY",
                    "required": True,
                    "control": "integer",
                }
            ]
        }
        self.view.draft = {"year": "not a year"}
        self.view.run(self.s)
        self.assertIn("year", self.s.message)
        self.assertEqual(self.view.draft, {"year": "not a year"})
        self.worker.request.assert_not_called()

    def test_switch_preserves_workspace_and_clears_one_shot_authority(self):
        from hug._explorer import Explorer
        from hug._tui_explorer import Library

        app = Library(Explorer("datetime.date"))
        app.objects = self.view
        app.approvals.add(("sample", "probe", "origin", "revision"))
        app.values = {"year": "2025"}
        self.s.choose.return_value = 2
        self.s.ask.return_value = "math.sqrt"
        self.s.confirm.return_value = False
        app.launcher(self.s)
        self.assertEqual(app.title, "datetime.date")
        self.s.confirm.return_value = True
        app.launcher(self.s)
        self.assertEqual(app.title, "math.sqrt")
        self.assertFalse(app.approvals)
        self.assertIs(app.objects, self.view)
        self.assertTrue(app.explorer.local_results)
        self.worker.request.assert_not_called()

    def test_reuse_hint_only_appears_where_w_opens_objects(self):
        from hug._explorer import Explorer
        from hug._tui_explorer import Library

        app = Library(Explorer())
        app.objects = self.view
        self.s.cols = 38
        for name, enabled in [
            ("math.sqrt", True),
            ("os.system", False),
            ("math", False),
        ]:
            self.s.choose.return_value = 2
            self.s.ask.return_value = name
            self.s.shortcut.reset_mock()
            app.launcher(self.s)
            app.render(self.s)
            keys = [c.args[0] for c in self.s.shortcut.call_args_list]
            self.assertEqual("w" in keys, enabled)
            self.assertEqual("[w] Objects" in self.s.message, enabled)
        app.key(self.s, "w")
        self.assertEqual(app.query, "w")
        self.worker.request.assert_not_called()

    def test_table_search_survives_paging_and_reset(self):
        self.view.result["preview"] = {"columns": ["name", "age"]}
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.s.choose.return_value = 0
        self.s.ask.return_value = "lime"
        self.view.table_options(self.s)
        self.view.page(self.s, 20)
        self.worker.request.assert_called_with(
            {"op": "inspect", "token": "opaque", "offset": 20, "query": "lime"}
        )
        self.s.choose.return_value = 4
        self.view.table_options(self.s)
        self.assertEqual(self.view.table, {})

    def test_variant_revision_only_for_typed_arguments(self):
        param = {
            "name": "x",
            "kind": "POSITIONAL_ONLY",
            "required": True,
            "control": "integer",
        }
        self.view.description = {
            "revision": "raw",
            "variants": [
                {"signature": "(x)", "revision": "typed", "parameters": [param]}
            ],
        }
        self.s.choose.return_value = 0
        self.view.change_signature(self.s)
        self.view.draft = {"x": "2"}
        self.s.confirm_library.return_value = "once"
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.view.run(self.s)
        self.assertEqual(self.worker.request.call_args.args[0]["revision"], "typed")
        self.view.draft.clear()
        self.view.args = [2]
        self.view.run(self.s)
        self.assertEqual(self.worker.request.call_args.args[0]["revision"], "raw")

    def test_open_keeps_selected_overload_and_checks_empty_inputs(self):
        params = [
            {"name": key, "kind": "POSITIONAL_ONLY", "required": True, "control": kind}
            for key, kind in (("x", "text"), ("base", "integer"))
        ]
        description = {
            "revision": "whole",
            "variant": 0,
            "variants": [
                {"signature": "(x=0)", "revision": "first", "parameters": []},
                {"signature": "(x, base)", "revision": "second", "parameters": params},
            ],
        }
        self.worker.request.return_value = {
            "ok": True,
            "description": description,
            "objects": [],
        }
        symbol = {"name": "int", "signature": "(x, base)", "variant": 1}
        with patch("hug.tui.Screen"):
            self.view.open(self.s, "builtins", symbol, {"x": "ff"})
        self.assertEqual(self.view.draft, {"x": "ff"})
        self.view.run(self.s)
        self.assertIn("base", self.s.message)
        self.view.draft.clear()
        self.view.run(self.s)
        self.assertIn("x is required", self.s.message)
        self.s.confirm_library.assert_not_called()
        self.view.draft.update(x="ff", base="16")
        self.s.confirm_library.return_value = "once"
        self.worker.request.return_value = {"ok": True, "objects": []}
        self.view.run(self.s)
        message = self.worker.request.call_args.args[0]
        self.assertEqual(message["args"], ["ff", 16])
        self.assertEqual(message["revision"], "second")
        self.s.ask.return_value = "[]"
        self.s.confirm.return_value = True
        self.view.edit(self.s, "args")
        self.view.run(self.s)
        self.assertEqual(self.worker.request.call_args.args[0]["revision"], "whole")

    def test_changed_overload_does_not_reinterpret_library_draft(self):
        self.worker.request.return_value = {
            "ok": True,
            "objects": [],
            "description": {"revision": "new", "variants": [{"signature": "(other)"}]},
        }
        with patch("hug.tui.Screen") as screen:
            self.view.open(
                self.s,
                "sample",
                {"name": "probe", "variant": 0, "signature": "(x)"},
                {"x": "3"},
            )
            screen.assert_not_called()
        self.assertIn("signature", str(self.s.dialog.call_args))
        self.assertFalse(self.view.draft)

    def test_attribute_uses_independent_revision_and_preserves_method(self):
        self.view.prepare("resize")
        self.view.description = {"revision": "method"}
        self.s.ask.return_value = "size"
        self.worker.request.side_effect = [
            {
                "ok": True,
                "description": {"revision": "attribute"},
                "objects": self.view.objects,
            },
            {"ok": False, "error": "Source changed."},
        ]
        self.view.read_attribute(self.s)
        describe, read = [c.args[0] for c in self.worker.request.call_args_list]
        self.assertEqual(
            describe, {"op": "describe", "module": "builtins", "name": "getattr"}
        )
        self.assertEqual(read["revision"], "attribute")
        self.assertEqual(read["approval"], "once")
        self.assertEqual(self.view.description["revision"], "method")
        self.assertEqual(self.view.method, "resize")

    def test_no_unreviewed_fallback_on_unsupported_description(self):
        self.worker.request.return_value = {
            "ok": False,
            "error": "Choose a supported workspace action.",
        }
        with patch("hug.tui.Screen") as screen:
            self.view.open(self.s, "sample", self.view.symbol)
            screen.assert_not_called()
        self.s.dialog.assert_called_once()

    def test_typed_dict_literal_checked_but_binding_is_a_child_reference(self):
        self.view.description = {
            "revision": "reviewed",
            "parameters": [
                {
                    "name": "stock",
                    "kind": "POSITIONAL_OR_KEYWORD",
                    "required": True,
                    "control": "json",
                    "typed_dict": {"quantity": {"type": "int", "required": True}},
                }
            ],
        }
        self.view.draft = {"stock": "{}"}
        self.view.run(self.s)
        self.assertIn("Missing required key quantity", self.s.message)
        self.s.confirm_library.assert_not_called()
        self.s.choose.side_effect = [0, 0, None]
        self.view.field(self.s, True)
        self.view.field(self.s)
        self.assertIn("stock ← selected", str(self.s.choose.call_args))
        self.assertNotIn("$ref", str(self.s.choose.call_args))
        self.assertEqual(self.view.inputs(), ([{"$ref": "opaque"}], {}))
        self.assertIn("typed_dict", self.view.parameters()[0])
        self.view.draft = {"stock": '{"quantity":"three"}'}
        self.view.run(self.s)
        self.assertIn("Expected int", self.s.message)
        self.worker.request.assert_not_called()

    def test_stale_method_keeps_inspection_and_requires_fresh_selection(self):
        self.view.prepare("scale")
        self.view.result.update(preview={"text": "first"}, members=["scale"])
        self.view.description = {"revision": "method"}
        self.view.grants.add(("opaque", "scale"))
        self.worker.request.side_effect = [
            {"ok": False, "error": "Source changed. Reset the worker."},
            {"ok": True, "objects": []},
            {"ok": True, "objects": [], "description": {"revision": "fresh"}},
            {"ok": True, "objects": []},
        ]
        self.view.run(self.s)
        self.assertFalse(self.view.grants)
        self.view.render(self.s)
        keys = {c.args[0] for c in self.s.shortcut.call_args_list}
        self.assertEqual(keys, {"x", "i", "d", "h"})
        self.s.confirm.return_value = False
        self.view.clear(self.s, "reset")
        self.worker.request.assert_called_once_with(
            {
                "op": "invoke",
                "name": "scale",
                "token": "opaque",
                "revision": "method",
                "args": [],
                "kwargs": {},
            }
        )
        self.s.confirm.return_value = True
        self.view.clear(self.s, "reset")
        self.assertIsNone(self.view.result)
        self.assertEqual(self.view.base, {"revision": "fresh"})
        self.s.confirm_library.return_value = "once"
        self.view.run(self.s)
        messages = [c.args[0] for c in self.worker.request.call_args_list]
        self.assertEqual(
            [m["op"] for m in messages], ["invoke", "reset", "describe", "call"]
        )
        self.assertEqual(messages[-1]["revision"], "fresh")
        self.assertEqual(messages[-1]["approval"], "once")

    def test_stale_description_still_opens_reset_and_inspection(self):
        self.worker.request.return_value = {
            "ok": False,
            "error": "Source changed. Reset the worker.",
        }
        with patch("hug.tui.Screen") as screen:
            self.view.open(self.s, "sample", self.view.symbol, {"x": "1"})
            screen.return_value.loop.assert_called_once_with(self.view)
        self.assertTrue(self.view.stale)
        self.assertFalse(self.view.draft)
        self.assertEqual(len(self.view.objects), 1)

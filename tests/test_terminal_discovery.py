"""Type-to-filter in a package should prefer the child being named."""

import unittest
from unittest.mock import Mock

from hug._tui_explorer import Library


class TerminalDiscovery(unittest.TestCase):
    def test_child_name_and_qualified_name_select_the_same_module(self):
        explorer = Mock()
        modules = [
            {"name": name, "kind": "source", "available": True, "reason": ""}
            for name in ("art", "art.AddImage", "art.ImageOps", "art.Image")
        ]
        explorer.request.side_effect = lambda request: (
            {"module": "art", "symbol": "", "modules": modules}
            if request["action"] == "inventory"
            else {"name": request["module"], "origin": "art", "symbols": []}
        )
        view = Library(explorer)
        for query, expected in (
            ("iMaGe", "art.Image"),
            ("art.Image", "art.Image"),
            ("ima", "art.ImageOps"),
            ("ddim", "art.AddImage"),
        ):
            with self.subTest(query=query):
                screen = Mock(index=0, top=0, rows=[])
                view.key(screen, "\x15")
                for key in query:
                    view.key(screen, key)
                view.render(screen)
                _, choose, _, item, is_module = next(
                    call.args
                    for call in screen.button.call_args_list
                    if call.args[1] == view.choose
                )
                self.assertEqual(item["name"], expected)
                choose(screen, item, is_module)
                self.assertEqual(view.title, expected)
                view.back(screen)
                self.assertEqual((view.title, view.query), ("art", query))

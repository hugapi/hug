"""Read small local HTML fragments as inert text without running formatters."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

from hug._explorer_call import _present
from hug._local_result import local_result


@unittest.skipUnless(find_spec("bs4"), "requires Beautiful Soup")
class MarkupPreview(unittest.TestCase):
    def parse(self, source):
        from bs4 import BeautifulSoup

        return BeautifulSoup(source, "html.parser")

    def test_mixed_content_and_entities_without_formatters(self):
        from bs4.element import Tag

        source = (
            "<section><h2>Tea &amp; coffee</h2><p>A <em>small</em> cup</p></section>"
        )
        doc = self.parse(source)
        with patch.object(Tag, "decode", side_effect=AssertionError):
            for value in (doc, doc.contents[0]):
                reply = local_result(value)
                self.assertFalse(reply["truncated"])
                self.assertEqual(reply["result"], source)
                self.assertEqual(reply["display"], source)
                self.assertTrue(_present(value)["truncated"])

    def test_decline_partial_or_sensitive_documents(self):
        for html in [
            '<a href="PRIVATE">home</a>',
            '<p title="PRIVATE">label</p>',
            "<script>PRIVATE</script>",
            "<!--PRIVATE-->",
            "<p>" * 20 + "PRIVATE" + "</p>" * 20,
            "<p>PRIVATE</p>" * 200,
            "PRIVATE" * 2000,
        ]:
            with self.subTest(prefix=html[:15]):
                reply = local_result(self.parse(html))
                self.assertTrue(reply["truncated"])
                self.assertNotIn("PRIVATE", reply["display"])

    def test_decline_cycles_and_user_owned_nodes(self):
        class Custom:
            def __str__(self):
                raise AssertionError

            def __getattribute__(self, name):
                raise AssertionError

        doc = self.parse("<div></div>")
        for child in (doc.contents[0], Custom()):
            doc.contents[0].contents[:] = [child]
            self.assertTrue(local_result(doc)["truncated"])

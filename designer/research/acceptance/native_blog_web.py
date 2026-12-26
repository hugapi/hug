"""Browser half of native_blog.py. Use the same stories and checks as test_blog."""

import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_blog as blog


class Browser(blog.OrchardJournal):
    def setUp(self):
        # The Qt parent owns the temporary directory and starts the matching CLI.
        self.root = Path.cwd()
        self.source = self.root / "app.py"
        self.url = urlsplit(sys.stdin.read())
        if (
            self.url.scheme != "http"
            or self.url.hostname != "127.0.0.1"
            or not self.url.port
        ):
            raise ValueError("Expected the isolated editor's loopback URL.")

    def revise_in_browser(self):
        self.files(blog.EDITION)
        with self.browser.new_page() as page:
            self.open_page(self.url, page, "archive")
            expect(self.frame.locator("nav span")).to_have_text(
                [label for label, _ in blog.MENU]
            )
            self.revise()
        self.files(blog.CREDITED)

    def reopen(self):
        self.files(blog.REDESIGN)
        with self.browser.new_page() as page:
            self.open_page(self.url, page, "archive")
            expect(self.frame.locator("nav span")).to_have_text(
                ["Journal", "Earlier notes", "About"]
            )
            expect(self.frame.get_by_text(blog.BYLINE, exact=True)).to_have_count(2)
            expect(self.frame.get_by_text(blog.REVISION, exact=True)).to_be_visible()
            expect(self.frame.get_by_text(blog.SECOND[0], exact=True)).to_be_visible()
        self.files(blog.REDESIGN)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "fixtures":
        print(
            json.dumps(
                {
                    "states": {
                        name: getattr(blog, name).decode()
                        for name in (
                            "ATTACHED",
                            "EARLY",
                            "LATE",
                            "EDITION",
                            "CREDITED",
                            "REDESIGN",
                        )
                    },
                    "entries": [blog.FIRST, blog.SECOND],
                    "menu": blog.MENU,
                    "credit": blog.BYLINE,
                    "revision": blog.REVISION,
                }
            )
        )
    elif mode in ("revise_in_browser", "reopen"):
        suite = unittest.TestSuite([Browser(mode)])
        sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())
    else:
        raise SystemExit("Run native_blog.py instead.")

"""Create new pages through the installed editor, then run verified files with Hug alone."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from html import unescape
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import EXAMPLES, HUG, SUFFIX, TRIPWIRE, api, request, server

SHIPPING = (EXAMPLES / "shipping/file.py").read_bytes()
EXPRESS = (EXAMPLES / "express/file.py").read_bytes()
BOARD_SOURCE = (EXAMPLES / "board/board.py").read_bytes()
POSTS = BOARD_SOURCE.partition(b"@hug.page(")[0].rstrip() + b"\n"


QUOTE = {
    "kind": "create_page",
    "path": "app.py",
    "name": "shipping_page",
    "route": "/shipping",
    "root": {
        "kind": "column",
        "children": [
            {"kind": "heading", "text": "Shipping", "level": 1},
            {
                "kind": "form",
                "target": {"path": "shipping.py", "name": "calculate_shipping"},
                "binding": "quote",
                "button": "Get quote",
                "clear_on_success": [],
            },
        ],
    },
}
BOARD = {
    "kind": "create_page",
    "path": "app.py",
    "name": "home",
    "route": "/",
    "root": {
        "kind": "column",
        "children": [
            {"kind": "heading", "text": "Post board", "level": 1},
            {
                "kind": "form",
                "target": {"path": "posts.py", "name": "create_post"},
                "binding": "composer",
                "button": "Share",
                "clear_on_success": ["text"],
                "focus_on_success": "text",
            },
            {
                "kind": "table",
                "target": {"path": "posts.py", "name": "recent_posts"},
                "columns": ["created", "text"],
                "page_size": 2,
                "refresh_on": "composer",
                "refresh_every": 30,
            },
        ],
    },
}

QUOTE_PAGE = b"""import hug
from shipping import calculate_shipping


@hug.page("/shipping")
def shipping_page():
    quote = hug.form(calculate_shipping, button="Get quote")
    return hug.column(
        hug.heading("Shipping"),
        quote,
    )
"""
BOARD_PAGE = b"""import hug
from posts import create_post, recent_posts


@hug.page("/")
def home():
    composer = hug.form(
        create_post,
        button="Share",
        clear_on_success=["text"],
        focus_on_success="text",
    )
    return hug.column(
        hug.heading("Post board"),
        composer,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=2,
            refresh_on=composer.success,
            refresh_every=30,
        ),
    )
"""


def body(html):
    return re.sub(r'name="_hug_csrf" value="[^"]+"', "", html)


def form(url, route):
    html, cookie = request(url, route)
    token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
    key = re.search(r'name="_hug_form" value="([^"]+)"', html)[1]
    headers = {
        "Cookie": cookie.split(";", 1)[0],
        "Content-Type": "application/x-www-form-urlencoded",
    }
    return body(html), {"_hug_csrf": token, "_hug_form": key}, headers


class Creation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        subprocess.run(
            [
                cls.worker,
                "-IB",
                "-c",
                "import hug, importlib.util; assert importlib.util.find_spec('hug_designer') is None",
            ],
            check=True,
            timeout=10,
        )
        if HUG.read_bytes() != cls.hug.read_bytes():
            raise RuntimeError("Install the same Hug wheel in both environments.")

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Create page "))
        )
        self.shipping = self.root / "shipping.py"
        self.posts = self.root / "posts.py"
        self.app = self.root / "app.py"

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def create(self, intent, expected):
        before = self.files()
        with self.editor() as url:
            preview = api(url, "create", intent=intent, mode="preview")
            self.assertNotIn("<form", preview["html"])
            self.assertNotIn("<script", preview["html"])
            self.assertEqual(preview["page"]["route"], intent["route"])
            self.assertEqual(self.files(), before)
            review = api(url, "create", intent=intent, mode="review")
            self.assertEqual(preview["html"], review["html"])
            self.assertEqual(review, api(url, "create", intent=intent, mode="review"))
            added = [
                line[1:]
                for line in review["diff"].splitlines()
                if line.startswith("+") and not line.startswith("+++")
            ]
            self.assertEqual(added, expected.decode().splitlines())
            disclosures = "\n".join(review["review"])
            for word in (
                "No access provider",
                "Running imports",
                "public inputs",
                f"GET and POST {intent['route']}",
            ):
                self.assertIn(word, disclosures)
            if intent == BOARD:
                self.assertNotIn("_email", json.dumps(review))
                self.assertIn("recent_posts", disclosures)
                self.assertIn('["created", "text"]', disclosures)
                self.assertIn("30 seconds", disclosures)
            commit = {"mode": "save", "digest": review["digest"], "intent": intent}
            api(url, "create", **commit, acknowledged=False, status=409)
            self.assertEqual(self.files(), before)
            result = api(url, "create", **commit, acknowledged=True)
            self.assertEqual(self.files(), before | {"app.py": expected})
            opened = api(url, "open", target=result["target"])
            self.assertEqual(opened["page"], review["page"])
            self.assertEqual(opened["html"], preview["html"])
            self.assertFalse(api(url, "runstatus")["running"])
            api(url, "create", **commit, acknowledged=True, status=409)
        self.assertEqual(self.files(), before | {"app.py": expected})

    def run_app(self, source, page):
        # No arbitrary generated or edited application can reach this trusted launch.
        name = "posts.py" if page == BOARD_PAGE else "shipping.py"
        self.assertEqual(self.files(), {name: source, "app.py": page})
        return server(self.root, self.hug, "dev", "app.py", python=self.worker)

    def test_quote_then_hand_added_express(self):
        self.shipping.write_bytes(SHIPPING)
        self.create(QUOTE, QUOTE_PAGE)
        with self.run_app(SHIPPING, QUOTE_PAGE) as url:
            for extras, amount in (({}, "12.5"), ({"international": "true"}, "45.0")):
                self.quote(url, extras, amount)
        self.shipping.write_bytes(EXPRESS)
        with self.editor() as url:
            targets = api(url, "project")["targets"]
            index = next(
                i for i, t in enumerate(targets) if t["name"] == "shipping_page"
            )
            self.shipping.write_bytes(EXPRESS.replace(b"weight: float", b"weight: ???"))
            blocked = api(url, "open", target=index)
            self.assertTrue(blocked["readonly"])
            self.assertEqual(blocked["page"]["root"]["kind"], "opaque")
            self.assertEqual(self.app.read_bytes(), QUOTE_PAGE)
            self.shipping.write_bytes(EXPRESS)
            layout = api(url, "open", target=index)["page"]
            self.assertEqual(
                layout["root"]["children"][1]["fields"],
                ["weight", "international", "speed"],
            )
        with self.run_app(EXPRESS, QUOTE_PAGE) as url:
            self.quote(url, {"international": "true", "speed": "express"}, "53.0")

    def quote(self, url, extras, amount):
        page, fields, headers = form(url, "/shipping")
        self.assertIn(">Get quote</button>", page)
        values = fields | {"weight": "10"} | extras
        request(url, "/shipping", urlencode(values), headers, 303)
        result = body(request(url, "/shipping", headers=headers)[0])
        self.assertIn(f"<pre>{amount}</pre>", result)

    def test_board_from_functions_persists_and_projects_public_rows(self):
        self.posts.write_bytes(POSTS)
        self.create(BOARD, BOARD_PAGE)
        with self.run_app(POSTS, BOARD_PAGE) as url:
            page, fields, headers = form(url, "/")
            _, _, reader = form(url, "/")
            self.assertIn('data-refresh-on="create_post"', page)
            self.assertIn('data-seconds="30"', page)
            email = "sender@example.org"
            invalid = urlencode(fields | {"email": "bad", "text": " "})
            request(url, "/", invalid, {"Content-Type": headers["Content-Type"]}, 403)
            failed = body(request(url, "/", invalid, headers, 400)[0])
            self.assertIn("email address", failed)
            self.assertIn("whitespace", failed)
            self.assertFalse((self.root / "board.sqlite3").exists())
            for index in range(3):
                message = urlencode(fields | {"email": email, "text": f"Note {index}"})
                request(url, "/", message, headers, 303)
            saved = body(request(url, headers=headers)[0])
            self.assertIn(f'value="{email}"', saved)
            self.assertRegex(
                saved, r'<input(?=[^>]*name="text" autofocus)(?=[^>]*value="")'
            )
            self.assertNotIn('aria-invalid="true"', saved)
            fragment = request(url, headers=reader | {"X-Hug-Table": "recent_posts"})[0]
            self.assertNotIn(email, fragment)
            self.assertIn("Note 2", fragment)
            self.assertNotIn("Note 0", fragment)
            href = re.search(r'data-page="older" href="([^"]+)"', fragment)[1]
            older = body(request(url, unescape(href), headers=reader)[0])
            self.assertIn("Note 0", older)
            self.assertNotIn(email, older)
        self.assertEqual(self.app.read_bytes(), BOARD_PAGE)
        self.assertEqual(self.posts.read_bytes(), POSTS)
        with server(self.root, self.hug, "dev", "app.py", python=self.worker) as url:
            public = body(request(url)[0])
            self.assertIn("Note 2", public)
            self.assertNotIn(email, public)

    def test_creating_from_guarded_source_does_not_import(self):
        self.shipping.write_bytes(b'open("imported","w").close()\n' + SHIPPING)
        self.create(QUOTE, QUOTE_PAGE)

    def test_review_conflicts_leave_the_project_alone(self):
        self.shipping.write_bytes(SHIPPING)
        with self.editor() as url:
            digest = api(url, "create", intent=QUOTE, mode="review")["digest"]

            def refused(intent):
                before = self.files()
                api(
                    url,
                    "create",
                    intent=intent,
                    mode="save",
                    digest=digest,
                    acknowledged=True,
                    status=409,
                )
                self.assertEqual(self.files(), before)

            refused(dict(QUOTE, route="/changed"))
            self.shipping.write_bytes(SHIPPING + b"\n# External change\n")
            refused(QUOTE)
            self.shipping.write_bytes(SHIPPING)
            companion = self.shipping.with_suffix(".hug.toml")
            companion.write_bytes(b'[calculate_shipping]\nbutton = "Updated"\n')
            refused(QUOTE)
            companion.unlink()
            self.app.write_text("# Another editor was here.\n", encoding="utf-8")
            refused(QUOTE)

    def test_reviewed_undo_redo_and_intervening_manual_edit(self):
        self.shipping.write_bytes(SHIPPING)
        with self.editor() as url:
            review = api(url, "create", mode="review", intent=QUOTE)
            saved = api(
                url,
                "create",
                mode="save",
                intent=QUOTE,
                digest=review["digest"],
                acknowledged=True,
            )
            target = saved["target"]
            for removing in (True, False):
                pending = api(url, "history", target=target)
                self.assertEqual(pending["removing"], removing)
                self.assertIn("app.py", pending["diff"])
                self.assertEqual(self.app.exists(), removing)
                change = api(url, "history", target=target, digest=pending["digest"])
                self.assertEqual(change["removed"], removing)
                self.assertEqual(self.shipping.read_bytes(), SHIPPING)
                if removing:
                    self.assertFalse(self.app.exists())
                    api(url, "open", target=target, status=409)
                else:
                    self.assertEqual(self.app.read_bytes(), QUOTE_PAGE)
                    self.assertEqual(
                        api(url, "open", target=target)["page"], review["page"]
                    )
            undo = api(url, "history", target=target)
            newer = QUOTE_PAGE + b"\n# Preserve my note.\n"
            self.app.write_bytes(newer)
            api(url, "history", target=target, digest=undo["digest"], status=409)
            self.assertEqual(self.app.read_bytes(), newer)

    def test_private_inputs_columns_and_unknown_connections(self):
        self.shipping.write_bytes(TRIPWIRE)
        self.posts.write_bytes(POSTS)
        before = self.files()
        with self.editor() as url:
            self.assertNotIn("canary", json.dumps(api(url, "project")))
            denied = api(url, "create", intent=QUOTE, mode="review", status=409)
            self.assertNotIn("canary", denied)
            for invalid in ({"columns": ["_email", "text"]}, {"refresh_on": "absent"}):
                intent = deepcopy(BOARD)
                intent["root"]["children"][2].update(invalid)
                api(url, "create", intent=intent, mode="review", status=409)
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()

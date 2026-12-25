"""Review a personal site's menu, then follow the saved links with Hug alone."""

import difflib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER
from test_layout_runtime import changed_lines
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

APP = b'''"""Field prints by Nora Vale. A fictional portfolio."""
from pathlib import Path

import hug
from auth import identify


# Reuse the calendar on the front page and in the class listing.
def events():
    Path("calendar-read").touch()
    return [{"date": "12 March", "event": "Sketch the estuary"}]


def proofs(*, _actor: str):
    Path("proof-read").touch()
    return [{"proof": "First impression for " + _actor}]


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Nora Vale"),
        hug.text("Field prints"),
        hug.heading("Next workshop", level=2),
        hug.table(events, columns=["date", "event"], page_size=1),
    )


@hug.page("/calendar")
def calendar():
    return hug.column(
        hug.heading("Printmaking workshops"),
        hug.text("Bring a sketchbook. Ink and paper are provided."),
        hug.table(events, columns=["date", "event"], page_size=12),
    )


@hug.page("/studio", provide={"_actor": identify})
def studio(*, _actor):
    return hug.column(
        hug.heading("Review your proofs"),
        hug.table(proofs, columns=["proof"], page_size=5),
    )


def colophon():
    return hug.column(
        hug.heading("At the press", level=2),
        hug.text("Hand printed on recycled cotton paper."),
    )


@hug.page("/marsh")
def marsh():
    return hug.column(hug.heading("Marsh at dusk"), colophon())


@hug.page("/pier")
def pier():
    return hug.column(hug.heading("Pier at dawn"), colophon())


@hug.get("/edition")
def edition():
    return {"prints": 12}
'''.replace(b"\n", b"\r\n")
SITE = {
    "navigation": [
        ["Portfolio", "/"],
        ["Shows & classes", "/calendar"],
        ["Studio", "/studio"],
    ],
    "accent": "#245c90",
    "font": "serif-headings",
    "spacing": "comfortable",
}
DECLARATION = b"""hug.site(
    navigation=[
        ("Portfolio", "/"),
        ("Shows & classes", "/calendar"),
        ("Studio", "/studio"),
    ],
    accent="#245c90",
    font="serif-headings",
    spacing="comfortable",
)
""".replace(b"\n", b"\r\n")
IMPORT = b"from auth import identify\r\n"
STYLED = APP.replace(IMPORT, IMPORT + DECLARATION)
ROUTES = [
    {"name": "home", "route": "/", "guarded": False},
    {"name": "calendar", "route": "/calendar", "guarded": False},
    {"name": "studio", "route": "/studio", "guarded": True},
]


class SiteRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Print studio "))
        )
        self.app = self.root / "app.py"
        self.auth = self.root / "auth.py"
        self.app.write_bytes(APP)
        self.auth.write_bytes(AUTH)

    def editor(self, selection="."):
        return server(
            self.root, HUG, "design", selection, "--no-open", python=sys.executable
        )

    def check(self, source, auth=AUTH):
        actual = {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }
        self.assertEqual(actual, {"app.py": source, "auth.py": auth})

    def select(self, url, page="home"):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == page]
        opened = api(url, "open", target=target)
        return opened, {"target": target, "revision": opened["revision"]}

    def review(self, url, selection, site, expected):
        before = self.app.read_bytes()
        draft = dict(selection, operation={"kind": "site", "site": site})
        preview = api(url, "manage", mode="preview", **draft)
        review = api(url, "manage", mode="review", **draft)
        self.assertEqual(preview["html"], review["html"])
        self.assertEqual(review["site"], site)
        for absent in (
            "<a ",
            "<script",
            "<form",
            "canary",
            "Sketch the estuary",
            "First impression",
        ):
            self.assertNotIn(absent, json.dumps(review))
        self.assertIn("No permissions change", "\n".join(review["review"]))
        if site and ["Studio", "/studio"] in site["navigation"]:
            self.assertIn(
                "/studio is visible to all visitors", "\n".join(review["review"])
            )
        diff = "\n".join(
            difflib.unified_diff(
                before.decode().splitlines(), expected.decode().splitlines(), n=0
            )
        )
        self.assertEqual(changed_lines(review["diff"]), changed_lines(diff))
        save = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", acknowledged=False, status=409, **save)
        self.check(before)
        return save, review["html"]

    def apply(self, url, selection, site, expected):
        save, html = self.review(url, selection, site, expected)
        saved = api(url, "manage", acknowledged=True, **save)
        self.assertEqual(saved["target"], selection["target"])
        self.check(expected)
        opened = api(url, "open", target=saved["target"])
        self.assertEqual(opened.get("site"), site)
        self.assertEqual(opened["html"], html)
        return saved, html

    def test_inert_previews_and_follow_links_only_in_a_trusted_worker(self):
        with self.editor() as url:
            page, selection = self.select(url)
            self.assertEqual(page["site_routes"], ROUTES)
            self.assertFalse(page.get("site"))
            saved, html = self.apply(url, selection, SITE, STYLED)
            self.assertIn('<span aria-current="page">Portfolio</span>', html)
            self.assertIn("Shows &amp; classes", html)
            self.assertIn("#245c90", html)
            self.assertIn("ui-serif", html)
            self.assertNotIn("/marsh", html)
            self.assertTrue(saved["reverse"])
        with self.editor() as url:
            studio, _ = self.select(url, "studio")
            self.assertEqual(studio["actor"], dict(PROVIDER, line=LINE))
            self.assertEqual(studio["site"], SITE)
            self.assertIn('<span aria-current="page">Studio</span>', studio["html"])
            self.assertNotIn("First impression", studio["html"])
            page, selection = self.select(url)
            self.assertEqual(page["site_routes"], ROUTES)
            edits = [{"op": "text", "path": [1], "value": "Linocuts of the estuary"}]
            review = api(url, "layout", mode="review", edits=edits, **selection)
            self.assertIn("Shows &amp; classes", review["html"])
            result = api(
                url,
                "layout",
                mode="save",
                edits=edits,
                digest=review["digest"],
                **selection,
            )
            self.assertEqual(result["html"], review["html"])
            self.assertEqual(result["site"], SITE)
        self.check(STYLED.replace(b'"Field prints"', b'"Linocuts of the estuary"'))
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            home = request(url)[0]
            self.assertIn("Linocuts of the estuary", home)
            self.assertIn("Sketch the estuary", home)
            self.assertNotIn("First impression", home)
            self.assertTrue((self.root / "imported").exists())
            self.assertTrue((self.root / "calendar-read").exists())
            nav = re.search(r"<nav .*?</nav>", home, re.DOTALL)[0]
            links = re.findall(r'<a href="([^"]+)"', nav)
            self.assertEqual(links, ["/", "/calendar", "/studio"])
            self.assertIn("Shows &amp; classes", nav)
            calendar = request(url, links[1])[0]
            self.assertIn('<a href="/calendar" aria-current="page">', calendar)
            self.assertIn("Sketch the estuary", calendar)
            self.assertIn("#245c90", calendar)
            request(url, links[2], status=403)
            self.assertFalse((self.root / "proof-read").exists())
            ada = {"Authorization": "test moderator"}
            studio = request(url, links[2], headers=ada)[0]
            self.assertIn('href="/studio" aria-current="page"', studio)
            self.assertIn("First impression for Ada", studio)
            (self.root / "revoked-Ada").touch()
            request(url, links[2], headers=ada, status=403)
            for path in ("/pier", "/marsh"):
                print_page = request(url, path)[0]
                self.assertIn("Hand printed on recycled cotton paper.", print_page)
                self.assertNotIn('aria-current="page"', print_page)
            self.assertNotIn("<nav", request(url, "/edition")[0])

    def test_remove_links_before_moving_a_page_and_keep_theme_until_reset(self):
        self.app.write_bytes(STYLED)
        with self.editor() as url:
            _, selection = self.select(url, "calendar")
            for operation in ({"kind": "route", "route": "/shows"}, {"kind": "remove"}):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=operation,
                    status=409,
                    **selection,
                )
            self.check(STYLED)
            _, studio = self.select(url, "studio")
            plain = STYLED.replace(
                DECLARATION.partition(b"    accent=")[0], b"hug.site(\r\n"
            )
            _, html = self.apply(url, studio, dict(SITE, navigation=[]), plain)
            self.assertNotIn("<nav", html)
            self.assertIn("#245c90", html)
            _, selection = self.select(url, "calendar")
            move = dict(selection, operation={"kind": "route", "route": "/shows"})
            change = api(url, "manage", mode="review", **move)
            api(
                url,
                "manage",
                mode="save",
                digest=change["digest"],
                acknowledged=True,
                **move,
            )
            moved = plain.replace(b'"/calendar"', b'"/shows"')
            self.check(moved)
            _, selection = self.select(url)
            saved, html = self.apply(
                url, selection, None, APP.replace(b'"/calendar"', b'"/shows"')
            )
            self.assertNotIn("#245c90", html)
            token = saved["reverse"]
            review = api(url, "reverse", token=token)
            api(url, "reverse", token=token, digest=review["digest"], acknowledged=True)
            self.check(moved)

    def test_undo_warns_about_restoring_a_public_link_to_a_guarded_page(self):
        self.app.write_bytes(STYLED)
        with self.editor() as url:
            _, selection = self.select(url)
            reset, _ = self.apply(url, selection, None, APP)
            token = reset["reverse"]
            review = api(url, "reverse", token=token)
            self.assertIn(
                "every visitor can see the link to /studio", "\n".join(review["review"])
            )
            self.assertIn("Shows &amp; classes", review["html"])
            self.assertNotIn("<a ", review["html"])
            self.check(APP)
            api(url, "reverse", token=token, digest=review["digest"], acknowledged=True)
            self.check(STYLED)

    def test_invalid_destinations_styles_and_restricted_launch_cannot_change_the_menu(
        self,
    ):
        with self.editor() as url:
            _, selection = self.select(url)
            for site in (
                dict(SITE, accent="#ffffff"),
                dict(SITE, font="handwriting"),
                dict(SITE, spacing="tiny"),
                dict(SITE, navigation=[["Home", "/"], ["Home", "/studio"]]),
                *(
                    dict(SITE, navigation=[["See more", route]])
                    for route in (
                        "/edition",
                        "/pier",
                        "/missing",
                        "https://example.org/",
                    )
                ),
            ):
                with self.subTest(site=site):
                    api(
                        url,
                        "manage",
                        mode="review",
                        operation={"kind": "site", "site": site},
                        status=409,
                        **selection,
                    )
            self.check(APP)
        self.app.write_bytes(STYLED)
        with self.editor("app.py:home") as url:
            opened, selection = self.select(url)
            self.assertEqual(opened["site_routes"], ROUTES[:1])
            for site in (None, dict(SITE, font="system")):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation={"kind": "site", "site": site},
                    status=409,
                    **selection,
                )
            self.check(STYLED)

    def test_review_binds_the_selected_page_module_and_guard(self):
        with self.editor() as url:
            for name in ("app.py", "auth.py"):
                _, home = self.select(url)
                save, _ = self.review(url, home, SITE, STYLED)
                _, other = self.select(url, "studio")
                api(url, "manage", acknowledged=True, status=409, **(save | other))
                path = self.root / name
                before = path.read_bytes()
                changed = before + b"\n# Work in progress.\n"
                path.write_bytes(changed)
                api(url, "manage", acknowledged=True, status=409, **save)
                self.check(
                    changed if path == self.app else APP,
                    changed if path == self.auth else AUTH,
                )
                path.write_bytes(before)

    def test_website_in_ordinary_text_does_not_require_a_site_declaration(self):
        source = b"""VERSION = 3
import hug

@hug.page("/home")
def home():
    return hug.text("Our website")
"""
        self.app.write_bytes(source)
        with self.editor() as url:
            _, page = self.select(url)
            move = dict(page, operation={"kind": "route", "route": "/changed"})
            review = api(url, "manage", mode="review", **move)
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                **move,
            )
            moved = source.replace(b'"/home"', b'"/changed"')
            self.check(moved)
            _, page = self.select(url)
            text = dict(
                page, edits=[{"op": "text", "path": [], "value": "Our new website"}]
            )
            review = api(url, "layout", mode="review", **text)
            api(url, "layout", mode="save", digest=review["digest"], **text)
            self.check(moved.replace(b"Our website", b"Our new website"))

    def test_keep_computed_or_commented_site_declarations_in_python(self):
        for statement in (
            b'hug.site(font="mono")  # Keep this font.',
            b'hug.site(font=choose("private-canary"))',
        ):
            source = APP.replace(IMPORT, IMPORT + statement + b"\r\n")
            self.app.write_bytes(source)
            with self.subTest(statement=statement), self.editor() as url:
                page, selection = self.select(url)
                self.assertNotIn("canary", json.dumps(page))
                if b"choose" in statement:
                    self.assertTrue(page["site_error"])
                for site in (None, SITE):
                    api(
                        url,
                        "manage",
                        mode="review",
                        operation={"kind": "site", "site": site},
                        status=409,
                        **selection,
                    )
                self.check(source)


if __name__ == "__main__":
    unittest.main()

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
    {"name": "marsh", "route": "/marsh", "guarded": False},
    {"name": "pier", "route": "/pier", "guarded": False},
]


GALLERY = dict(
    SITE, navigation=SITE["navigation"] + [["Marsh", "/marsh"], ["Pier", "/pier"]]
)
PRINTS = STYLED.replace(
    b'        ("Studio", "/studio"),\r\n',
    b'        ("Studio", "/studio"),\r\n        ("Marsh", "/marsh"),\r\n        ("Pier", "/pier"),\r\n',
)
WITH_SECTION = PRINTS.replace(
    b'columns=["proof"], page_size=5),\r\n',
    b'columns=["proof"], page_size=5),\r\n        colophon(),\r\n',
)
OLD = "Hand printed on recycled cotton paper."
NEW = "Printed by hand on linen & cotton."
UPDATED = WITH_SECTION.replace(OLD.encode(), NEW.encode())
INSERT = {"kind": "insert_section", "parent": [], "index": 2, "section": "colophon"}
WORDING = {"kind": "set_section_text", "section": "colophon", "path": [1], "value": NEW}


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

    def review(self, url, selection, site, expected, operation=None):
        before = self.app.read_bytes()
        draft = dict(selection, operation=operation or {"kind": "site", "site": site})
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
        notes = "\n".join(review["review"])
        if operation == INSERT:
            self.assertIn("Place colophon at layer 0.2 on studio", notes)
            self.assertIn("no account", notes)
        elif operation == WORDING:
            extras = {item["name"]: item["html"] for item in review["affected"]}
            self.assertEqual(set(extras), {"marsh", "pier"})
            for name, html in extras.items():
                self.assertIn("linen &amp; cotton", html)
                self.assertIn(f'<span aria-current="page">{name.title()}</span>', html)
                self.assertNotIn("href=", html)
                self.assertNotIn("First impression", html)
            for text in (
                "colophon",
                "marsh /marsh",
                "pier /pier",
                "studio /studio",
                "no provider",
                "auth.py / identify",
            ):
                self.assertIn(text, notes)
        else:
            self.assertIn("No permissions change", notes)
            if site and ["Studio", "/studio"] in site["navigation"]:
                self.assertIn("/studio is visible to all visitors", notes)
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

    def apply(self, url, selection, site, expected, operation=None):
        save, html = self.review(url, selection, site, expected, operation)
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

    def test_guarded_local_edit_preserves_shared_content_and_rechecks_authority(self):
        self.app.write_bytes(WITH_SECTION)
        with self.editor() as url:
            page, studio = self.select(url, "studio")
            self.assertTrue(page["edit_display"])
            self.assertTrue(page["shared"])
            draft = dict(
                studio,
                actor=PROVIDER,
                edits=[{"op": "text", "path": [0], "value": "Proofs · winter show"}],
            )
            for edit in [
                {"op": "text", "path": [2], "value": "Replace call"},
                {"op": "text", "path": [2, 1], "value": "Change definition"},
                {"op": "move", "path": [0], "to": 2},
                {"op": "duplicate", "path": [0]},
                {"op": "remove", "path": [2]},
            ]:
                api(
                    url,
                    "layout",
                    mode="review",
                    status=409,
                    **dict(draft, edits=[edit]),
                )
            api(url, "layout", mode="review", status=409, **dict(draft, actor=None))
            preview = api(url, "layout", mode="preview", **draft)
            review = api(url, "layout", mode="review", **draft)
            self.assertEqual(preview["html"], review["html"])
            self.assertIn(OLD, review["html"])
            self.assertIn("Proofs · winter show", review["html"])
            self.assertNotIn("colophon", review["diff"])
            self.check(WITH_SECTION)
            self.auth.write_bytes(AUTH + b"# changed\n")
            api(
                url, "layout", mode="save", digest=review["digest"], status=409, **draft
            )
            self.check(WITH_SECTION, AUTH + b"# changed\n")
            self.auth.write_bytes(AUTH)
            page, studio = self.select(url, "studio")
            draft.update(studio)
            reviewed = api(url, "layout", mode="review", **draft)
            api(url, "layout", mode="save", digest=reviewed["digest"], **draft)
            self.check(
                WITH_SECTION.replace(
                    b"Review your proofs", "Proofs · winter show".encode()
                )
            )
            fresh, _ = self.select(url, "studio")
            self.assertEqual(fresh["actor"], page["actor"])
            self.assertEqual(fresh["controls"], page["controls"])
            self.assertIn(OLD, fresh["html"])

    def test_guarded_section_arguments_are_local_and_literal(self):
        original = (
            APP
            + b'''
def pickup(*, desk: str, day: str):
    """private-note-canary"""
    return hug.column(hug.heading(desk, level=2), hug.text(day))


@hug.page("/collection")
def collection():
    return hug.column(hug.heading("Collection"), pickup(desk="Lobby", day="Monday"))
'''
        )
        self.app.write_bytes(original)
        with self.editor() as url:
            page, current = self.select(url, "studio")
            [helper] = [s for s in page["sections"] if s["name"] == "pickup"]
            self.assertEqual(
                helper["parameters"],
                [{"name": "desk", "heading": True}, {"name": "day", "heading": False}],
            )
            self.assertNotIn("private-note-canary", json.dumps(page))
            operation = dict(INSERT, section="pickup")
            for args in (
                {},
                {"desk": "Desk"},
                {"desk": " ", "day": "Tuesday"},
                {"desk": "Desk", "day": "Tuesday", "extra": "ignore"},
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=dict(operation, arguments=args),
                    status=409,
                    **current,
                )
                self.check(original)
            operation["arguments"] = {"day": "Friday", "desk": "Café"}
            review = api(url, "manage", mode="review", operation=operation, **current)
            self.assertNotIn("Friday", " ".join(review["review"]))
            self.assertIn("Friday", review["html"])
            api(
                url,
                "manage",
                mode="save",
                operation=operation,
                digest=review["digest"],
                acknowledged=True,
                **current,
            )
            inserted = self.app.read_bytes()
            self.assertIn('pickup(desk="Café", day="Friday")'.encode(), inserted)
            opened, current = self.select(url, "studio")
            self.assertEqual(opened["actor"], page["actor"])
            self.assertEqual(opened["controls"], page["controls"])
            edit = {
                "kind": "set_section_argument",
                "path": [2],
                "parameter": "day",
                "value": "Sunday",
            }
            for invalid in (
                dict(edit, path=[1]),
                dict(edit, parameter="missing"),
                dict(edit, parameter="desk", value="  "),
                dict(WORDING, section="pickup"),
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=invalid,
                    status=409,
                    **current,
                )
                self.check(inserted)
            proposed = api(url, "manage", mode="review", operation=edit, **current)
            api(
                url,
                "manage",
                mode="save",
                operation=edit,
                digest=proposed["digest"],
                acknowledged=True,
                **current,
            )
            self.check(inserted.replace(b"Friday", b"Sunday"))
            other, _ = self.select(url, "collection")
            self.assertIn("Monday", other["html"])
            self.assertNotIn("Sunday", other["html"])
        with self.editor("app.py:collection") as url:
            _, current = self.select(url, "collection")
            api(
                url,
                "manage",
                mode="review",
                operation=dict(edit, path=[1]),
                status=409,
                **current,
            )
            self.check(inserted.replace(b"Friday", b"Sunday"))

    def test_shared_literal_to_required_input_preserves_all_pages(self):
        self.app.write_bytes(WITH_SECTION)
        operation = {
            "kind": "parameterize_section",
            "section": "colophon",
            "path": [1],
            "parameter": "credit",
        }
        with self.editor("app.py:marsh") as url:
            _, current = self.select(url, "marsh")
            api(
                url, "manage", operation=operation, mode="review", status=409, **current
            )
        with self.editor() as url:
            page, selected = self.select(url, "studio")
            for bad in ("", "_actor", "class", "x.y"):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    operation=dict(operation, parameter=bad),
                    **selected,
                )
            draft = dict(selected, operation=operation)
            review = api(url, "manage", mode="review", **draft)
            self.assertEqual(
                {view["name"] for view in review["affected"]}, {"marsh", "pier"}
            )
            self.assertIn("identify", str(review["review"]))
            save = {
                "mode": "save",
                "digest": review["digest"],
                "acknowledged": True,
                "operation": operation,
            }
            _, wrong = self.select(url, "pier")
            api(url, "manage", **save, **wrong, status=409)
            self.auth.write_bytes(AUTH + b"\n# changed\n")
            api(url, "manage", **save, **selected, status=409)
            self.auth.write_bytes(AUTH)
            self.check(WITH_SECTION)
            saved = api(url, "manage", **save, **selected)
            original = (
                WITH_SECTION.replace(
                    b"def colophon():", b"def colophon(*, credit: str):"
                )
                .replace(b'hug.text("' + OLD.encode() + b'")', b"hug.text(credit)")
                .replace(b"colophon()", b'colophon(credit="' + OLD.encode() + b'")')
            )
            self.check(original)
            fresh, _ = self.select(url, "studio")
            self.assertEqual(fresh["actor"], page["actor"])
            for expected in (WITH_SECTION, original):
                token = saved["reverse"]
                back = api(url, "reverse", token=token)
                saved = api(
                    url,
                    "reverse",
                    token=token,
                    digest=back["digest"],
                    acknowledged=True,
                )
                self.check(expected)

    def test_one_caption_on_two_public_prints_and_a_guarded_studio(self):
        self.app.write_bytes(STYLED)
        with self.editor() as url:
            page, marsh = self.select(url, "marsh")
            self.assertTrue(page["shared"])
            call = page["page"]["root"]["children"][1]
            self.assertEqual(call["kind"], "section")
            self.assertEqual(call["properties"]["section"]["value"], "colophon")
            [section] = [s for s in page["sections"] if s["name"] == "colophon"]
            self.assertEqual(
                section["line"], STYLED.splitlines().index(b"def colophon():") + 1
            )
            self.assertEqual(
                section["uses"],
                [{"page": name, "path": [1]} for name in ("marsh", "pier")],
            )
            self.assertIn(OLD, page["html"])
            self.apply(url, marsh, GALLERY, PRINTS)
            _, studio = self.select(url, "studio")
            _, preview = self.apply(url, studio, GALLERY, WITH_SECTION, INSERT)
            self.assertIn(OLD, preview)
            page, studio = self.select(url, "studio")
            self.assertEqual(page["actor"], dict(PROVIDER, line=LINE))
            self.assertIn({"page": "studio", "path": [2]}, page["sections"][0]["uses"])
            saved, _ = self.apply(url, studio, GALLERY, UPDATED, WORDING)
            for expected in (WITH_SECTION, UPDATED):
                token = saved["reverse"]
                review = api(url, "reverse", token=token)
                self.assertIn("colophon", "\n".join(review["review"]))
                saved = api(
                    url,
                    "reverse",
                    token=token,
                    digest=review["digest"],
                    acknowledged=True,
                )
                self.check(expected)
        with self.editor() as url:
            for name in ("marsh", "pier", "studio"):
                page, _ = self.select(url, name)
                self.assertEqual(page["html"].count('data-hug-section="colophon"'), 1)
                self.assertIn("linen &amp; cotton", page["html"])
                self.assertNotIn(OLD, page["html"])
                self.assertNotIn("<a ", page["html"])
                self.assertNotIn("First impression", page["html"])
                self.assertEqual(page["site"], GALLERY)
        self.check(UPDATED)
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            request(url, "/studio", status=403)
            self.assertFalse((self.root / "proof-read").exists())
            for path in ("/marsh", "/pier", "/studio"):
                headers = {"Authorization": "test writer"} if path == "/studio" else {}
                page = request(url, path, headers=headers)[0]
                self.assertIn(f'href="{path}" aria-current="page"', page)
                self.assertEqual(page.count("linen &amp; cotton"), 1)
                self.assertEqual("First impression for Lin" in page, path == "/studio")
            self.assertNotIn("linen &amp; cotton", request(url)[0])

    def test_shared_edits_stop_on_changed_access_new_callers_or_unrecognized_helpers(
        self,
    ):
        for original, operation in ((PRINTS, INSERT), (WITH_SECTION, WORDING)):
            self.app.write_bytes(original)
            with self.subTest(operation=operation["kind"]), self.editor() as url:
                for path in (self.auth, self.app):
                    _, selection = self.select(url, "studio")
                    draft = dict(selection, operation=operation)
                    review = api(url, "manage", mode="review", **draft)
                    before = path.read_bytes()
                    changed = before + b"\r\n# Changed during review.\r\n"
                    path.write_bytes(changed)
                    api(
                        url,
                        "manage",
                        mode="save",
                        digest=review["digest"],
                        acknowledged=True,
                        status=409,
                        **draft,
                    )
                    self.check(
                        changed if path == self.app else original,
                        changed if path == self.auth else AUTH,
                    )
                    path.write_bytes(before)
                _, selection = self.select(url, "studio")
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=dict(operation, section="proofs"),
                    status=409,
                    **selection,
                )
                self.check(original)
        with self.editor() as url:
            _, selection = self.select(url, "marsh")
            draft = dict(selection, operation=WORDING)
            review = api(url, "manage", mode="review", **draft)
            alias = b"from app import colophon as credit\n"
            (self.root / "catalog.py").write_bytes(alias)
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            api(url, "manage", mode="review", status=409, **draft)
            self.assertEqual((self.root / "catalog.py").read_bytes(), alias)
            self.assertEqual(self.app.read_bytes(), WITH_SECTION)

    def test_single_page_selection_cannot_change_other_pages_shared_text(self):
        self.app.write_bytes(WITH_SECTION)
        with self.editor("app.py:marsh") as url:
            page, selection = self.select(url, "marsh")
            self.assertFalse(page["sections"])
            self.assertIn(OLD, page["html"])
            api(
                url, "manage", mode="review", operation=WORDING, status=409, **selection
            )
            self.check(WITH_SECTION)
        with self.editor() as url:
            # A new page appeared outside the launch catalog. Review its audience first.
            changed = (
                WITH_SECTION
                + b'\r\n@hug.page("/more")\r\ndef more(): return hug.column(colophon())\r\n'
            )
            self.app.write_bytes(changed)
            page, selection = self.select(url, "marsh")
            [helper] = [s for s in page["sections"] if s["name"] == "colophon"]
            self.assertTrue(helper["partial"])
            self.assertEqual(
                {u["page"] for u in helper["uses"]}, {"studio", "marsh", "pier"}
            )
            api(
                url, "manage", mode="review", operation=WORDING, status=409, **selection
            )
            self.check(changed)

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

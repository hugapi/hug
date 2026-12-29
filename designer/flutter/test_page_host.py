"""Installed page contract on both Flutter transports, with no GUI or app execution.

Run the paired Python with -IB designer/flutter/test_page_host.py from the checkout.
The widget tests cover the controls. This exercise uses the actual Rust planner,
the explicit native session and the local web adapter against the same files.
"""

import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from hug_studio import PROTOCOL_TAG, panels
from hug_studio.session import Session, StudioError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from launch import CLI, EDITOR, Forms
from web_host import _Server

BOARD = HERE.parents[1] / "examples/board/board.py"
FORM = {
    "kind": "form",
    "target": {"path": "posts.py", "name": "create_post"},
    "binding": "create_post_form",
    "button": "Post",
    "clear_on_success": ["text"],
    "focus_on_success": "text",
}
TABLE = {
    "kind": "table",
    "target": {"path": "posts.py", "name": "recent_posts"},
    "columns": ["created", "text"],
    "page_size": 20,
    "refresh_every": None,
    "refresh_on": "create_post_form",
}
INTENT = {
    "kind": "create_page",
    "path": "app.py",
    "name": "home",
    "route": "/",
    "root": {
        "kind": "column",
        "children": [
            {"kind": "heading", "text": "Community board", "level": 1},
            FORM,
            TABLE,
        ],
    },
}


@contextmanager
def bridge(root, assets=None):
    args = ["--project", str(root), "--hug", str(CLI), "--hug-protocol", PROTOCOL_TAG]
    with Session(EDITOR, args, native=True) as session:
        forms = Forms(session, directory=True)
        if assets is None:
            yield forms.request
            return
        with _Server(assets, forms) as server:
            worker = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            worker.start()

            def request(op, **fields):
                client = HTTPConnection(*server.server_address, timeout=5)
                headers = {
                    "Content-Type": "application/json",
                    "X-GuiBuilder": server.token,
                    "Origin": server.origin,
                }
                try:
                    client.request(
                        "POST", "/api", json.dumps({"op": op, **fields}), headers
                    )
                    response = client.getresponse()
                    data = json.loads(response.read())
                    if response.status == 409 and not data["ok"]:
                        raise StudioError(data["error"])
                    if response.status != 200 or not data["ok"]:
                        raise AssertionError(response.status)
                    return data["result"]
                finally:
                    client.close()

            try:
                yield request
            finally:
                server.shutdown()
                worker.join(2)


class PageHost(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = temp / "board"
        self.root.mkdir()
        self.app = self.root / "app.py"
        self.functions = self.root / "posts.py"
        self.assets = temp / "web"
        self.assets.mkdir()
        (self.assets / "index.html").write_bytes(b"<!doctype html>")
        self.source = (
            b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
            + BOARD.read_bytes().split(b"@hug.page")[0]
        )
        self.functions.write_bytes(self.source)

    def check_project(self, app=None):
        self.assertEqual(self.functions.read_bytes(), self.source)
        names = {"posts.py"}
        if app is not None:
            names.add("app.py")
            self.assertEqual(self.app.read_bytes(), app)
        self.assertEqual({f.name for f in self.root.iterdir()}, names)

    def test_static_panels_have_no_project_arguments_or_side_effects(self):
        for assets in (None, self.assets):
            with self.subTest(assets=assets), bridge(self.root, assets) as request:
                with self.assertRaises(StudioError):
                    request("extensionpanels", target="posts.py")
                self.assertEqual(
                    request("extensionpanels"), json.loads(panels.snapshot())
                )
                self.check_project()

    def test_website_css_preview_is_single_use_and_only_the_companion_changes(self):
        source = b"""import hug
hug.site(navigation=[("Home", "/")])

@hug.page("/")
def home():
    return hug.column(hug.heading("Shipping"), hug.text("Get a quote."))
"""
        self.app.write_bytes(source)
        settings = self.app.with_suffix(".hug.toml")
        css = "h1 { color: #225e98; }"
        for assets in (None, self.assets):
            with self.subTest(web=bool(assets)), bridge(self.root, assets) as call:
                home = next(t for t in call("actors")["targets"] if t["name"] == "home")
                target = home["target"]
                with self.assertRaises(StudioError):
                    call(
                        "website", target=target, mode="preview", revision="x", css=css
                    )
                opened = call("open", target=target)
                self.assertIsNone(opened["website"])
                fields = {"target": target, "revision": opened["revision"], "css": css}
                with self.assertRaises(StudioError):
                    call(
                        "website",
                        mode="preview",
                        html="<script>bad()</script>",
                        **fields,
                    )
                with self.assertRaises(StudioError):
                    call(
                        "website",
                        mode="preview",
                        **{**fields, "css": "@import 'a.css';"},
                    )

                preview = call("website", mode="preview", **fields)
                self.assertNotIn("website_document", preview)
                self.assertNotIn("html", preview)
                url = urlsplit(preview["url"])
                self.assertEqual((url.scheme, url.hostname), ("http", "127.0.0.1"))
                self.assertRegex(url.path, r"^/[0-9a-f]{48}$")

                def get(path, headers=None, url=url):
                    client = HTTPConnection(url.hostname, url.port, timeout=3)
                    try:
                        client.request("GET", path, headers=headers or {})
                        reply = client.getresponse()
                        return reply.status, reply.headers, reply.read()
                    finally:
                        client.close()

                self.assertEqual(get("/api")[0], 404)
                self.assertEqual(get(url.path, {"Host": "bad.invalid"})[0], 404)
                code, headers, body = get(url.path)
                self.assertEqual(code, 200)
                self.assertEqual(headers["Cache-Control"], "no-store")
                for rule in (
                    "sandbox",
                    "default-src 'none'",
                    "form-action 'none'",
                    "frame-ancestors 'none'",
                ):
                    self.assertIn(rule, headers["Content-Security-Policy"].split("; "))
                self.assertIn(b".hug.composed main h1{color:#225e98;}", body)
                self.assertNotIn(b"href=", body)
                self.assertNotIn(b"<script", body)
                with self.assertRaises(OSError):
                    get(url.path)

                review = call("website", mode="review", **fields)
                self.assertEqual(review["website"], preview["website"])
                self.assertIn("+[_html]", review["diff"])
                self.check_project(source)
                with self.assertRaises(StudioError):
                    call("website", mode="save", digest=review["digest"], **fields)
                saved = call(
                    "website",
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                    **fields,
                )
                self.assertIn(css, settings.read_text())
                self.assertEqual(call("open", target=target)["website"]["css"], css)
                inverse = {"target": target, "token": saved["reverse"]}
                undo = call("websiteundo", **inverse)
                call("websiteundo", digest=undo["digest"], acknowledged=True, **inverse)
                self.check_project(source)

    def test_success_destination_requires_public_fixed_route_and_review(self):
        source = b"""from pathlib import Path
import hug

Path(__file__).with_name("imported").touch()

def reserve(item: str):
    return item

def update(note: str):
    return note

def identify(request) -> str:
    raise PermissionError

@hug.page("/")
def book():
    return hug.column(
        hug.form(reserve, clear_on_success=["item"]),
        hug.form(update, focus_on_success="note"),
    )

@hug.page("/thanks")
def thanks():
    return hug.heading("Reservation saved")

@hug.page("/private", provide={"_actor": identify})
def internal(*, _actor):
    return hug.text("Internal")
"""
        operation = {"kind": "set_success_destination", "path": [0]}
        for assets in (None, self.assets):
            self.app.write_bytes(source)
            with self.subTest(web=bool(assets)), bridge(self.root, assets) as call:
                page = next(t for t in call("actors")["targets"] if t["name"] == "book")
                target = page["target"]
                doc = call("open", target=target)
                self.assertEqual(
                    {r["route"]: r["guarded"] for r in doc["site_routes"]},
                    {"/": False, "/thanks": False, "/private": True},
                )
                args = {"target": target, "revision": doc["revision"]}
                for invalid in (
                    {},
                    {"destination": "/private"},
                    {"destination": "/"},
                    {"destination": "/missing"},
                    {"destination": "https://example.invalid"},
                    {"destination": "/thanks", "path": [1]},
                ):
                    with self.assertRaises(StudioError):
                        call(
                            "manage",
                            mode="review",
                            operation={**operation, **invalid},
                            **args,
                        )
                args["operation"] = {**operation, "destination": "/thanks"}
                review = call("manage", mode="review", **args)
                self.assertIn("navigate_on_success", review["diff"])
                self.assertIn("destination reads", " ".join(review["review"]))
                with self.assertRaises(StudioError):
                    call("manage", mode="save", digest=review["digest"], **args)
                self.check_project(source)
                changed = source.replace(b"/thanks", b"/renamed")
                self.app.write_bytes(changed)
                with self.assertRaises(StudioError):
                    call(
                        "manage",
                        mode="save",
                        digest=review["digest"],
                        acknowledged=True,
                        **args,
                    )
                self.check_project(changed)
                self.app.write_bytes(source)
                review = call("manage", mode="review", **args)
                saved = call(
                    "manage",
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                    **args,
                )
                result = self.app.read_bytes()
                self.assertEqual(
                    result.replace(b', navigate_on_success="/thanks"', b""), source
                )
                self.check_project(result)
                loaded = call("open", target=saved["target"])
                self.assertEqual(
                    loaded["page"]["root"]["children"][0]["properties"][
                        "navigate_on_success"
                    ]["value"],
                    "/thanks",
                )
                removal = call(
                    "manage",
                    target=saved["target"],
                    revision=loaded["revision"],
                    mode="review",
                    operation={**operation, "destination": None},
                )
                self.assertNotIn(
                    "navigate_on_success",
                    removal["page"]["root"]["children"][0]["properties"],
                )
                token = saved["reverse"]
                for expected in (source, result):
                    reverse = call("reverse", token=token)
                    token = call(
                        "reverse",
                        token=token,
                        digest=reverse["digest"],
                        acknowledged=True,
                    )["reverse"]
                    self.check_project(expected)

    def test_review_link_and_png_from_static_declarations_only(self):
        # The declared directory does not exist. Reviewing this page cannot depend on lookup.
        source = b"""from pathlib import Path
import hug

hug.assets("/gallery/media", directory="private-directory-canary")
Path(__file__).with_name("imported").touch()

def identify(request) -> str:
    raise PermissionError

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Workshop"),
    )

@hug.page("/members", provide={"_actor": identify})
def members(*, _actor):
    return hug.text("Members")
"""
        link = {"kind": "link", "label": "Team", "path": "/members"}
        image = {
            "kind": "image",
            "path": "/gallery/media/room.png",
            "alt": "Work benches",
        }

        def insert(index, component):
            return {
                "kind": "insert",
                "parent": [],
                "index": index,
                "component": component,
            }

        changes = [
            (insert(1, link), "link grants no access", b'hug.link("Team", "/members")'),
            (
                insert(2, image),
                "does not protect the asset mount",
                b'hug.image("/gallery/media/room.png", alt="Work benches")',
            ),
            (
                {"kind": "set_link", "path": [1], "label": "Home", "destination": "/"},
                "no page access provider",
                b'hug.link("Home", "/")',
            ),
            (
                {
                    "kind": "set_image",
                    "path": [2],
                    "image_path": "/gallery/media/line.png",
                    "alt": "",
                },
                "decorative image",
                b'hug.image("/gallery/media/line.png", alt="")',
            ),
        ]
        for assets in (None, self.assets):
            self.app.write_bytes(source)
            with self.subTest(web=bool(assets)), bridge(self.root, assets) as call:
                target = next(
                    t["target"]
                    for t in call("actors")["targets"]
                    if t["name"] == "home"
                )
                current = source
                for i, (operation, reason, code) in enumerate(changes):
                    doc = call("open", target=target)
                    self.assertEqual(doc["asset_prefixes"], ["/gallery/media"])
                    self.assertNotIn("private-directory-canary", json.dumps(doc))
                    args = {"target": target, "revision": doc["revision"]}
                    for path in (
                        "/unmounted/desk.png",
                        "/gallery/media/../desk.png",
                        "https://example.invalid/desk.png",
                    ):
                        with self.assertRaises(StudioError):
                            call(
                                "manage",
                                **args,
                                mode="review",
                                operation=insert(1, {**image, "path": path}),
                            )
                    review = call("manage", **args, mode="review", operation=operation)
                    self.assertIn(reason, " ".join(review["review"]))
                    self.check_project(current)
                    saved = call(
                        "manage",
                        **args,
                        mode="save",
                        operation=operation,
                        acknowledged=True,
                        digest=review["digest"],
                    )
                    target = saved["target"]
                    if i < 2:
                        current = current.replace(
                            b"    )", b"        " + code + b",\n    )"
                        )
                    else:
                        current = current.replace(changes[i - 2][2], code)
                    self.check_project(current)
                page = call("open", target=target)["page"]
                self.assertEqual(
                    page["root"]["children"][2]["properties"]["alt"]["value"], ""
                )

    def test_guarded_workshop_corrections_round_trip_without_starting_the_app(self):
        original = (HERE.parents[1] / "examples/workshop_team/app.py").read_bytes()
        start = original.index(b"            edit=change.from_row(")
        end = original.index(b"\n", original.index(b"            ),", start)) + 1
        source = original[:start] + original[end:]
        correction = {
            "form": "change",
            "identity": "entry",
            "revision": "revision",
            "fields": {"status": "status", "note": "note"},
        }
        operation = {"kind": "set_row_edit", "path": [4], "edit": correction}
        for assets in (None, self.assets):
            self.app.write_bytes(source)
            with self.subTest(web=bool(assets)), bridge(self.root, assets) as call:
                page = next(
                    t for t in call("actors")["targets"] if t["name"] == "workshop"
                )
                target = page["target"]
                doc = call("open", target=target)
                self.assertEqual(doc["actor"]["name"], "identify")
                table, form = doc["page"]["root"]["children"][-2:]
                self.assertEqual(
                    table["properties"]["refresh_on"]["value"],
                    "begin.success, change.success",
                )
                self.assertNotIn("row_edit", table)
                self.assertEqual(form["binding"], "change")
                self.assertEqual(
                    {item["name"]: item["can_identify"] for item in form["row_inputs"]},
                    {"entry": True, "revision": True, "status": False, "note": True},
                )
                args = {
                    "target": target,
                    "revision": doc["revision"],
                    "operation": operation,
                }
                for invalid in (
                    {"form": "begin"},
                    {"identity": "status"},
                    {"fields": {"note": "entry", "status": "status"}},
                    {"fields": {"note": "unknown", "status": "status"}},
                ):
                    with self.assertRaises(StudioError):
                        call(
                            "manage",
                            mode="review",
                            **{
                                **args,
                                "operation": {
                                    **operation,
                                    "edit": {**correction, **invalid},
                                },
                            },
                        )
                review = call("manage", mode="review", **args)
                self.assertEqual(review["actor"]["name"], "identify")
                self.assertIn("change.from_row(", review["diff"])
                self.assertEqual(
                    review["page"]["root"]["children"][4]["row_edit"], correction
                )
                self.check_project(source)
                external = source.replace(b"return member", b"return member  # recheck")
                self.app.write_bytes(external)
                with self.assertRaises(StudioError):
                    call(
                        "manage",
                        mode="save",
                        **args,
                        digest=review["digest"],
                        acknowledged=True,
                    )
                self.check_project(external)
                self.app.write_bytes(source)
                review = call("manage", mode="review", **args)
                saved = call(
                    "manage",
                    mode="save",
                    **args,
                    digest=review["digest"],
                    acknowledged=True,
                )
                result = self.app.read_bytes()
                self.assertIn(b"edit=change.from_row(", result)
                self.assertIn(b"refresh_on=(begin.success, change.success)", result)
                self.assertIn(b'provide={"_actor": identify}', result)
                self.check_project(result)
                loaded = call("open", target=saved["target"])
                self.assertEqual(
                    loaded["page"]["root"]["children"][4]["row_edit"], correction
                )
                disconnect = {
                    "target": saved["target"],
                    "revision": loaded["revision"],
                    "operation": {**operation, "edit": None},
                }
                removing = call("manage", mode="review", **disconnect)
                self.assertNotIn("row_edit", removing["page"]["root"]["children"][4])
                token = saved["reverse"]
                for expected in [source, result]:
                    reverse = call("reverse", token=token)
                    token = call(
                        "reverse",
                        token=token,
                        digest=reverse["digest"],
                        acknowledged=True,
                    )["reverse"]
                    self.check_project(expected)

    def test_board_create_switch_hosts_change_connection_and_review_inverses(self):
        with bridge(self.root) as direct:
            project = direct("actors")
            self.assertTrue(project["can_create"])
            targets = {t["name"]: t for t in project["targets"]}
            self.assertEqual(
                targets["create_post"]["success_inputs"], ["email", "text"]
            )
            self.assertEqual(
                targets["recent_posts"]["table_columns"], ["text", "created"]
            )
            review = direct("create", intent=INTENT, mode="review")
            self.assertIn("No access provider", "\n".join(review["review"]))
            self.assertNotIn("_email", json.dumps(review))
            self.assertIn(
                "+            refresh_on=create_post_form.success,", review["diff"]
            )
            save = {"intent": INTENT, "mode": "save", "digest": review["digest"]}
            with self.assertRaises(StudioError):
                direct("create", **save)
            self.check_project()
            target = direct("create", **save, acknowledged=True)["target"]
            original = self.app.read_bytes()
            for removing in (True, False):
                change = direct("history", target=target)
                self.assertEqual(change["removing"], removing)
                self.assertIn("Community board", change["diff"])
                result = direct("history", target=target, digest=change["digest"])
                self.assertEqual(result["removed"], removing)
                self.check_project(None if removing else original)

        with bridge(self.root, self.assets) as web:
            [page] = [p for p in web("actors")["targets"] if p["file"] == "app.py"]
            target = page["target"]
            doc = web("open", target=target)
            self.assertEqual(doc["page"], review["page"])
            action = {
                "target": target,
                "revision": doc["revision"],
                "operation": {"kind": "connect", "path": [2], "binding": None},
            }
            disconnect = web("manage", mode="review", **action)
            self.assertIn(
                "-            refresh_on=create_post_form.success,", disconnect["diff"]
            )
            result = web(
                "manage",
                mode="save",
                **action,
                digest=disconnect["digest"],
                acknowledged=True,
            )
            without = self.app.read_bytes()
            self.assertNotIn(b"refresh_on", without)
            for expected in (original, without, original):
                token = result["reverse"]
                reverse = web("reverse", token=token)
                self.assertIn("refresh_on", reverse["diff"])
                result = web(
                    "reverse", token=token, digest=reverse["digest"], acknowledged=True
                )
                self.check_project(expected)
                with self.assertRaises(StudioError):
                    web("reverse", token=token)

        with bridge(self.root) as direct:
            [page] = [p for p in direct("actors")["targets"] if p["file"] == "app.py"]
            target = page["target"]
            doc = direct("open", target=target)
            self.assertEqual(doc["page"], review["page"])
            edits = [{"op": "text", "path": [0], "value": "Local notices"}]
            preview = direct(
                "layout",
                mode="review",
                target=target,
                revision=doc["revision"],
                edits=edits,
            )
            self.assertIn("Local notices", preview["diff"])
            external = b"# External edit\n" + original
            self.app.write_bytes(external)
            with self.assertRaises(StudioError):
                direct(
                    "layout",
                    mode="save",
                    target=target,
                    revision=doc["revision"],
                    edits=edits,
                    digest=preview["digest"],
                )
            self.check_project(external)
            doc = direct("open", target=target)
            action = {"target": target, "revision": doc["revision"], "edits": edits}
            preview = direct("layout", mode="review", **action)
            saved = direct("layout", mode="save", **action, digest=preview["digest"])
            self.assertEqual(saved["page"], preview["page"])
            self.check_project(external.replace(b"Community board", b"Local notices"))

    def test_recheck_reader_even_when_page_did_not_exist(self):
        with bridge(self.root, self.assets) as web:
            self.assertTrue(web("actors")["targets"])
            review = web("create", intent=INTENT, mode="review")
            self.source += b"\n# A concurrent writer changed the reader file.\n"
            self.functions.write_bytes(self.source)
            with self.assertRaises(StudioError):
                web(
                    "create",
                    intent=INTENT,
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                )
            self.check_project()


if __name__ == "__main__":
    unittest.main()

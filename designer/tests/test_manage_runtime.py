"""Review board changes through the installed editor and verify the saved registrations."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    EXAMPLES,
    HUG,
    RUNTIME,
    SUFFIX,
    api,
    environment,
    request,
    server,
)

WORKER = Path(RUNTIME).with_name("hug" + SUFFIX)
BOARD = (EXAMPLES / "board/board.py").read_bytes().replace(b"\r\n", b"\n")
ATTACH = {
    "kind": "attach",
    "intent": {
        "kind": "create_page",
        "path": "board.py",
        "name": "archive",
        "route": "/archive",
        "root": {
            "kind": "column",
            "children": [
                {"kind": "heading", "text": "Archive", "level": 1},
                {
                    "kind": "table",
                    "target": {"path": "board.py", "name": "recent_posts"},
                    "columns": ["text"],
                    "page_size": 5,
                },
            ],
        },
    },
}
ARCHIVE = (
    BOARD
    + b"""

@hug.page("/archive")
def archive():
    return hug.column(
        hug.heading("Archive"),
        hug.table(recent_posts, columns=["text"], page_size=5),
    )
"""
)
MOVE = {"kind": "route", "route": "/history"}
DUPLICATE = {"kind": "duplicate", "name": "copy_board", "route": "/copy"}
REMOVE = {"kind": "remove"}
DISCONNECT = {"kind": "connect", "path": [2], "binding": None}
PROTECTED = BOARD.replace(
    b'@hug.page("/")\ndef home():',
    b"""def member(request):
    if request.authorization != "test member":
        raise PermissionError
    return "member"


@hug.page("/", provide={"_actor": member})
def home(*, _actor):""",
)


class ManageRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Manage board "))
        )
        self.source = self.root / "board.py"
        self.source.write_bytes(BOARD)

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def draft(self, url, name, operation):
        targets = api(url, "project")["targets"]
        [target] = [
            i for i, t in enumerate(targets) if t["name"] == name and not t["removed"]
        ]
        revision = api(url, "open", target=target)["revision"]
        return {"target": target, "revision": revision, "operation": operation}

    def replay(self, original, diff):
        """Apply the reviewed hunks independently and verify every deleted line."""
        lines = original.decode().splitlines(keepends=True)
        offset = None
        for line in diff.splitlines(keepends=True):
            if line.startswith("@@"):
                hunk = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
                offset = int(hunk[1]) - (hunk[2] != "0")
            elif offset is not None:
                if line[0] == "-":
                    self.assertEqual(lines.pop(offset), line[1:])
                elif line[0] == "+":
                    lines.insert(offset, line[1:])
                    offset += 1
                else:
                    self.assertEqual(line, " " + lines[offset])
                    offset += 1
        self.assertIsNotNone(offset)
        return "".join(lines).encode()

    def change(self, url, name, operation, expected, *warnings):
        before = self.files()
        draft = self.draft(url, name, operation)
        review = api(url, "manage", mode="review", **draft)
        for warning in warnings:
            self.assertIn(warning, "\n".join(review["review"]))
        self.assertEqual(self.replay(before["board.py"], review["diff"]), expected)
        self.assertNotIn("canary", json.dumps(review))
        commit = dict(draft, digest=review["digest"], mode="save")
        api(url, "manage", status=409, acknowledged=False, **commit)
        self.assertEqual(self.files(), before)
        result = api(url, "manage", acknowledged=True, **commit)
        self.assertEqual(self.files(), before | {"board.py": expected})
        if operation == REMOVE:
            self.assertIsNone(review["html"])
            self.assertIsNone(result["target"])
            self.assertTrue(api(url, "project")["targets"][draft["target"]]["removed"])
            api(url, "open", target=draft["target"], status=409)
        else:
            opened = api(url, "open", target=result["target"])
            self.assertEqual(opened["page"], review["page"])
            self.assertEqual(opened["html"], review["html"])
            self.assertNotIn("<form", opened["html"])
            self.assertNotIn("<script", opened["html"])
        self.assertFalse(api(url, "runstatus")["running"])
        return result

    def reverse(self, url, change, expected):
        before = self.files()
        token = change["reverse"]
        superseded = api(url, "reverse", token=token)
        review = api(url, "reverse", token=token)
        self.assertEqual(review["redo"], change["redo"])
        self.assertEqual(self.replay(before["board.py"], review["diff"]), expected)
        for stale, ack in ((superseded, True), (review, False)):
            api(
                url,
                "reverse",
                status=409,
                token=token,
                digest=stale["digest"],
                acknowledged=ack,
            )
        self.assertEqual(self.files(), before)
        result = api(
            url, "reverse", token=token, digest=review["digest"], acknowledged=True
        )
        self.assertEqual(self.files(), before | {"board.py": expected})
        self.assertNotEqual(result["redo"], change["redo"])
        api(url, "reverse", token=token, status=409)
        if review["page"] is None:
            self.assertIsNone(result["target"])
        else:
            opened = api(url, "open", target=result["target"])
            self.assertEqual(opened["page"], review["page"])
            self.assertEqual(opened["html"], review["html"])
        return result

    def live(self, expected, *routes):
        # Only known fixtures with exact verified bytes reach either runtime command.
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.glob("*.py")},
            {"board.py": expected},
        )
        inspection = subprocess.run(
            [WORKER, "inspect", "--runtime", "board.py", "--json"],
            env=environment(RUNTIME),
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=10,
        )
        bindings = json.loads(inspection.stdout)["bindings"]
        self.assertCountEqual(
            [(b["kind"], b["name"]) for b in bindings],
            [("page", route) for route in routes],
        )
        return server(self.root, WORKER, "dev", "board.py", python=RUNTIME)

    def post(self, url, path, **access):
        html, cookie = request(url, path, headers=access)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
        )
        self.assertEqual(fields["_hug_form"], "create_post")
        values = urlencode(
            fields | {"email": "local@example.org", "text": "At the gate"}
        )
        headers = {
            "Cookie": cookie.split(";")[0],
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if access:
            request(url, path, values, headers, 403)
            self.assertFalse((self.root / "board.sqlite3").exists())
        # A first SQLite commit on a hosted Windows volume can outlast
        # the short inspection timeout. Never retry a submitted write.
        request(url, path, values, headers | access, 303, timeout=15)

    def test_attach_move_remove_preserves_messages(self):
        moved = ARCHIVE.replace(b'"/archive"', b'"/history"')
        with self.editor() as url:
            self.change(
                url, "home", ATTACH, ARCHIVE, "No access provider", "recent_posts"
            )
            self.change(url, "archive", MOVE, moved, "No redirect", "GET and POST")
        with self.live(moved, "/", "/history") as url:
            request(url, "/archive", status=404)
            self.post(url, "/")
            public = request(url, "/history")[0]
            self.assertIn("<h1>Archive</h1>", public)
            self.assertIn("At the gate", public)
            self.assertNotIn("local@example.org", public)
            self.assertNotIn("<form", public)
        database = self.root / "board.sqlite3"
        saved = database.read_bytes()
        reduced = BOARD + b"\n\n\n"
        with self.editor() as url:
            removal = self.change(
                url, "archive", REMOVE, reduced, "stored records remain"
            )
            undo = self.reverse(url, removal, moved)
            self.reverse(url, undo, reduced)
        self.assertEqual(database.read_bytes(), saved)
        with self.live(reduced, "/") as url:
            request(url, "/history", status=404)
            self.assertIn("At the gate", request(url)[0])

    def test_newer_change_and_external_edits_retire_old_undo(self):
        with self.editor() as url:
            attachment = self.change(url, "home", ATTACH, ARCHIVE)
            moved = ARCHIVE.replace(b'"/archive"', b'"/history"')
            change = self.change(url, "archive", MOVE, moved)
            api(url, "reverse", token=attachment["reverse"], status=409)
            review = api(url, "reverse", token=change["reverse"])
            manual = moved + b"\n# Keep the current address.\n"
            self.source.write_bytes(manual)
            api(
                url,
                "reverse",
                status=409,
                token=change["reverse"],
                digest=review["digest"],
                acknowledged=True,
            )
            self.assertEqual(self.files(), {"board.py": manual})

    def test_duplicate_writes_to_shared_records(self):
        self.duplicate(BOARD, {}, "no access provider")

    def test_duplicate_keeps_actor_provider_and_denies_unauthorized_get_and_post(self):
        self.duplicate(
            PROTECTED, {"Authorization": "test member"}, "same actor provider"
        )

    def duplicate(self, source, access, note):
        self.source.write_bytes(source)
        copy = (
            source[source.index(b"@hug.page") :]
            .replace(b'"/"', b'"/copy"')
            .replace(b"def home(", b"def copy_board(")
        )
        expected = source + b"\n\n" + copy
        with self.editor() as url:
            added = self.change(url, "home", DUPLICATE, expected, "same handlers", note)
            undo = self.reverse(url, added, source)
            api(url, "open", target=added["target"], status=409)
            redo = self.reverse(url, undo, expected)
            self.assertEqual(redo["target"], added["target"])
        with self.live(expected, "/", "/copy") as url:
            if access:
                for path in ("/", "/copy"):
                    request(url, path, status=403)
            self.post(url, "/copy", **access)
            public = request(url, headers=access)[0]
            self.assertEqual(public.count("At the gate"), 1)
            self.assertNotIn("local@example.org", public)

    def test_move_guarded_page_after_companion_conflict(self):
        source = PROTECTED.replace(b"\n", b"\r\n")
        self.source.write_bytes(source)
        companion = self.source.with_suffix(".hug.toml")
        moved = source.replace(b'"/"', b'"/history"')
        with self.editor() as url:
            draft = self.draft(url, "home", MOVE)
            review = api(url, "manage", mode="review", **draft)
            manual = b'[create_post]\nbutton = "Send message"\n'
            companion.write_bytes(manual)
            api(
                url,
                "manage",
                mode="save",
                status=409,
                digest=review["digest"],
                acknowledged=True,
                **draft,
            )
            self.assertEqual(self.source.read_bytes(), source)
            self.change(
                url,
                "home",
                MOVE,
                moved,
                "Keep _actor bound to member in board.py",
                "permissions and proxy rules",
            )
        self.assertEqual(companion.read_bytes(), manual)
        with self.live(moved, "/history") as url:
            request(url, "/", status=404)
            request(url, "/history", status=403)
            self.post(url, "/history", Authorization="test member")

    def test_disconnect_then_reconnect_leaves_polling_alone(self):
        event = b"            refresh_on=composer.success,\n"
        polling = b"            refresh_every=30,\n"
        detached = BOARD.replace(event, b"")
        restored = detached.replace(polling, polling + event)
        for operation, expected, connected in (
            (DISCONNECT, detached, False),
            (dict(DISCONNECT, binding="composer"), restored, True),
        ):
            with self.editor() as url:
                self.change(
                    url,
                    "home",
                    operation,
                    expected,
                    "composer.success",
                    "authorization" if connected else "Disconnect success events.",
                )
            with self.live(expected, "/") as url:
                html = request(url)[0]
                self.assertIn('data-seconds="30"', html)
                self.assertEqual('data-refresh-on="create_post"' in html, connected)

    def test_parameterized_routes_reserve_addresses_and_stay_read_only(self):
        original = (
            BOARD
            + b"""
@hug.get("/books/{book_id}")
def book(book_id: int):
    raise AssertionError("no calls")

@hug.page("/shelf/{section}")
def shelf(section: str):
    return hug.heading(section)
"""
        )
        self.source.write_bytes(original)
        with self.editor() as url:
            for name in ["book", "shelf"]:
                draft = self.draft(url, name, MOVE)
                choice = {key: draft[key] for key in ("target", "revision")}
                state = api(url, "open", target=choice["target"])
                self.assertIn("source_only", state)
                self.assertNotIn("html", state)
                api(url, "runreview", status=409, **choice)
                api(url, "review", status=409, overrides={"button": "Go"}, **choice)
                if name == "shelf":
                    for op in (MOVE, REMOVE, DUPLICATE):
                        api(
                            url,
                            "manage",
                            mode="review",
                            status=409,
                            **dict(draft, operation=op),
                        )
            for path in ["/books/7", "/books/new", "/shelf/Poetry"]:
                for op in (
                    dict(MOVE, route=path),
                    dict(DUPLICATE, route=path),
                    dict(ATTACH, intent=dict(ATTACH["intent"], route=path)),
                ):
                    with self.subTest(path=path, op=op["kind"]):
                        error = api(
                            url,
                            "manage",
                            mode="review",
                            status=409,
                            **self.draft(url, "home", op),
                        )
                        self.assertIn("conflict", error)
            api(
                url,
                "manage",
                mode="review",
                **self.draft(url, "home", dict(MOVE, route="/books")),
            )
        self.assertEqual(self.files(), {"board.py": original})

    def test_refuse_conflicting_registrations_and_missing_bindings(self):
        with self.editor() as url:
            api(
                url,
                "manage",
                mode="review",
                status=409,
                **self.draft(url, "home", REMOVE),
            )
        original = (
            BOARD
            + b"""
@hug.get("/read")
def read():
    return []

hug.post("/write")(create_post)
hug.assets("/static", directory="assets")
"""
        )
        self.source.write_bytes(original)
        with self.editor() as url:
            for operation in (
                dict(MOVE, route="/read"),
                dict(MOVE, route="/write"),
                dict(MOVE, route="/static/app.css"),
                dict(MOVE, route="/{id}"),
                dict(DUPLICATE, name="create_post"),
                dict(ATTACH, intent=dict(ATTACH["intent"], path="other.py")),
                dict(DISCONNECT, path=[1]),
                dict(DISCONNECT, binding="absent"),
            ):
                with self.subTest(operation=operation):
                    api(
                        url,
                        "manage",
                        mode="review",
                        status=409,
                        **self.draft(url, "home", operation),
                    )
        self.assertEqual(self.files(), {"board.py": original})

    def test_stop_running_board_before_saving(self):
        with self.editor() as url:
            draft = self.draft(url, "home", MOVE)
            review = api(url, "manage", mode="review", **draft)
            save = dict(draft, mode="save", digest=review["digest"], acknowledged=True)
            choice = {key: draft[key] for key in ("target", "revision")}
            approval = api(url, "runreview", **choice)["approval"]
            self.assertEqual(self.files(), {"board.py": BOARD})
            running = api(url, "run", **choice, approval=approval, trust=True)
            try:
                app = urlsplit(running["url"])
                self.assertEqual(app.hostname, "127.0.0.1")
                api(url, "manage", status=409, **save)
                self.assertEqual(self.source.read_bytes(), BOARD)
                request(app, "/history", status=404)
                self.post(app, "/")
            finally:
                api(url, "stop", id=running["id"])
            moved = BOARD.replace(b'"/"', b'"/history"')
            self.change(url, "home", MOVE, moved)
        with self.live(moved, "/history") as url:
            request(url, "/", status=404)
            self.assertIn("At the gate", request(url, "/history")[0])

    def test_stale_review_then_reopen_and_repair_without_imports(self):
        guarded = b'open("imported", "w").close()\n' + ARCHIVE
        self.source.write_bytes(guarded)
        links = self.root / "links.py"
        with self.editor() as url:
            draft = self.draft(url, "archive", MOVE)
            review = api(url, "manage", mode="review", **draft)
            save = dict(draft, mode="save", digest=review["digest"], acknowledged=True)
            api(
                url,
                "manage",
                status=409,
                **dict(save, operation=dict(MOVE, route="/changed")),
            )
            reference = b'link = "/archive?canary"\n'
            links.write_bytes(reference)
            api(url, "manage", status=409, **save)
            api(
                url,
                "manage",
                mode="review",
                status=409,
                **self.draft(url, "archive", REMOVE),
            )
            newer = guarded + b"\n# Keep a separate manual edit.\n"
            self.source.write_bytes(newer)
            api(url, "manage", mode="review", status=409, **draft)
            self.assertEqual(self.files(), {"board.py": newer, "links.py": reference})
            self.change(
                url,
                "archive",
                MOVE,
                newer.replace(b'"/archive"', b'"/history"'),
                "links.py:1",
            )


if __name__ == "__main__":
    unittest.main()

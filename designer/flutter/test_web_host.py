"""Use an installed beta pair and disposable local assets. Never launch a browser."""

import io
import json
import os
import sys
import sysconfig
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from hug_studio import PROTOCOL_TAG
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from launch import Forms, native
from web_host import _Server, serve

SOURCE = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def fee(weight: float):
    Path(__file__).with_name("ran").touch()
    return weight * 3
"""


class WebHost(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.web = self.root / "build"
        self.web.mkdir()
        (self.web / "index.html").write_bytes(
            b'<script src="flutter_bootstrap.js"></script>'
        )
        self.pipe = Mock(spec=Session)
        self.pipe.request.return_value = {"fields": []}
        self.server = self.enterContext(_Server(self.web, self.pipe))
        worker = Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)

    def send(self, method, path, body=b"", *, change=None, extra=()):
        headers = {"Host": self.server.host}
        if method == "POST":
            headers.update(
                {
                    "Content-Type": "application/json; charset=utf-8",
                    "Content-Length": str(len(body)),
                    "X-GuiBuilder": self.server.token,
                    "Origin": self.server.origin,
                }
            )
        headers.update(change or {})
        client = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            client.putrequest(method, path, skip_host=True)
            for name, value in [*headers.items(), *extra]:
                if value is not None:
                    client.putheader(name, value)
            client.endheaders(body)
            response = client.getresponse()
            data = response.read()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
            self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(
                response.getheader("Cross-Origin-Resource-Policy"), "same-origin"
            )
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            self.assertNotIn(self.server.token.encode(), data)
            if response.status != 200:
                envelope = json.loads(data)
                self.assertEqual(set(envelope), {"ok", "error"})
                self.assertIs(envelope["ok"], False)
            return response.status, response.headers, data
        finally:
            client.close()

    def api(self, op, *, expected=200, **fields):
        body = json.dumps({"op": op, **fields}, ensure_ascii=False).encode()
        status, headers, data = self.send("POST", "/api", body)
        self.assertEqual(status, expected, data)
        self.assertEqual(headers["Content-Type"], "application/json")
        envelope = json.loads(data)
        if status != 200:
            return envelope["error"]
        self.assertIs(envelope["ok"], True)
        self.assertIsInstance(envelope["result"], dict)
        return envelope["result"]

    def test_print_one_fragment_no_automatic_browser_and_close_only_listener(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        addresses = set()
        for no_open in (True, False):
            out, err = io.StringIO(), io.StringIO()
            with (
                patch.object(_Server, "serve_forever", side_effect=KeyboardInterrupt),
                patch("subprocess.Popen") as start,
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                serve(self.web, self.pipe, no_open)
            start.assert_not_called()
            self.assertRegex(
                out.getvalue(), r"\Ahttp://127\.0\.0\.1:[0-9]+/#[a-f0-9]{64}\n\Z"
            )
            addresses.add(out.getvalue().split("#")[1])
            self.assertEqual(bool(err.getvalue()), not no_open)
            self.assertNotIn("#", err.getvalue())
        self.assertEqual(len(addresses), 2)
        self.pipe.close.assert_not_called()
        self.pipe.request.assert_not_called()

    def test_window_closes_during_stop_once(self):
        with (
            patch.dict(os.environ, {"DISPLAY": ":94"}),
            patch.object(Path, "is_file", return_value=True),
            patch("subprocess.Popen") as start,
        ):
            child = start.return_value.__enter__.return_value
            child.stdout = [b'hug:1 {"op":"stop","id":"once"}\n'] * 2
            child.stdin.flush.side_effect = BrokenPipeError
            child.stdin.close.side_effect = BrokenPipeError
            child.wait.return_value = 0
            self.assertEqual(native(Forms(self.pipe)), 0)
            child.stdin.close.assert_called_once()
            self.pipe.request.assert_called_once_with("stop", id="once")

    def test_packaged_flutter_assets_and_offline_policy(self):
        for path, mime in [
            ("/", "text/html"),
            ("/flutter_bootstrap.js", "text/javascript"),
            ("/main.dart.js", "text/javascript"),
            ("/canvaskit/chromium/canvaskit.wasm", "application/wasm"),
            ("/assets/fonts/Roboto-Medium.ttf", "font/ttf"),
            ("/assets/FontManifest.json", "application/json"),
            ("/assets/AssetManifest.bin", "application/octet-stream"),
        ]:
            file = self.web / (path[1:] or "index.html")
            if path != "/":
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"PACKAGED")
            status, headers, data = self.send("GET", path)
            self.assertEqual(status, 200, path)
            self.assertEqual(file.read_bytes(), data)
            self.assertEqual(headers.get_content_type(), mime)
            policy = headers["Content-Security-Policy"]
            for rule in (
                "default-src 'none'",
                "connect-src 'self'",
                "frame-ancestors 'none'",
                "script-src 'self' 'wasm-unsafe-eval'",
            ):
                self.assertIn(rule, policy)
            self.assertNotIn("https:", policy)
        self.pipe.request.assert_not_called()

    def test_paths_are_literal_packaged_files_and_never_logged(self):
        (self.root / "secret.js").write_text("LOCAL_ASSET_SENTINEL")
        for name in (
            "source.py",
            "flutter_service_worker.js",
            "secret.js",
            "main.dart.js.map",
        ):
            (self.web / name).write_text("LOCAL_ASSET_SENTINEL")
        with redirect_stderr(io.StringIO()) as err:
            for path in (
                "/../secret.js",
                "//index.html",
                "/assets/../../secret.js",
                "/assets/%2e%2e/secret.js",
                "/assets/..\\secret.js",
                "/assets/",
                "/.env",
                "/source.py",
                "/flutter_service_worker.js",
                "/secret.js",
                "/main.dart.js.map",
                "/api",
                "/?private",
            ):
                status, _, data = self.send("GET", path)
                self.assertGreaterEqual(status, 400, path)
                self.assertNotIn(b"LOCAL_ASSET_SENTINEL", data)
            self.assertEqual(err.getvalue(), "")
        self.pipe.request.assert_not_called()

    def test_no_symlink_files_or_directories(self):
        private = self.root / "project"
        private.mkdir()
        (private / "fee.js").write_text("LOCAL_ASSET_SENTINEL")
        try:
            (self.web / "assets").symlink_to(private, target_is_directory=True)
            (self.web / "main.dart.js").symlink_to(private / "fee.js")
        except OSError as exc:
            self.skipTest(f"Symlinks unavailable: {exc}")
        for path in ("/assets/fee.js", "/main.dart.js"):
            self.assertEqual(self.send("GET", path)[0], 404)
        with self.assertRaises(StudioError):
            _Server(self.web / "assets", self.pipe)

    def test_authority_and_origin_are_exact_and_single(self):
        body = b'{"op":"project"}'
        for name, value in (
            ("Host", self.server.host),
            ("Origin", self.server.origin),
            ("X-GuiBuilder", self.server.token),
        ):
            for invalid in (None, "", "null", value + ".invalid"):
                with self.subTest(name=name, invalid=bool(invalid)):
                    self.assertEqual(
                        self.send("POST", "/api", body, change={name: invalid})[0], 403
                    )
            self.assertEqual(
                self.send("POST", "/api", body, extra=[(name, value)])[0], 403
            )
        for name in ("Host", "Origin"):
            self.assertEqual(
                self.send("GET", "/", change={name: "http://invalid"})[0], 403
            )
        self.assertEqual(self.send("GET", "/api")[0], 403)
        self.assertGreaterEqual(self.send("OPTIONS", "/api")[0], 400)
        self.assertEqual(self.send("POST", "/api?op=project", body)[0], 404)
        self.pipe.request.assert_not_called()

    def test_reject_ambiguous_framing_invalid_json_and_excess_bytes(self):
        body = b'{"op":"project"}'
        for key, value in (
            ("Content-Type", "text/plain"),
            ("Content-Type", "application/json; charset=utf-16"),
            ("Content-Type", None),
            ("Content-Length", None),
            ("Content-Length", "-1"),
            ("Content-Length", "x"),
            ("Transfer-Encoding", "chunked"),
            ("Content-Encoding", "gzip"),
        ):
            self.assertGreaterEqual(
                self.send("POST", "/api", body, change={key: value})[0], 400
            )
        for duplicate in (
            ("Content-Length", str(len(body))),
            ("Content-Type", "application/json"),
        ):
            self.assertGreaterEqual(
                self.send("POST", "/api", body, extra=[duplicate])[0], 400
            )
        for bad in (
            b"[]",
            b"\xff",
            b'{"op":"run","op":"project"}',
            b'{"op":"project","self":0}',
            b'{"op":"preview","overrides":{"x":0,"x":1}}',
            b'{"op":"preview","x":NaN}',
            b'{"op":"preview","x":1e400}',
            b"[" * 2000,
        ):
            self.assertEqual(self.send("POST", "/api", bad)[0], 400)
        large = body.ljust(256 * 1024)
        self.assertEqual(
            self.send("POST", "/api", change={"Content-Length": str(len(large) + 1)})[
                0
            ],
            413,
        )
        self.pipe.request.assert_not_called()
        self.assertEqual(self.send("POST", "/api", large)[0], 200)
        self.pipe.request.assert_called_once_with("project")

    def test_no_runtime_or_other_editor_authority_and_no_replayed_errors(self):
        for op in (
            "run",
            "libraryrun",
            "adaptive_run",
            "project_browser_start",
            "interfacetest",
            "exampletest",
            "create",
            "manage",
            "repair",
            "stop",
            "unknown",
            None,
            [],
        ):
            self.api(op, expected=403, trust=True)
        self.pipe.request.assert_not_called()
        self.pipe.request.side_effect = StudioError("The source changed.")
        self.assertEqual(self.api("save", expected=409), "The source changed.")
        self.pipe.request.assert_called_once_with("save")
        self.pipe.request.side_effect = RuntimeError("private traceback")
        self.assertNotIn("private", self.api("open", expected=500))
        self.assertEqual(self.pipe.request.call_count, 2)

    def test_rename_needs_a_prior_open_and_an_exact_reviewed_mapping(self):
        project = self.root / "shipping"
        project.mkdir()
        source = project / "rates.py"
        settings = project / "rates.hug.toml"
        original = SOURCE.replace(b"weight: float", b"weight: float, express: bool")
        renamed = original.replace(b"weight", b"mass")
        saved = b"""[fee]
button = "Estimate"
order = ["express", "weight"]
[fee.fields.weight]
label = "Mass (kg)"
hint = "Include packaging"
[sibling]
button = "sibling-canary"
"""
        settings.write_bytes(saved)
        scripts = Path(sysconfig.get_path("scripts"))

        def connect():
            session = self.enterContext(
                Session(
                    scripts / "hug-studio",
                    [
                        "--project",
                        str(project),
                        "--hug",
                        str(scripts / "hug"),
                        "--hug-protocol",
                        PROTOCOL_TAG,
                    ],
                    native=True,
                )
            )
            self.server.session = Forms(session, directory=True)
            self.api("project")

        source.write_bytes(renamed)
        connect()
        self.api("open", target=0, expected=409)
        source.write_bytes(original)
        self.api("rescan")
        self.api("open", target=0)
        for extra in (True, False):
            code = (
                renamed.replace(b"mass: float", b"mass: float, volume: float")
                if extra
                else renamed
            )
            source.write_bytes(code)
            self.api("rescan")
            doc = self.api("open", target=0)
            self.assertEqual(
                doc["repair"]["candidates"], ["mass", "volume"] if extra else ["mass"]
            )
            draft = {"target": 0, "revision": doc["revision"]}
            self.assertEqual(self.api("status", target=0)["revision"], doc["revision"])
            self.api("review", overrides={}, expected=409, **draft)
            order = "reset" if extra else "remap"
            for fields in (
                {},
                {"weight": None},
                {"weight": "express"},
                {"weight": "unknown"},
            ):
                self.api(
                    "repair",
                    mode="review",
                    plan={"fields": fields, "order": order},
                    expected=409,
                    **draft,
                )
            plan = {"fields": {"weight": "mass"}, "order": order}
            self.api("repair", mode="save", plan=plan, expected=409, **draft)
            review = self.api("repair", mode="review", plan=plan, **draft)
            self.assertIn("mass", review["diff"])
            self.assertNotIn("sibling-canary", json.dumps(review))
            save = dict(draft, mode="save", digest=review["digest"])
            if extra:
                other = {"fields": {"weight": "volume"}, "order": order}
                self.api("repair", plan=other, expected=409, **save)
                source.write_bytes(renamed)
                self.api("repair", plan=plan, expected=409, **save)
            self.assertEqual(settings.read_bytes(), saved)
            self.assertEqual(source.read_bytes(), renamed)
        result = self.api("repair", plan=plan, **save)
        self.assertEqual(result["overrides"]["order"], ["express", "mass"])
        self.api("repair", plan=plan, expected=409, **save)
        connect()
        reopened = self.api("open", target=0)
        self.assertEqual(reopened["overrides"], result["overrides"])
        self.assertEqual(
            tomllib.loads(settings.read_text()),
            tomllib.loads(saved.replace(b"weight", b"mass").decode()),
        )
        self.assertEqual(source.read_bytes(), renamed)
        self.assertCountEqual(project.iterdir(), [source, settings])

    def test_create_only_a_reviewed_function_in_a_directory(self):
        project = self.root / "empty"
        project.mkdir()
        scripts = Path(sysconfig.get_path("scripts"))
        session = self.enterContext(
            Session(
                scripts / "hug-studio",
                [
                    "--project",
                    str(project),
                    "--hug",
                    str(scripts / "hug"),
                    "--hug-protocol",
                    PROTOCOL_TAG,
                ],
                native=True,
            )
        )
        signature = {
            "path": "tools.py",
            "name": "distance",
            "fields": [
                {
                    "name": "steps",
                    "kind": "int",
                    "nullable": False,
                    "initial": {"kind": "required"},
                }
            ],
            "result": "float",
        }
        self.server.session = Forms(session)
        self.api("sketch_signature", expected=409, signature=signature)
        self.api("stub", expected=409, signature=signature, mode="review")
        self.server.session = Forms(session, directory=True)
        self.assertTrue(self.api("project")["can_create"])
        self.api("sketch_signature", expected=409, signature=signature, mode="save")
        self.assertEqual(
            self.api("sketch_signature", signature=signature), {"valid": True}
        )
        self.api("stub", expected=409, signature=signature, mode="review", page={})
        plan = self.api("stub", signature=signature, mode="review")
        self.assertIn("raise NotImplementedError", plan["diff"])
        self.assertFalse(list(project.iterdir()))
        save = {"mode": "save", "signature": signature, "digest": plan["digest"]}
        self.api("stub", expected=409, **save)
        source = project / "tools.py"
        source.write_text("# external edit\n")
        self.api("stub", expected=409, **save, acknowledged=True)
        self.assertEqual(source.read_text(), "# external edit\n")
        source.unlink()
        plan = self.api("stub", signature=signature, mode="review")
        saved = self.api(
            "stub",
            signature=signature,
            mode="save",
            digest=plan["digest"],
            acknowledged=True,
        )
        self.assertEqual(source.read_text(), plan["source"])
        doc = self.api("open", target=saved["target"])
        self.assertEqual(doc["name"], "distance")
        self.assertNotIn("default", doc["fields"][0])
        source.write_text("def distance(steps: str | None = None): pass\n")
        self.api("rescan")
        nullable = self.api("open", target=saved["target"])
        self.assertEqual(nullable["fields"][0]["control"], "nullable_text")
        source.write_text("def distance(steps: list[str]): pass\n")
        self.api("rescan")
        with patch("hug.rendering.MAX_ITEMS", 17):
            listed = self.api("open", target=saved["target"])
        self.assertEqual(listed["fields"][0]["control"], "repeatable_text")
        self.assertEqual(listed["fields"][0]["max_items"], 17)
        source.write_text(
            "from dataclasses import dataclass\n@dataclass\nclass Parcel:\n    mass: float\ndef distance(parcel: Parcel): pass\n"
        )
        self.api("rescan")
        record = self.api("open", target=saved["target"])
        self.assertEqual(record["fields"][0]["record_label"], "Parcel · Mass")
        source.write_text("def distance(steps: object): pass\n")
        self.api("rescan")
        self.api("open", target=saved["target"], expected=409)
        self.api("review", target=saved["target"], expected=409)

    def test_sketch_review_save_open_and_content_only_run_review(self):
        project = self.root / "blank"
        project.mkdir()
        scripts = Path(sysconfig.get_path("scripts"))
        suffix = ".exe" if os.name == "nt" else ""
        session = self.enterContext(
            Session(
                scripts / ("hug-studio" + suffix),
                [
                    "--project",
                    str(project),
                    "--hug",
                    str(scripts / ("hug" + suffix)),
                    "--hug-protocol",
                    PROTOCOL_TAG,
                ],
                native=True,
            )
        )
        draft = {
            "record": "Activity",
            "path": "activities.py",
            "reader": "activities",
            "writer": "create_activity",
            "parameter": "activity",
            "fields": [{"name": "title", "kind": "str"}],
            "timestamp": "recorded",
            "visual": {
                "members": [],
                "blocks": [
                    {
                        "id": "intro",
                        "kind": "card",
                        "children": [
                            {"id": "hello", "kind": "heading", "text": "My journal"}
                        ],
                    }
                ],
            },
        }
        self.server.session = Forms(session)
        self.api("sketch", mode="review", expected=409, **draft)
        self.server.session = Forms(session, directory=True)
        self.assertTrue(self.api("project")["can_create"])
        self.api("sketch", mode="review", expected=409, acknowledged=True, **draft)
        preview = self.api("sketch", mode="preview", **draft)
        self.assertTrue(preview["visual"]["sketch"])
        self.assertNotIn("digest", preview)
        approved = self.api("sketch", mode="review", **draft)
        self.assertIn("raise NotImplementedError", approved["diff"])
        self.assertIn("hug.layout.toml", approved["diff"])
        save = {**draft, "mode": "save", "digest": approved["digest"]}
        self.api("sketch", expected=409, **save)
        self.assertEqual(list(project.iterdir()), [])
        saved = self.api("sketch", acknowledged=True, **save)
        target = saved["target"]
        self.api("location", target=target, revision="blank", expected=409)
        opened = self.api("open", target=target)
        location = self.api("location", target=target, revision=opened["revision"])
        self.assertEqual(location["line"], saved["body_line"])
        scope = "activities.py"
        view = self.api("rescan")["adaptive"]
        self.assertIsNone(view["run_scope"])
        self.assertEqual(view["visual"]["design"]["members"], [])
        self.assertTrue(view["visual"]["nested"])
        run = {"scope": scope, "surface": "flutter_web"}
        self.api("adaptive_run_review", expected=409, **run)
        source = project / scope
        self.assertEqual(source.read_text(), approved["source"])
        source.write_text(
            'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
            + approved["source"].replace(
                "raise NotImplementedError", "_items.append(activity)"
            )
        )
        visual = self.api("rescan")["adaptive"]["visual"]
        self.assertEqual(visual["sections"], [])
        self.assertEqual(visual["design"]["blocks"], draft["visual"]["blocks"])
        self.api("adaptive_run_review", expected=409, visual_revision="stale", **run)
        review = self.api(
            "adaptive_run_review", visual_revision=visual["revision"], **run
        )
        self.assertEqual(review["functions"], [])
        self.assertEqual(review["visual_revision"], visual["revision"])
        self.assertFalse((project / "imported").exists())

    def test_project_approval_recovery_and_deferred_discovery(self):
        forms = Forms(self.pipe, directory=True)
        self.server.session = forms
        self.pipe.request.return_value = {"deferred": True, "module": ""}
        self.assertTrue(self.api("project")["deferred"])
        self.pipe.request.assert_called_once_with("project_tree", module="")
        self.pipe.request.return_value = {
            "targets": [{"removed": True}, {"name": "fee", "file": "rates.py"}],
            "recovery": [".guibuilder-a.recovery"],
        }
        state = self.api("project")
        self.assertEqual(state["targets"][0]["target"], 1)
        self.assertFalse(state["can_create"])
        self.pipe.request.reset_mock()
        for op in ("open", "stub", "sketch", "create", "exampletest"):
            self.api(op, expected=409)
        self.api("library", expected=403)
        self.pipe.request.assert_not_called()
        self.pipe.request.return_value = {"targets": []}
        self.assertTrue(self.api("rescan")["can_create"])
        self.api("adaptive_run", trust=True, expected=409)
        self.api("adaptive_run_review", surface="web", expected=409)

    def test_panel_catalog_requires_editor_authority(self):
        self.server.session = Forms(self.pipe)
        with patch(
            "launch.snapshot", return_value=b'{"panels":[],"warning":false}'
        ) as snapshot:
            body = b'{"op":"extensionpanels"}'
            for header in ("Origin", "X-GuiBuilder"):
                self.assertEqual(
                    self.send("POST", "/api", body, change={header: None})[0], 403
                )
            self.api("extensionpanels", expected=409, path="other")
            snapshot.assert_not_called()
            self.assertEqual(
                self.api("extensionpanels"), {"panels": [], "warning": False}
            )
            snapshot.assert_called_once_with()
        self.pipe.request.assert_not_called()

    def test_library_is_a_separate_scope(self):
        self.server.session = Forms(self.pipe, library=True)
        self.assertTrue(self.api("project")["library"])
        self.api("extensionpanels", expected=403)
        self.api("stub", expected=403)
        self.api("sketch_signature", expected=403)
        self.api("sketch", expected=403)
        self.api("libraryrun", approval="stale", expected=409)
        self.api("libraryinspect", trust=True, expected=409)
        self.pipe.request.assert_not_called()
        self.api("library", module="calendar")
        self.pipe.request.assert_called_once_with("library", module="calendar")

    def test_helper_retirement_cancels_the_pending_launch(self):
        project = self.root / "scope"
        project.mkdir()
        source = project / "app.py"
        original = b"""import hug
from pathlib import Path
Path("imported").touch()

def write(note: str) -> str:
    return note

def notes():
    return hug.column(hug.heading("New"), hug.form(write,key="entry"))

@hug.page("/desk")
def desk():
    return hug.column(hug.heading("Desk"), notes())
"""
        source.write_bytes(original)
        scripts = Path(sysconfig.get_path("scripts"))
        suffix = ".exe" if os.name == "nt" else ""
        session = self.enterContext(
            Session(
                scripts / ("hug-studio" + suffix),
                [
                    "--project",
                    str(project),
                    "--hug",
                    str(scripts / ("hug" + suffix)),
                    "--hug-protocol",
                    PROTOCOL_TAG,
                ],
                native=True,
            )
        )
        self.server.session = Forms(session)

        def page(catalog):
            return next(
                t.get("target", i)
                for i, t in enumerate(catalog["targets"])
                if t["name"] == "desk" and not t.get("removed")
            )

        index = page(self.api("project"))
        for event in ("rescan", "actors"):
            selected = {
                "target": index,
                "revision": self.api("open", target=index)["revision"],
                "focus_node": "0.1.1/field/note",
            }
            review = self.api("runreview", surface="flutter_web", **selected)
            self.assertEqual(review["page_context"]["focus"]["section"], "notes")
            source.write_bytes(original.replace(b"notes()", b"new_notes()"))
            self.assertEqual(page(self.api(event)), index)
            source.write_bytes(original)
            self.assertEqual(page(self.api("rescan")), index)
            self.assertEqual(
                self.api("open", target=index)["revision"], selected["revision"]
            )
            self.api(
                "run",
                expected=409,
                approval=review["approval"],
                trust=True,
                target=index,
                revision=selected["revision"],
            )
            self.assertFalse(self.api("runstatus")["running"])
            self.assertEqual(set(project.iterdir()), {source})

    def test_read_only_public_default_previews(self):
        source = self.root / "inputs.py"
        source.write_text(
            "from pathlib import Path\n"
            "from typing import Literal\n"
            "Path(__file__).with_name('imported').touch()\n"
            "def convert(strict: bool = True, other: bool | None = False, "
            "amount: int = 9007199254740993, minimum: int | None = 0, "
            "rate: float = 0.25, mode: Literal['slow', 'fast'] | None = 'fast', "
            "missing: bool | None = None, key: int = 12345, "
            "word: str = 'private text', computed: int = calculate()):\n"
            "    Path(__file__).with_name('called').touch()\n"
        )
        scripts = Path(sysconfig.get_path("scripts"))
        session = self.enterContext(
            Session(
                scripts / "hug-studio",
                [
                    "--source",
                    str(source),
                    "--hug",
                    str(scripts / "hug"),
                    "--hug-protocol",
                    PROTOCOL_TAG,
                ],
                native=True,
            )
        )
        self.server.session = Forms(session)
        target = self.api("project")["targets"][0]["target"]
        doc = self.api("open", target=target)
        self.assertEqual(doc["preview_choices"], {"mode": 1})
        for field in doc["fields"]:
            self.assertNotIn("default", field)
        self.assertEqual(
            {
                f["name"]: f["preview_default"]
                for f in doc["fields"]
                if "preview_default" in f
            },
            {
                "strict": True,
                "other": False,
                "amount": "9007199254740993",
                "minimum": "0",
                "rate": "0.25",
            },
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / "called").exists())

    def test_real_forms_review_conflict_save_and_reopen_without_import(self):
        project = self.root / "project"
        project.mkdir()
        source = project / "rates.py"
        source.write_bytes(SOURCE)
        scripts = Path(sysconfig.get_path("scripts"))
        suffix = ".exe" if os.name == "nt" else ""
        session = self.enterContext(
            Session(
                scripts / ("hug-studio" + suffix),
                [
                    "--project",
                    str(project),
                    "--hug",
                    str(scripts / ("hug" + suffix)),
                    "--hug-protocol",
                    PROTOCOL_TAG,
                ],
                native=True,
            )
        )
        self.server.session = Forms(session)
        self.assertEqual(self.api("project")["targets"][0]["name"], "fee")
        self.api("status", expected=409, target=0)
        original = self.api("open", target=0)
        draft = {
            "target": 0,
            "revision": original["revision"],
            "overrides": {"button": "Calculer · €"},
        }
        self.assertEqual(self.api("preview", **draft), {})
        plan = self.api("review", **draft)
        self.assertIn("Calculer · €", plan["diff"])
        self.assertEqual(list(project.iterdir()), [source])
        source.write_bytes(SOURCE + b"\n# External edit\n")
        self.api("save", expected=409, digest=plan["digest"], **draft)
        self.assertEqual(list(project.iterdir()), [source])
        draft["revision"] = self.api("open", target=0)["revision"]
        digest = self.api("review", **draft)["digest"]
        self.api("save", expected=409, digest=plan["digest"], **draft)
        saved = self.api("save", digest=digest, **draft)
        self.assertEqual(self.api("status", target=0)["revision"], saved["revision"])
        self.api("rescan")
        self.assertEqual(self.api("open", target=0)["overrides"], draft["overrides"])
        self.assertEqual(source.read_bytes(), SOURCE + b"\n# External edit\n")
        self.assertEqual(set(project.iterdir()), {source, project / "rates.hug.toml"})
        # The same name now belongs to a registered application. A stale
        # plain form must not bypass the launcher's restricted target policy.
        source.write_bytes(
            SOURCE.replace(b"def fee", b'import hug\n@hug.ui("/fee")\ndef fee')
        )
        self.assertEqual(self.api("rescan")["targets"][0]["surfaces"], ["ui"])
        self.api("preview", expected=409, **draft)
        self.api("open", target=0, expected=409)
        self.assertEqual(set(project.iterdir()), {source, project / "rates.hug.toml"})


if __name__ == "__main__":
    unittest.main()

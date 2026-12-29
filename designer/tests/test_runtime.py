"""Cross-product checks against installed executables in disposable projects."""

import inspect
import json
import os
import re
import runpy
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode, urlsplit

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SCRIPTS = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
HUG = SCRIPTS / f"hug{SUFFIX}"
DIRECT = os.getenv("GUIBUILDER_BIN")
RUNTIME = os.getenv("GUIBUILDER_HUG_ONLY_PYTHON", sys.executable)
NAME = "calculate_shipping"
BOUNDED_SOURCE = b"""from pathlib import Path
from typing import Annotated
import hug

Path(__file__).with_name("imported").touch()
Weight = Annotated[float, hug.Range(ge=0)]
Note = Annotated[str, hug.Length(min=1, max=32)]

def home(weight: Weight, note: Note, copies: Annotated[int, hug.Range(gt=0)], title: Annotated[str, hug.Length(max=20)]):
    Path(__file__).with_name("called").touch()
"""
EDIT = {
    "button": "Get quote",
    "order": ["international", "weight"],
    "fields": {"weight": {"label": "Weight (kg)", "hint": "Include packaging."}},
}
CHOICE_SOURCE = b"""from typing import Literal
from pathlib import Path

Path(__file__).with_name("imported").touch()

def home(agree: bool, other: bool | None, flag: Literal["true", "false"] = "false", _owner: str = "PRIVATE_SENTINEL"):
    Path(__file__).with_name("called").touch()
    return flag
"""
# Detect accidental execution even when a launcher ignores HUG_PYTHON.
TRIPWIRE = b"""from pathlib import Path
Path("imported").touch()

def calculate_shipping(weight: float, international: bool = False, _actor: str = "canary"):
    Path("called").touch()
    raise AssertionError("A preview invoked a writer")
"""


def protocol_args():
    """Read only the trusted CLI installed beside the test interpreter."""
    tag = subprocess.check_output([HUG, "--protocol"], text=True, timeout=10).strip()
    return ["--hug-protocol", tag]


def source_argument(source):
    """Mirror the canonical file identity passed by hug design FUNCTION."""
    path = str(source.resolve(strict=True))
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        # Rust canonicalize retains the Windows extended-length prefix.
        return "\\\\?\\" + ("UNC\\" + path[2:] if path.startswith("\\\\") else path)
    return path


def environment(python):
    if python is None:
        return dict(os.environ, HUG_PYTHON="missing-interpreter", PATH="")
    # CreateProcess requires strings. Keep the venv path even for symlinks.
    return dict(os.environ, HUG_PYTHON=os.fsdecode(python))


def _stop_server(child, timeout=5):
    try:
        if child.poll() is None:
            if os.name == "nt":
                # Match hug's bounded retry. A launcher can exit while taskkill
                # is stopping its tree. Retry only if it is still our child.
                command = ["taskkill", "/F", "/T", "/PID", str(child.pid)]
                try:
                    subprocess.run(command, check=True, timeout=timeout)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    if child.poll() is None:
                        subprocess.run(command, check=True, timeout=timeout)
            else:
                child.terminate()
        child.wait(timeout=timeout)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=timeout)


@contextmanager
def server(root, *command, python=None):
    """Only visit a loopback URL reported by a freshly started process."""
    # Only the current installed CLI. Upgrade checks also use earlier
    # launchers which support --no-open but predate --web.
    if (
        command[0] == HUG
        and command[1:2] in (("design",), ("ui",))
        and "--web" not in command
        and "--preview" not in command
    ):
        command = (*command[:2], "--web", *command[2:])
    with subprocess.Popen(
        command,
        cwd=root,
        env=environment(python),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    ) as child:
        try:
            lines = []
            reader = Thread(
                target=lambda: lines.append(child.stdout.readline()), daemon=True
            )
            reader.start()
            reader.join(10)
            url = urlsplit(lines[0].strip() if lines else "")
            if url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port:
                raise RuntimeError(
                    child.stderr.read() if child.poll() is not None else "No local URL"
                )
            yield url
        except BaseException as primary:
            try:
                _stop_server(child)
            except (OSError, subprocess.SubprocessError) as cleanup:
                primary.add_note(f"Server cleanup also failed: {cleanup}")
            raise
        else:
            _stop_server(child)


def request(url, path="/", body=None, headers=None, status=200, *, timeout=5):
    conn = HTTPConnection(url.hostname, url.port, timeout=timeout)
    try:
        conn.request("GET" if body is None else "POST", path, body, headers or {})
        response = conn.getresponse()
        data = response.read().decode()
        if response.status != status:
            raise AssertionError(
                f"{path} returned {response.status}, expected {status}"
            )
        return data, response.getheader("Set-Cookie")
    finally:
        conn.close()


def api(url, op, *, status=200, **payload):
    if not url.fragment:
        raise ValueError("Missing private editor session.")
    data, _ = request(
        url,
        "/api",
        json.dumps({"op": op, **payload}),
        {
            "Content-Type": "application/json",
            "X-GuiBuilder": url.fragment,
            "Origin": f"http://{url.netloc}",
        },
        status,
    )
    return json.loads(data) if status == 200 else data


class Project(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="hug studio ")
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        self.source = self.project / "file.py"
        self.settings = self.project / "file.hug.toml"
        self.original = (EXAMPLES / "shipping/file.py").read_bytes()
        self.source.write_bytes(self.original)

    def hug(self, *args, python=None, status=0):
        process = subprocess.run(
            [HUG, *args],
            check=False,
            env=environment(python),
            cwd=self.project,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(process.returncode, status, process.stderr)
        return process.stderr if status else process.stdout

    def inspect(self, name=NAME):
        report = json.loads(self.hug("inspect", name, "--presentation", "--json"))
        self.assertEqual(report["evidence"], "source")
        return report

    def preview(self, name=NAME):
        with server(self.project, HUG, "web", "--preview", "--no-open", name) as url:
            html, _ = request(url)
            request(url, body=b"", status=405)
        self.assertIn("Example result", html)
        self.assertNotIn("<form", html)
        return html


class HugOnly(Project):
    def test_real_examples_are_inspectable_without_an_interpreter(self):
        for example, name, controls in (
            ("shipping/file.py", NAME, ["number", "checkbox"]),
            (
                "csv_tool/file.py",
                "convert_csv",
                ["text", "select", "select", "checkbox"],
            ),
            ("image_tool/file.py", "png_to_text", ["text", "number", "checkbox"]),
            ("board/board.py", "create_post", ["email", "text"]),
        ):
            with self.subTest(example=example):
                source = (EXAMPLES / example).read_bytes()
                self.source.write_bytes(source)
                fields = self.inspect(name)["fields"]
                self.assertEqual([f["control"] for f in fields], controls)
                html = self.preview(name)
                for field in fields:
                    self.assertIn(f'name="{field["name"]}"', html)
                self.assertEqual(list(self.project.iterdir()), [self.source])
                self.assertEqual(self.source.read_bytes(), source)

    def test_hand_edit_rename_and_repair_never_import(self):
        self.source.write_bytes(TRIPWIRE)
        self.settings.write_bytes(
            b'[calculate_shipping.fields.weight]\nlabel = "Mass (kg)"\n'
        )
        original = self.settings.read_bytes()
        report = self.inspect()
        self.assertEqual(
            report["presentation"]["fields"]["weight"]["label"],
            {"value": "Mass (kg)", "source": self.settings.name},
        )
        self.assertIn("Mass (kg)", self.preview())
        self.source.write_bytes(TRIPWIRE.replace(b"weight", b"mass"))
        error = self.hug("inspect", NAME, "--presentation", "--json", status=2)
        self.assertIn("calculate_shipping.fields.weight", error)
        self.assertEqual(self.settings.read_bytes(), original)
        self.settings.write_bytes(original.replace(b"weight", b"mass"))
        self.assertIn("Mass (kg)", self.preview())
        self.settings.unlink()
        self.assertNotIn("Mass (kg)", self.preview())
        self.assertEqual(list(self.project.iterdir()), [self.source])


@unittest.skipUnless(
    DIRECT or (SCRIPTS / f"hug-studio{SUFFIX}").is_file(),
    "Install hug studio or set GUIBUILDER_BIN to an absolute development binary",
)
class Designer(Project):
    def test_untyped_text_is_local_to_the_selected_form(self):
        self.source.write_text("""from pathlib import Path
Path(__file__).with_name("imported").touch()
def greeting(name, *, times: int = 1):
    return name * times
def unresolved(name: unknown()): pass
def computed(name=unknown()): pass
def secret(password): pass
def variable(*names): pass
""")
        with server(
            self.project, HUG, "design", "--no-open", ".", python=sys.executable
        ) as url:
            targets = {
                t["name"]: i for i, t in enumerate(api(url, "project")["targets"])
            }
            target = targets["greeting"]
            opened = api(url, "open", target=target)
            name, times = opened["fields"]
            self.assertIsNone(name["type"])
            self.assertEqual(name["control"], "text")
            self.assertTrue(name["required"])
            self.assertEqual(times["control"], "number")
            for key in ("unresolved", "computed", "secret", "variable"):
                with self.subTest(key=key):
                    api(url, "open", target=targets[key], status=409)
            draft = {
                "target": target,
                "revision": opened["revision"],
                "overrides": {"fields": {"name": {"label": "Who", "rows": 3}}},
            }
            plan = api(url, "review", **draft)
            self.assertIn('label = "Who"', plan["diff"])
            self.source.write_text(
                self.source.read_text().replace("greeting(name,", "greeting(name: int,")
            )
            api(url, "save", **draft, digest=plan["digest"], status=409)
            self.assertEqual(
                api(url, "open", target=target)["fields"][0]["control"], "number"
            )
            self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_generic_key_keeps_its_control_but_never_its_default(self):
        self.source.write_bytes(
            b"from pathlib import Path\nPath('imported').touch()\ndef ship(key=937183): return key\n"
        )
        with server(
            self.project,
            HUG,
            "design",
            "--web",
            "--no-open",
            "ship",
            python=sys.executable,
        ) as url:
            opened = api(url, "open", target=0)
            (field,) = opened["fields"]
            self.assertEqual((field["control"], field["type"]), ("number", "int"))
            self.assertIsNone(field.get("default"))
            self.assertNotIn("937183", json.dumps(opened))
            self.assertFalse((self.project / "imported").exists())

    def contract(self):
        """Only the known, unmodified shipping fixture is safe to execute."""
        self.assertEqual(self.source.read_bytes(), self.original)
        shipping = runpy.run_path(str(self.source))[NAME]
        self.assertEqual(shipping(10, international=True), 45.0)
        help_text = self.hug("run", NAME, "--help", python=RUNTIME)
        self.assertIn("--international", help_text)
        quote = self.hug("run", NAME, "10", "--international", python=RUNTIME)
        self.assertEqual(quote.strip(), "45.0")
        failure = self.hug("run", NAME, "heavy", python=RUNTIME, status=2)
        self.assertIn("weight", failure)
        with server(self.project, HUG, "serve", NAME, python=RUNTIME) as url:
            schema = json.loads(request(url, "/openapi.json")[0])
            headers = {"Content-Type": "application/json"}
            for body, expected in [
                (b'{"weight":10}', 12.5),
                (b'{"weight":10,"international":true}', 45.0),
            ]:
                data, _ = request(url, "/calculate-shipping", body, headers)
                self.assertEqual(json.loads(data), expected)
        return inspect.signature(shipping), help_text, failure, schema

    def live_form(self):
        with server(
            self.project, HUG, "web", "--html", "--no-open", NAME, python=RUNTIME
        ) as url:
            html, cookie = request(url)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            headers = {
                "Cookie": cookie.split(";")[0],
                "Content-Type": "application/x-www-form-urlencoded",
            }
            for value, status, text in (
                ("heavy", 400, 'aria-invalid="true"'),
                ("10", 200, '<pre id="hug-result">12.5</pre>'),
            ):
                body = urlencode({"_hug_csrf": token, "weight": value})
                result, _ = request(url, "/", body, headers, status)
                self.assertIn(text, result)
            return html.replace(token, "")

    def designer(self):
        if DIRECT:
            return server(
                self.project,
                Path(DIRECT).resolve(),
                "--source",
                source_argument(self.source),
                "--function",
                NAME,
                "--hug",
                HUG,
                *protocol_args(),
                "--no-open",
            )
        return server(
            self.project, HUG, "design", NAME, "--no-open", python=sys.executable
        )

    def save(self):
        with self.designer() as url:
            opened = api(url, "open", target=0)
            draft = {"target": 0, "revision": opened["revision"], "overrides": EDIT}
            preview = api(url, "preview", **draft)["html"]
            self.assertIn("Weight (kg)", preview)
            self.assertNotIn("<form", preview)
            review = api(url, "review", **draft)
            self.assertIn("Get quote", review["diff"])
            self.assertFalse(self.settings.exists())
            saved = api(url, "save", digest=review["digest"], **draft)
            self.assertEqual(saved["overrides"], EDIT)
        self.assertEqual(tomllib.loads(self.settings.read_text("utf-8")), {NAME: EDIT})
        with self.designer() as url:
            reopened = api(url, "open", target=0)
            self.assertEqual(reopened["overrides"], EDIT)
            self.assertEqual(reopened["html"], preview)
        self.assertEqual(self.preview(), preview)
        return reopened

    def test_missing_or_wrong_handoff_refuses_before_project_discovery(self):
        binary = Path(DIRECT).resolve() if DIRECT else SCRIPTS / f"hug-studio{SUFFIX}"
        flag, tag = protocol_args()
        # A non-existent project must never reach discovery or a listener.
        for extra in ([], [flag, tag + "-other"], ["--wrong", tag]):
            with self.subTest(extra=extra):
                proc = subprocess.run(
                    [
                        binary,
                        "--project",
                        self.project / "missing",
                        "--hug",
                        HUG,
                        *extra,
                        "--no-open",
                    ],
                    cwd=self.project,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")
                self.assertIn("Reinstall hug and hug-studio together", proc.stderr)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    @unittest.skipIf(DIRECT, "Requires installed studio package")
    def test_default_native_and_explicit_web_handoffs(self):
        from hug_studio.__main__ import launch_mode

        args = ["--source", "project --web.py", "--hug", str(HUG), *protocol_args()]
        self.assertEqual(launch_mode(args), ("native", args))
        self.assertEqual(launch_mode([*args, "--native"]), ("native", args))
        self.assertEqual(launch_mode([*args, "--web"]), ("web", args))
        for flags in (["--no-open"], ["--web", "--no-open"]):
            self.assertEqual(
                launch_mode([*args, *flags]), ("web", [*args, "--no-open"])
            )
        with self.assertRaisesRegex(SystemExit, "--web"):
            launch_mode([*args, "--native", "--no-open"])

    @unittest.skipIf(DIRECT, "Requires installed studio package")
    def test_native_handoff_checks_installed_engine_before_qt(self):
        import hug_studio
        from hug_studio.__main__ import check_native

        flag, tag = protocol_args()
        self.assertEqual(hug_studio.PROTOCOL_TAG, tag)
        check_native(SCRIPTS / f"hug-studio{SUFFIX}", [flag, tag])
        with self.assertRaisesRegex(SystemExit, "Reinstall hug and hug-studio"):
            check_native(self.project / "missing", [flag, tag])
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "hug_studio",
                "--project",
                self.project,
                "--hug",
                HUG,
                flag,
                tag + "-other",
                "--native",
            ],
            check=False,
            cwd=self.project,
            capture_output=True,
            timeout=10,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Reinstall hug and hug-studio", proc.stderr)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_registered_form_checks_provider_before_projection_or_toml(self):
        for declaration, reason in [
            ('provide={"_actor": identify}', "declares a provider"),
            ("provide={**settings}", "could not be resolved"),
            ("provide=settings", "could not be resolved"),
            ("**options", "could not be resolved"),
            ("provide={}", None),
            ("provide=None", None),
        ]:
            with self.subTest(declaration=declaration):
                source = b"import hug\n" + TRIPWIRE.replace(
                    b"def calculate_shipping",
                    f'@hug.ui("/quote", {declaration})\ndef calculate_shipping'.encode(),
                )
                self.source.write_bytes(source)
                with self.designer() as url:
                    opened = api(url, "open", target=0)
                    if not reason:
                        self.assertIn("html", opened)
                        self.assertNotIn("source_only", opened)
                        continue
                    self.assertIn(reason, opened["source_only"])
                    self.assertNotIn("html", opened)
                    self.assertNotIn("fields", opened)
                    self.assertNotIn("identify", json.dumps(opened))
                    draft = {
                        "target": 0,
                        "revision": opened["revision"],
                        "overrides": EDIT,
                    }
                    for action in ("preview", "review", "save"):
                        proof = {"digest": "0" * 64} if action == "save" else {}
                        refusal = api(url, action, **draft, **proof, status=409)
                        self.assertIn(reason, json.loads(refusal)["error"])
                self.assertEqual(self.source.read_bytes(), source)
                self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_project_keeps_namesakes_distinct_and_honors_exports(self):
        self.source.write_bytes(TRIPWIRE)
        copy = self.project / "other.py"
        copy.write_bytes(
            TRIPWIRE.replace(b"weight", b"volume") + b"\ndef _private(): pass\n"
        )
        shadow = self.project / "hug_studio.py"
        shadow.write_bytes(b"__all__ = []\n" + TRIPWIRE)
        if DIRECT:
            command = [
                Path(DIRECT).resolve(),
                "--project",
                self.project,
                "--hug",
                HUG,
                *protocol_args(),
            ]
        else:
            command = [HUG, "design", "."]
        with server(self.project, *command, "--no-open", python=sys.executable) as url:
            project = api(url, "project")
            self.assertEqual(project["version"], 1)
            self.assertEqual(
                [(t["file"], t["name"]) for t in project["targets"]],
                [("file.py", NAME), ("other.py", NAME)],
            )
            for index, key in enumerate(("weight", "volume")):
                opened = api(url, "open", target=index)
                self.assertEqual(opened["fields"][0]["name"], key)
            api(url, "open", target=2, status=409)
            api(url, "open", target=0, file="other.py", status=400)
        self.assertCountEqual(self.project.iterdir(), [self.source, copy, shadow])

    def test_only_local_authenticated_requests_can_read_the_project(self):
        self.source.write_bytes(TRIPWIRE)
        with self.designer() as url:
            headers = {
                "Content-Type": "application/json",
                "X-GuiBuilder": url.fragment,
                "Origin": f"http://{url.netloc}",
            }
            for changed in (
                {"Host": "example.invalid"},
                {"Origin": "https://example.invalid"},
                {"Origin": "null"},
                {"X-GuiBuilder": "unrelated"},
            ):
                data, _ = request(
                    url, "/api", b'{"op":"project"}', headers | changed, 403
                )
                self.assertNotIn(NAME, data)
            for key in ("Origin", "X-GuiBuilder"):
                missing = headers.copy()
                del missing[key]
                request(url, "/api", b'{"op":"project"}', missing, 403)
            self.assertEqual(api(url, "project")["targets"][0]["name"], NAME)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_denial_discards_body_without_parsing_or_waiting_forever(self):
        self.source.write_bytes(TRIPWIRE)
        with self.designer() as url:
            # Send headers and body separately. The denial must be readable,
            # even for invalid JSON, and the next request must still work.
            conn = HTTPConnection(url.hostname, url.port, timeout=5)
            try:
                for data in (b'{"op":"project"}', b"not json"):
                    conn.putrequest("POST", "/api")
                    conn.putheader("Content-Length", str(len(data)))
                    conn.endheaders()
                    conn.send(data)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 403)
                    self.assertEqual(response.read(), b"")
                conn.putrequest("POST", "/api")
                conn.putheader("Content-Length", "12")
                conn.endheaders()
                self.assertEqual(api(url, "project")["targets"][0]["name"], NAME)
                denied = conn.getresponse()
                self.assertEqual(denied.status, 403)
                self.assertEqual(denied.read(), b"")
            finally:
                conn.close()
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_reject_private_behavioral_and_invalid_designs_without_writes(self):
        self.source.write_bytes(TRIPWIRE)
        with self.designer() as url:
            revision = api(url, "open", target=0)["revision"]
            for overrides in (
                {"handler": "canary"},
                {"fields": {"_actor": {"label": "canary"}}},
                {"fields": {"weight": {"label": "canary\nline"}}},
                {"order": ["weight"]},
                {"order": ["weight", "weight"]},
            ):
                for op in ("preview", "review"):
                    message = api(
                        url,
                        op,
                        status=409,
                        target=0,
                        revision=revision,
                        overrides=overrides,
                    )
                    self.assertNotIn("canary", message)
        self.assertEqual(list(self.project.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)

    def test_review_binds_exact_edit_and_disk_revision(self):
        self.source.write_bytes(TRIPWIRE)
        with self.designer() as url:
            opened = api(url, "open", target=0)
            draft = {"target": 0, "revision": opened["revision"], "overrides": EDIT}
            review = api(url, "review", **draft)
            save = {**draft, "digest": review["digest"]}
            altered = {**save, "overrides": {"button": "Changed after review"}}
            api(url, "save", status=409, **altered)
            self.assertFalse(self.settings.exists())
            external = b'# From a text editor\n[calculate_shipping]\nbutton = "Other"\n'
            self.settings.write_bytes(external)
            api(url, "save", status=409, **save)
            self.assertEqual(self.settings.read_bytes(), external)
            new = api(url, "open", target=0)
            self.assertEqual(new["overrides"], {"button": "Other"})
            self.assertNotEqual(new["revision"], opened["revision"])
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_writer_stays_inert_through_review_save_and_reopen(self):
        self.source.write_bytes(TRIPWIRE)
        reopened = self.save()
        self.assertNotIn("canary", json.dumps(reopened))
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_saved_edits_change_only_the_live_form(self):
        baseline = self.contract()
        original = self.live_form()
        self.save()
        if RUNTIME != sys.executable:
            missing = self.hug("design", NAME, "--no-open", python=RUNTIME, status=2)
            self.assertIn("hug studio is optional.", missing)
            self.assertIn("hug[native,studio]", missing)
            self.assertIn("hug[studio] for --web", missing)
            self.assertIn("hug_studio", missing)
        self.assertEqual(
            self.inspect()["presentation"]["button"],
            {"source": self.settings.name, "value": "Get quote"},
        )
        edited = self.live_form()
        self.assertLess(
            edited.index('name="international"'), edited.index('name="weight"')
        )
        for text in ("Weight (kg)", "Include packaging.", ">Get quote</button>"):
            self.assertIn(text, edited)
        self.assertEqual(self.contract(), baseline)
        self.settings.unlink()
        self.assertEqual(self.live_form(), original)
        self.assertEqual(self.contract(), baseline)
        self.assertEqual(self.source.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()

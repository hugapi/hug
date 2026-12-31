"""Run with the selected beta interpreter via python -IB flutter/test_runtime.py."""

import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import chdir
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

RUNTIME = Path(__file__).with_name("runtime.py").resolve()
SHARED_WORKSHOP = """from dataclasses import dataclass
from pathlib import Path

import hug


@dataclass
class Entry:
    material: str
    author: str


entries = hug.store.sqlite("workshop.sqlite3").collection("entries", Entry)


def identify(request):
    actor = {"Test A": "Kim", "Test B": "Jo"}.get(request.authorization)
    if actor is None or Path(actor + ".revoked").exists():
        raise PermissionError
    return actor


def record(material: str, *, _actor):
    entries.add(Entry(material, _actor))


def correct(entry: int, revision: int, replacement: str, *, _actor):
    try:
        entries.update(entry, revision, material=replacement, author=_actor)
    except hug.store.Conflict:
        raise hug.InputError("replacement", "Refresh and review the current entry.")


def recent(cursor=None, limit=1, *, _actor):
    return entries.snapshots(cursor, limit).map(lambda item: {
        "entry": item.id, "revision": item.revision,
        "material": item.record.material, "author": item.record.author,
    })


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    add, edit = hug.form(record), hug.form(correct)
    return hug.column(
        hug.heading("Workshop for " + _actor),
        add,
        hug.table(
            recent, page_size=1, columns=["entry", "revision", "material", "author"],
            refresh_on=(add.success, edit.success),
            edit=edit.from_row(identity="entry", revision="revision",
                               fields={"replacement": "material"}),
        ),
        edit,
    )
"""
TOOLS = '''from pathlib import Path
Path("imported").touch()

def quote(weight: float, international: bool = False):
    """Calculate postage."""
    with Path("calls").open("a") as log:
        print(weight, international, file=log)
    if weight < 0:
        raise RuntimeError("private-canary")
    return weight * (4.5 if international else 1.25)

def sum(a: int, b: int):
    return a + b
'''
OPEN = {"action": "open"}
QUOTE = {
    "action": "submit",
    "id": "quote",
    "values": {"weight": "10", "international": True},
}


class ExplorerPipe(unittest.TestCase):
    def test_stop_interrupts_the_pending_call_and_preserves_reply_order(self):
        pipe = runpy.run_path(str(RUNTIME))["_explorer_pipe"]
        running = threading.Event()
        stopped = threading.Event()

        class Client:
            stdin = io.BytesIO()
            stdout = io.BytesIO(
                b'hug:1 {"action":"workspace","request":{"op":"call"}}\n'
                b'hug:1 {"action":"workspace","request":{"op":"stop"}}\n'
            )

            def respond(self, message):
                if message["request"]["op"] == "stop":
                    started = running.wait(2)
                    stopped.set()
                    return {"stopped": started}
                running.set()
                return {"interrupted": stopped.wait(2)}

        client = Client()
        self.assertTrue(pipe(client, client, 65536))
        self.assertEqual(
            list(map(json.loads, client.stdin.getvalue().splitlines())),
            [{"interrupted": True}, {"stopped": True}],
        )


class InstalledBridge(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "file.py"
        self.source.write_text(TOOLS, encoding="utf-8")
        self.calls = self.root / "calls"
        # Serve an inert index. The transport test needs no Flutter SDK or built client.
        client = self.root / ".client"
        (client / "build/web").mkdir(parents=True)
        (client / "build/web/index.html").write_text("Test", encoding="utf-8")
        shutil.copyfile(RUNTIME, client / "runtime.py")
        self.command = [
            sys.executable,
            "-IB",
            client / "runtime.py",
            "--web",
            "--no-open",
        ]

    def refuse(self, target, source):
        self.source.write_text(source, encoding="utf-8")
        run = subprocess.run(
            [*self.command, target],
            cwd=self.root,
            capture_output=True,
            timeout=8,
            check=False,
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, b"")
        self.assertTrue(run.stderr)
        self.refusal = run.stderr.decode()
        self.assertNotIn(b"private-canary", run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)
        self.assertFalse(self.calls.exists())

    def start(self, target):
        url = self.root / "url"
        self.errors = self.root / "stderr"
        with url.open("wb") as output, self.errors.open("wb") as err:
            process = subprocess.Popen(
                [*self.command, target], cwd=self.root, stdout=output, stderr=err
            )
        self.addCleanup(self.stop, process)
        deadline = time.monotonic() + 8
        while not url.stat().st_size:
            if process.poll() is not None or time.monotonic() > deadline:
                self.fail("No loopback session started")
            time.sleep(0.02)
        location = urlsplit(url.read_text().strip())
        self.assertEqual(location.hostname, "127.0.0.1")
        self.assertTrue(location.fragment)
        self.port = location.port
        self.headers = {
            "Origin": f"http://{location.netloc}",
            "Content-Type": "application/json",
            "X-Hug-Session": location.fragment,
        }

    def stop(self, process):
        process.terminate()
        process.wait(timeout=5)
        log = self.errors.read_bytes()
        self.assertNotIn(b"private-canary", log)
        self.assertNotIn(b"Traceback", log)

    def send(self, message, *, status=200, headers=None):
        payload = (
            message if isinstance(message, bytes) else json.dumps(message).encode()
        )
        conn = HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            conn.request(
                "POST", "/session", payload, {**self.headers, **(headers or {})}
            )
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertNotIn(b"private-canary", body)
            if status == 200:
                return json.loads(body)
            self.assertEqual(body, b"")
        finally:
            conn.close()

    def test_script_requires_a_deliberate_submission(self):
        self.source.write_text("""from pathlib import Path
with Path("calls").open("a") as calls:
    print("one", file=calls)
if Path("fail").exists():
    raise RuntimeError("private-canary")
print("Hello, world!")
""")
        self.start("file.py")
        for _ in range(2):
            form = self.send(OPEN)["root"]
            self.assertEqual(form["button"], "Run")
            self.assertEqual(form["fields"], [])
            self.assertFalse(self.calls.exists())
        message = {"action": "submit", "id": form["id"], "values": {}}
        self.assertEqual(self.send(message)["result"], "Hello, world!\n")
        failure = self.root / "fail"
        failure.touch()
        self.assertIn("error", self.send(message))
        failure.unlink()
        self.assertEqual(self.send(message)["result"], "Hello, world!\n")
        self.assertEqual(self.calls.read_text(), "one\n" * 3)

    def test_page_heading_levels_reach_the_client(self):
        self.source.write_text("""import hug
@hug.page("/")
def home():
    return hug.column(hug.heading("Home"), hug.text("Intro"), hug.heading("Detail", level=6))
""")
        self.start("file.py")
        self.assertEqual(
            self.send(OPEN)["root"]["children"],
            [
                {"kind": "heading", "text": "Home", "level": 1},
                {"kind": "text", "text": "Intro"},
                {"kind": "heading", "text": "Detail", "level": 6},
            ],
        )

    def test_appearance_reaches_only_the_current_public_scope(self):
        self.source.write_text("""import hug
@hug.page("/")
def home():
    return hug.column(hug.heading("Home"),hug.link("Browse", "/tools"))
@hug.page("/tools")
def tools():
    return hug.heading("Tools")
""")
        (self.root / "hug.layout.toml").write_text("""[appearance.project]
version = 1
rules = { shared = { accent="#123456" } }
[appearance."file.py:home"]
version = 1
rules = { narrow = { scale=120 } }
[appearance."file.py:tools"]
version = 1
rules = { web = { radius=4 } }
""")
        self.start("file.py")
        opened = self.send(OPEN)
        self.assertEqual(
            [l["scope"] for l in opened["root"]["appearance"]],
            ["project", "file.py:home"],
        )
        self.assertNotIn("file.py:tools", str(opened))

    def test_contextual_launch_rechecks_review_and_only_focuses_visible_inputs(self):
        from hug._flutter_project import catalog

        with chdir(self.root):
            review = catalog("file")["module_review"]
        self.command.extend(
            ["--project-review", review, "--focus-tool", "sum", "--focus-field", "b"]
        )
        self.refuse("file.py", TOOLS + "# changed")
        self.assertFalse((self.root / "imported").exists())
        self.command[-1] = "_private"
        self.refuse("file.py", TOOLS)
        self.assertIn("public input", self.refusal)
        self.command[-1] = "b"
        self.start("file.py")
        first, second = self.send(OPEN)["root"]["children"]
        self.assertNotIn("initial_path", first)
        self.assertEqual(second["initial_field"], "b")
        self.assertFalse(self.calls.exists())

    def test_focus_without_review_never_imports(self):
        self.command.extend(["--focus-tool", "quote"])
        self.refuse("file.py", TOOLS)
        self.assertFalse((self.root / "imported").exists())

    def test_rows_preserve_order_and_reject_invalid_or_private_fields(self):
        self.source.write_text("""from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
import hug

@dataclass
class Cut:
    name: str
    count: Annotated[int, hug.Range(ge=1)]
    polish: bool = False
    note: str | None = None

def record(cuts: list[Cut]):
    Path('calls').touch()
    return '|'.join(f'{c.name},{c.count},{c.polish},{c.note}' for c in cuts)
""")
        self.start("file.py")
        form = self.send(OPEN)["root"]
        (field,) = form["fields"]
        self.assertEqual(field["kind"], "records")
        self.assertEqual(field["max_items"], 32)
        self.assertEqual(field["item_fields"][1]["kind"], "int")
        rows = [
            {"name": "A", "count": "2", "polish": True, "note": None},
            {"name": "B", "count": "0", "note": "007"},
        ]
        message = {"action": "submit", "id": form["id"], "values": {"cuts": rows}}
        self.assertIn("cuts[1].count", self.send(message)["errors"])
        rows[1]["count"] = "3"
        rows[1]["_hidden"] = "attack"
        self.assertIn("error", self.send(message))
        del rows[1]["_hidden"]
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(message)["result"], "A,2,True,None|B,3,False,007")

    def test_success_destination_requires_the_writer_and_keeps_access_boundaries(self):
        source = """from pathlib import Path
import hug

def save(amount: int):
    with Path("calls").open("a") as f:
        print(amount,file=f)

@hug.page("/")
def home():
    return hug.form(save,navigate_on_success="/history")

@hug.page("/history")
def history():
    Path("visited").touch()
    return hug.text("Recent")

def identify(request):
    raise PermissionError
"""
        self.refuse(
            "file.py",
            source.replace(
                '@hug.page("/history")',
                '@hug.page("/history", provide={"_actor": identify})',
            )
            .replace("def history():", "def history(*, _actor):")
            .replace(
                "import hug", "import hug\ndef identify(request): raise PermissionError"
            ),
        )
        self.refuse(
            "file.py",
            source.replace(
                'navigate_on_success="/history"', 'navigate_on_success="/missing"'
            ),
        )
        self.source.write_text(source)
        self.start("file.py")
        page = self.send(OPEN)
        view = page["navigation"]["view"]
        go = {"action": "navigate", "path": "/history", "view": view}
        self.assertIn("error", self.send(go))
        submit = {
            "action": "submit",
            "id": "save",
            "view": view,
            "values": {"amount": "bad"},
        }
        self.assertNotIn("next_page", self.send(submit))
        self.assertFalse(self.calls.exists())
        self.assertIn("error", self.send(go))
        submit["values"]["amount"] = "10"
        self.assertEqual(self.send(submit)["next_page"], "/history")
        self.assertFalse((self.root / "visited").exists())
        self.assertEqual(self.send(go)["root"]["text"], "Recent")
        self.assertIn("error", self.send(submit))
        self.assertEqual(self.calls.read_text(), "10\n")

    def test_form_appearance_and_prompt(self):
        (self.root / "hug.layout.toml").write_text("""[appearance."file.py"]
version = 1
rules = { "web+narrow" = { scale=140 } }
[visual."file.py"]
version = 1
forms = { "file.py:quote" = {confirmation="Get quote?",focus_on_success="weight",clear_on_success=["weight"]} }
""")
        self.start(".")
        root = self.send(OPEN)["root"]
        self.assertEqual(root["appearance"][0]["rules"]["web+narrow"]["scale"], 140)
        self.assertEqual(root["children"][0]["confirmation"], "Get quote?")
        self.assertEqual(root["children"][0]["focus_on_success"], "weight")
        self.assertFalse(self.calls.exists())

    def test_declared_reader_reuses_validated_literal_filters(self):
        self.source.write_text("""from dataclasses import dataclass
from typing import Literal
import hug

@dataclass
class Note:
    station: str

_rows = []

def save(note: Note):
    _rows.append(note)

def recent(*, station: Literal["Any","Lathe","Bench"]="Bench") -> list[Note]:
    with open("calls", "a") as f:
        print(station, file=f)
    return [row for row in _rows if station=="Any" or row.station==station]

hug.refresh(recent, after=save)
""")
        self.start(".")
        form, table = self.send(OPEN)["root"]["children"]
        self.assertFalse(self.calls.exists())
        self.assertEqual(table["refresh"], form["id"])
        self.assertEqual(
            table["filters"],
            [
                {
                    "name": "station",
                    "label": "Station",
                    "choices": ["Any", "Lathe", "Bench"],
                    "default": "Bench",
                }
            ],
        )
        read = {"action": "read", "id": "recent"}
        for filters in (
            {"station": "unknown"},
            {"_actor": "x"},
            {"station": None},
            {"station": False},
        ):
            self.assertIn("error", self.send(dict(read, filters=filters)))
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(read)["rows"], [])
        submit = {"action": "submit", "id": "save", "values": {"note.station": "Lathe"}}
        self.assertIn("result", self.send(submit))
        self.assertEqual(self.send(read)["rows"], [])
        self.assertEqual(
            self.send(dict(read, filters={"station": "Lathe"}))["rows"], [["Lathe"]]
        )
        self.assertEqual(
            self.calls.read_text().splitlines(), ["Bench", "Bench", "Lathe"]
        )

    def test_declared_reader_is_separate_from_saving_and_never_replays(self):
        self.source.write_text("""from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Note:
    subject: str
    _internal: str = "private-canary"

_notes = hug.store.sqlite("notes.db").collection("notes", Note)

def add(note: Note):
    _notes.add(note)

def recent() -> list[Note]:
    with open("calls", "a") as log:
        log.write("r")
    if Path("broken").exists():
        raise RuntimeError("private-canary")
    return list(_notes.recent().items)

hug.refresh(recent, after=add)
""")
        self.start(".")
        form, table = self.send(OPEN)["root"]["children"]
        self.assertFalse(self.calls.exists())
        self.assertEqual(table["refresh"], form["id"])
        read = {"action": "read", "id": "recent"}
        self.assertEqual(self.send(read)["rows"], [])
        self.assertEqual(self.calls.read_text(), "r")
        submit = {"action": "submit", "id": "add", "values": {"note.subject": "Clamp"}}
        self.assertEqual(self.send(submit), {"result": "Saved."})
        self.assertEqual(self.calls.read_text(), "r")
        broken = self.root / "broken"
        broken.touch()
        self.assertIn("error", self.send(read))
        self.assertEqual(self.calls.read_text(), "rr")
        broken.unlink()
        self.assertEqual(self.send(read)["rows"], [["Clamp"]])
        self.assertEqual(self.calls.read_text(), "rrr")

    def test_activity_forms_share_records_and_keep_local_wall_time(self):
        self.source.write_text("""from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
import hug
Positive = Annotated[int, hug.Range(ge=0)]
FamilyMember = Literal["Alex","Sam"]
@dataclass
class Activity:
    name: str
    added_by: FamilyMember
    added_on: datetime
    description: str = ""
    timed_minutes: Positive = 0
    repeats_every_minutes: Positive = 0
    alarm: bool = False
@dataclass
class Event:
    activity: Activity
    completed_by: FamilyMember
    started: datetime
    completed: datetime
    notes: str = ""
_activities: list[Activity] = []
def activities() -> list[Activity]:
    return _activities
def create_activity(activity: Activity):
    _activities.append(activity)
""")
        self.start(".")
        forms = self.send(OPEN)["root"]["children"]
        self.assertEqual([f["id"] for f in forms], ["activities", "create_activity"])
        fields = forms[1]["fields"]
        self.assertEqual(len(fields), 7)
        self.assertEqual(fields[1]["choices"], ["Alex", "Sam"])
        self.assertEqual(fields[2]["kind"], "datetime")
        self.assertEqual(fields[6]["kind"], "bool")
        values = {
            "activity.name": "Walk",
            "activity.added_by": "Sam",
            "activity.added_on": "2026-12-26T12:30",
            "activity.timed_minutes": "0",
        }

        def submit(**changes):
            return self.send(
                {
                    "action": "submit",
                    "id": "create_activity",
                    "values": values | changes,
                }
            )

        read = {"action": "read", "id": "activities"}
        self.assertEqual(forms[0]["refresh"], "create_activity")
        for field, invalid in [
            ("activity.added_by", "unknown"),
            ("activity.timed_minutes", "-1"),
        ]:
            self.assertIn(field, submit(**{field: invalid})["errors"])
        self.assertEqual(self.send(read)["rows"], [])
        self.assertEqual(submit(), {"result": "Saved."})
        self.assertEqual(
            self.send(read)["rows"],
            [["Walk", "Sam", "2026-12-26T12:30:00", "", "0", "0", "No"]],
        )

    def test_generated_timestamp_auto_table_only_reads_the_projected_list(self):
        self.source.write_text("""from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal
import hug
Positive = Annotated[int, hug.Range(ge=0)]
FamilyMember = Literal["Alex","Sam"]
@dataclass
class Activity:
    name: str
    added_by: FamilyMember
    added_time: datetime = field(init=False)
    description: str = ""
    timed_minutes: Positive = 0
    repeats_every_minutes: Positive = 0
    alarm: bool = False
    def __post_init__(self):
        self.added_time = datetime.now()

@dataclass
class Event:
    activity: Activity
    completed_by: FamilyMember
    started: datetime
    completed: datetime
    notes: str = ""
_activities: list[Activity] = []
def activities() -> list[Activity]:
    return _activities
def create_activity(activity: Activity):
    _activities.append(activity)

""")
        self.start(".")
        table, form = self.send(OPEN)["root"]["children"]
        self.assertEqual(table["kind"], "table")
        self.assertTrue(table["automatic"])
        self.assertEqual(table["refresh"], form["id"])
        self.assertEqual(len(form["fields"]), 6)
        self.assertNotIn("activity.added_time", [f["name"] for f in form["fields"]])
        self.assertEqual(table["columns"][2], "Added Time")
        read = {"action": "read", "id": "activities"}
        self.assertEqual(self.send(read), {"rows": []})

        def create(name, **changes):
            return self.send(
                {
                    "action": "submit",
                    "id": "create_activity",
                    "values": {
                        "activity.name": name,
                        "activity.added_by": "Sam",
                        **changes,
                    },
                }
            )

        self.assertIn(
            "error", create("forged", **{"activity.added_time": "2000-01-01"})
        )
        self.assertEqual(self.send(read), {"rows": []})
        for index in range(11):
            self.assertIn("result", create(f"Walk {index}"))
        first = self.send(read)
        self.assertEqual(len(first["rows"]), 10)
        self.assertEqual(first["rows"][0][:2], ["Walk 10", "Sam"])
        self.assertRegex(first["rows"][0][2], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertEqual(first["rows"][0][3:], ["", "0", "0", "No"])
        older = self.send(read | {"page": first["next"]})
        self.assertEqual(older["rows"][0][0], "Walk 0")
        self.assertNotIn("next", older)

    def test_reader_with_effects_is_a_manual_table_and_hides_private_fields(self):
        self.source.write_text("""from dataclasses import dataclass
from pathlib import Path
@dataclass
class Entry:
    name: str
    _secret: str = "private-canary"
_entries = []
def entries() -> list[Entry]:
    Path("calls").touch()
    return _entries
def save(entry: Entry):
    _entries.append(entry)
""")
        self.start(".")
        reader, writer = self.send(OPEN)["root"]["children"]
        self.assertEqual(reader["kind"], "form")
        self.assertIn(
            "result",
            self.send(
                {
                    "action": "submit",
                    "id": writer["id"],
                    "values": {"entry.name": "Blue"},
                }
            ),
        )
        self.assertIn("error", self.send({"action": "read", "id": reader["id"]}))
        self.assertFalse(self.calls.exists())
        reply = self.send({"action": "submit", "id": reader["id"], "values": {}})
        self.assertEqual(reply["records"], {"columns": ["Name"], "rows": [["Blue"]]})
        self.assertTrue(self.calls.exists())

    def test_timestamp_annotation_needs_class_instead_of_module_or_factory(self):
        for annotation in (
            "datetime",
            "datetime.datetime.now",
            "datetime.datetime.now()",
        ):
            self.refuse(
                ".",
                f"""from dataclasses import dataclass
import datetime
@dataclass
class Entry:
    added_time: {annotation}
def entries() -> list[Entry]:
    return []
""",
            )
            self.assertIn(
                "result[].added_time: annotate with the datetime class", self.refusal
            )

    def test_bad_result_reports_public_field_before_dispatch(self):
        self.refuse(
            ".",
            """from dataclasses import dataclass
@dataclass
class Entry:
    owner: complex
def entries() -> list[Entry]:
    raise AssertionError("private-canary")
""",
        )
        self.assertIn("file.py:entries", self.refusal)
        self.assertIn("result[].owner", self.refusal)

    def test_missing_name_reports_line_without_values(self):
        self.source.write_text("def entries(): return _missing\n")
        self.start(".")
        self.assertIn(
            "error", self.send({"action": "submit", "id": "entries", "values": {}})
        )
        self.assertIn("entries at line 1", self.errors.read_text())
        self.assertNotIn("_missing", self.errors.read_text())

    def test_local_clock_fields_use_the_worker_before_invocation(self):
        self.source.write_text(
            """from datetime import date, time, datetime
from pathlib import Path
def event(day: date, at: time, happened: datetime):
    Path('calls').touch()
    return [day.isoformat(),at.isoformat(),happened.isoformat()]
"""
        )
        self.start("event")
        fields = self.send(OPEN)["root"]["fields"]
        self.assertEqual([f["kind"] for f in fields], ["date", "time", "datetime"])
        values = {
            "day": "2028-02-29",
            "at": "09:30:05.125",
            "happened": "2028-02-29T12:00",
        }
        result = {"action": "submit", "id": "event", "values": values}
        for name, value in (
            ("day", "2027-02-29"),
            ("at", "25:00"),
            ("happened", "2028-02-29T12:00Z"),
        ):
            reply = self.send({**result, "values": {**values, name: value}})
            self.assertIn(name, reply["errors"])
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            json.loads(self.send(result)["result"]),
            ["2028-02-29", "09:30:05.125000", "2028-02-29T12:00:00"],
        )
        self.assertTrue(self.calls.exists())

    def test_duplicate_session_credential_does_not_authorize_a_write(self):
        self.start("quote")
        conn = HTTPConnection("127.0.0.1", self.port, timeout=4)
        self.addCleanup(conn.close)
        payload = json.dumps(QUOTE).encode()
        conn.putrequest("POST", "/session")
        for name, value in self.headers.items():
            conn.putheader(name, value)
        conn.putheader("X-Hug-Session", "other")
        conn.putheader("Content-Length", len(payload))
        conn.endheaders(payload)
        self.assertEqual(conn.getresponse().status, 403)
        self.assertFalse(self.calls.exists())

    def test_journal_refreshes_after_either_writer_and_denies_stale_edits(self):
        import hug

        if not hasattr(hug, "Range"):
            self.skipTest("This pinned worker predates range checks.")
        journal = RUNTIME.parent.parent / "examples/workshop/journal/file.py"
        shutil.copyfile(journal, self.source)
        self.start("file.py")
        _, add, table, _, edit = self.send(OPEN)["root"]["children"]
        self.assertEqual(table["refresh"].split(" "), [add["id"], edit["id"]])
        quantity = add["fields"][1]
        self.assertEqual(quantity["kind"], "int")
        self.assertIn("at least 1", quantity["hint"])

        def submit(form, **values):
            return self.send({"action": "submit", "id": form["id"], "values": values})

        def rows():
            return self.send({"action": "read", "id": table["id"]})["rows"]

        self.assertIn("quantity", submit(add, task="Cut", quantity="0")["errors"])
        self.assertEqual(rows(), [])
        self.assertIn("result", submit(add, task="Cut", quantity="1"))
        (first,) = rows()
        self.assertEqual(table["edit"]["id"], edit["id"])
        values = {k: first[index] for k, index in table["edit"]["fields"].items()}
        self.assertEqual(values, {"entry": "1", "revision": "1", "new_quantity": "1"})
        values["new_quantity"] = "4"
        self.assertIn("result", submit(edit, **values))
        (updated,) = rows()
        self.assertEqual(updated[0], first[0])
        self.assertEqual(updated[4], "4")
        self.assertIn("revision", submit(edit, **values)["errors"])
        self.assertEqual(rows(), [updated])

    def test_dotted_records_and_string_lists_bind_exactly_once(self):
        self.source.write_text(
            """from dataclasses import dataclass
from pathlib import Path
@dataclass
class Place:
    city: str
@dataclass
class Event:
    where: Place
    minutes: int
def reserve(event: Event, tags: list[str], notes: list[str] | None = None):
    with Path('calls').open('a') as f:
        print('called', file=f)
    return [event.where.city, event.minutes, tags, notes]
""",
            encoding="utf-8",
        )
        self.start("reserve")
        form = self.send(OPEN)["root"]
        city, minutes, tags, notes = form["fields"]
        self.assertEqual(city["label"], "Event · Where · City")
        self.assertEqual(minutes["name"], "event.minutes")
        self.assertEqual(tags["kind"], "strings")
        self.assertEqual(tags["max_items"], 128)
        self.assertTrue(notes["nullable"])
        inputs = {
            "event.where.city": "Cuenca",
            "event.minutes": "12",
            "tags": [],
            "notes": None,
        }

        def submit(**changes):
            return self.send(
                {"action": "submit", "id": "reserve", "values": inputs | changes}
            )

        self.assertIn("event.minutes", submit(**{"event.minutes": "bad"})["errors"])
        for invalid in [["a"] * 129, ["ok", 3], [None], [[]]]:
            self.assertIn("tags", submit(tags=invalid)["errors"])
        for invalid in [
            {"event": {"where": {"city": "Chile"}}},
            {"event._actor": "guest"},
            {"tags": "a"},
        ]:
            self.assertIn("error", submit(**invalid))
        self.assertFalse(self.calls.exists())
        self.assertEqual(json.loads(submit()["result"]), ["Cuenca", 12, [], None])
        values = ["first", "", "first", "  A, B\nC  "]
        self.assertEqual(
            json.loads(submit(tags=values, notes=[])["result"]),
            ["Cuenca", 12, values, []],
        )
        self.assertEqual(self.calls.read_text().splitlines(), ["called", "called"])

    def test_repeated_scalar_controls_preserve_container_and_bind_once(self):
        self.source.write_text(
            """from pathlib import Path
def measure(counts:tuple[int,...], sizes:list[float], flags:tuple[bool,...]):
    with Path("calls").open("a") as out:
        out.write("!")
    assert type(counts) is tuple and type(sizes) is list and type(flags) is tuple
    return [counts, sizes, flags]
""",
            encoding="utf-8",
        )
        self.start("measure")
        fields = self.send(OPEN)["root"]["fields"]
        for field in fields:
            self.assertEqual((field["kind"], field["max_items"]), ("strings", 128))
        self.assertIn("integer", fields[0]["hint"])

        def submit(**changes):
            values = {
                "counts": ["3", "2", "3"],
                "sizes": ["1.5"],
                "flags": ["false", "true"],
            }
            return self.send(
                {"action": "submit", "id": "measure", "values": values | changes}
            )

        for name, bad in (
            ("counts", ["3.1"]),
            ("counts", ["2"] * 129),
            ("sizes", ["NaN"]),
            ("flags", ["bad"]),
        ):
            self.assertIn(name, submit(**{name: bad})["errors"])
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            json.loads(submit()["result"]), [[3, 2, 3], [1.5], [False, True]]
        )
        self.assertEqual(self.calls.read_text(), "!")

    def test_dotted_record_does_not_authorize_private_or_unknown_inputs(self):
        for case in ("_actor: str", "value: Unknown", "token: str"):
            source = f"""from dataclasses import dataclass
from pathlib import Path
Path("imported").touch()
@dataclass
class Event:
    name: str
    {case}
def reserve(event: Event):
    return event.name
"""
            self.refuse("reserve", source)
            self.assertFalse((self.root / "imported").exists())

    def test_form_examples_project_only_reviewed_inputs_and_keep_numbers_exact(self):
        self.source.write_text(
            """import hug
from pathlib import Path

@hug.example(count=9007199254740993, flag=True).named("Large").returns(9135722268345)
def measure(count: int, flag: bool=False):
    Path("calls").touch()
    return count
""",
            encoding="utf-8",
        )
        (self.root / "file.measure.examples.json").write_text(
            '{"version":1,"cases":[{"id":"zero","inputs":{"count":0},'
            '"expectation":{"kind":"returns","value":123456789}}]}',
            encoding="utf-8",
        )
        self.start("file.py")
        form = self.send(OPEN)["root"]
        self.assertEqual(
            form["examples"],
            [
                {
                    "name": "Large",
                    "inputs": {"count": "9007199254740993", "flag": True},
                },
                {"name": "Example 2", "inputs": {"count": "0"}},
            ],
        )
        self.assertNotIn("9135722268345", json.dumps(form))
        self.assertNotIn("123456789", json.dumps(form))
        self.assertFalse(self.calls.exists())

    def test_stale_companion_withholds_entire_form_catalog(self):
        (self.root / "file.quote.examples.json").write_text(
            '{"version":1,"cases":[{"id":"old","inputs":{"mass":1},'
            '"name":"private-canary","expectation":{"kind":"input"}}]}',
            encoding="utf-8",
        )
        self.start("quote")
        self.assertNotIn("examples", self.send(OPEN)["root"])
        self.assertFalse(self.calls.exists())

    def test_correction_selection_is_not_authority(self):
        self.source.write_text(
            """from pathlib import Path
import hug

def recent():
    if Path("closed").exists():
        raise PermissionError("private-canary")
    return [{"item": "007", "version": 3, "label": "Oak", "other": "private-canary"}]

def revise(item: str, version: int, replacement: str):
    if item != "007" or version != 3 or Path("closed").exists():
        raise PermissionError("private-canary")
    Path("calls").write_text(replacement)

@hug.page("/")
def home():
    editor = hug.form(revise)
    return hug.column(hug.table(recent, columns=["version","label","item"],
        edit=editor.from_row(identity="item", revision="version",
                             fields={"replacement": "label"})), editor)
""",
            encoding="utf-8",
        )
        self.start("file.py")
        table, editor = self.send(OPEN)["root"]["children"]
        read = {"action": "read", "id": table["id"]}
        (row,) = self.send(read)["rows"]
        values = {k: row[index] for k, index in table["edit"]["fields"].items()}
        self.assertEqual(values, {"item": "007", "version": "3", "replacement": "Oak"})
        self.assertFalse(self.calls.exists())

        def submit(**change):
            return self.send(
                {"action": "submit", "id": editor["id"], "values": {**values, **change}}
            )

        for change in ({"item": "008"}, {"version": "4"}, {"_actor": "visitor"}):
            self.assertIn("error", submit(**change))
        self.assertFalse(self.calls.exists())
        self.assertIn("result", submit(replacement="Birch"))
        (self.root / "closed").touch()
        self.assertIn("error", submit(replacement="Maple"))
        self.assertNotIn("rows", self.send(read))
        self.assertEqual(self.calls.read_text(), "Birch")

    def test_protected_correction_cannot_survive_changed_mapping(self):
        self.source.write_text(
            """from pathlib import Path
import hug

def identify(request):
    if request.authorization != "Test member":
        raise PermissionError
    return "member"

def recent(*, _actor):
    return [{"entry": 1, "revision": 2, "title": "Birch", "notes": "Oak"}]

def revise(entry: int, revision: int, title: str, *, _actor):
    Path("calls").write_text(title)

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(revise)
    source = "notes" if Path("changed").exists() else "title"
    return hug.column(editor, hug.table(
        recent, columns=["entry", "revision", "title", "notes"],
        edit=editor.from_row(identity="entry", revision="revision", fields={"title": source})))
""",
            encoding="utf-8",
        )
        self.command.append("--sign-in")
        self.start("file.py")
        session = self.send({"action": "sign_in", "authorization": "Test member"})
        access = session["access"]
        read = {"action": "read", "id": "recent", "access": access}
        (row,) = self.send(read)["rows"]
        edit = session["root"]["children"][1]["edit"]
        values = {k: row[index] for k, index in edit["fields"].items()}
        self.assertEqual(values["title"], "Birch")
        (self.root / "changed").touch()
        reply = self.send(
            {"action": "submit", "id": edit["id"], "values": values, "access": access}
        )
        self.assertTrue(reply["denied"])
        self.assertTrue(self.send(read)["denied"])
        self.assertFalse(self.calls.exists())

    def test_filtered_pages_bind_public_defaults_and_placement_before_read(self):
        self.source.write_text(
            """from pathlib import Path
from typing import Literal
import hug

def books(*, cursor=None, limit=1, category: Literal["news","all"]="all",
          edition: Literal["print","audio"]="print", private="private-canary"):
    with Path("calls").open("a") as log:
        print(edition, category, bool(cursor), file=log)
    if Path("closed").exists():
        raise PermissionError(private)
    row = {"title": edition + " " + category, "private": private}
    return hug.Page([row], None if cursor else private)

@hug.page("/")
def home():
    def view(key):
        return hug.table(books, key=key, columns=["title"], page_size=1,
                         filters=["edition", "category"])
    return hug.column(view("first"), view("second"),
                      hug.table(books, key="plain", columns=["title"]))
"""
        )
        self.start("file.py")
        first, second, plain = self.send(OPEN)["root"]["children"]
        self.assertEqual(plain["filters"], [])
        self.assertEqual(
            first["filters"],
            [
                {
                    "name": "edition",
                    "label": "Edition",
                    "choices": ["print", "audio"],
                    "default": "print",
                },
                {
                    "name": "category",
                    "label": "Category",
                    "choices": ["news", "all"],
                    "default": "all",
                },
            ],
        )
        self.assertFalse(self.calls.exists())
        read = {"action": "read", "id": first["id"]}
        initial = self.send(read)
        self.assertEqual(initial["rows"], [["print all"]])
        old = {**read, "page": initial["next"]}
        chosen = {"category": "news", "edition": "audio"}
        filtered = self.send({**read, "filters": chosen})
        self.assertEqual(filtered["rows"], [["audio news"]])
        before = self.calls.read_text()
        for invalid in (
            {**old, "filters": chosen},
            {**old, "id": second["id"]},
            {**read, "id": plain["id"], "filters": chosen},
            *(
                {**read, "filters": values}
                for values in (
                    [],
                    None,
                    {"category": ""},
                    {"category": ["all"]},
                    {"edition": "book"},
                    {"cursor": "1"},
                    {"private": "public"},
                    {"_actor": "owner"},
                )
            ),
        ):
            self.assertIn("error", self.send(invalid))
        self.send(
            b'{"action":"read","id":"first","filters":{"category":"all","category":"news"}}',
            status=400,
        )
        self.assertEqual(self.calls.read_text(), before)
        self.assertEqual(
            self.send({**old, "filters": {"category": "all"}}),
            {"rows": [["print all"]]},
        )
        older = {
            **read,
            "filters": {"edition": "audio", "category": "news"},
            "page": filtered["next"],
        }
        self.assertEqual(self.send(older), {"rows": [["audio news"]]})
        (self.root / "closed").touch()
        self.assertIn("error", self.send(older))
        self.assertEqual(
            self.calls.read_text().splitlines(),
            [
                "print all False",
                "audio news False",
                "print all True",
                "audio news True",
                "audio news True",
            ],
        )

    def test_guard_rechecks_access_for_the_filtered_next_page(self):
        self.source.write_text(
            """from pathlib import Path
from typing import Literal
import hug

def identify(request):
    if request.authorization != "Member" or Path("revoked").exists():
        raise PermissionError
    return "reader"

def recent(*, _actor, category: Literal["All", "News"]="All"):
    with Path("calls").open("a") as log:
        print(_actor, category, file=log)
    return [{"title": category}, {"title": "private-canary"}]

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.table(recent, columns=["title"], filters=["category"], page_size=1)
"""
        )
        self.command.append("--sign-in")
        self.start("file.py")
        session = self.send({"action": "sign_in", "authorization": "Member"})
        read = {
            "action": "read",
            "id": session["root"]["id"],
            "access": session["access"],
            "filters": {"category": "News"},
        }
        page = self.send(read)
        self.assertEqual(page["rows"], [["News"]])
        (self.root / "revoked").touch()
        self.assertTrue(self.send({**read, "page": page["next"]})["denied"])
        self.assertEqual(self.calls.read_text().splitlines(), ["reader News"])

    def test_private_paging_handles_are_bounded_and_scoped_to_one_reader(self):
        self.source.write_text(
            """import hug
from pathlib import Path

def first(cursor=None, limit=1):
    with Path("calls").open("a") as log:
        print(cursor, file=log)
    if cursor is None:
        return hug.Page([{"title": "Latest"}], "private-canary")
    if cursor == "private-canary":
        return hug.Page([{"title": "Previous"}], None)
    raise AssertionError("untrusted cursor")

def second(cursor=None, limit=1):
    Path("other").touch()
    return hug.Page([], None)

@hug.page("/")
def home():
    return hug.column(
        hug.table(first, columns=["title"], page_size=1),
        hug.table(second, columns=["title"], page_size=1),
    )
"""
        )
        self.start("file.py")
        first, second = self.send(OPEN)["root"]["children"]
        read = {"action": "read", "id": first["id"]}
        page = self.send(read)
        self.assertEqual(page["rows"], [["Latest"]])
        self.assertNotEqual(page["next"], "private-canary")
        old = {**read, "page": page["next"]}
        self.assertIn("error", self.send({**old, "id": second["id"]}))
        self.assertIn("error", self.send({**old, "page": "private-canary"}))
        self.assertFalse((self.root / "other").exists())
        self.assertEqual(self.calls.read_text().splitlines(), ["None"])
        for _ in range(2):
            self.assertEqual(self.send(old), {"rows": [["Previous"]]})
        for _ in range(64):
            self.send(read)
        before = self.calls.read_bytes()
        self.assertIn("error", self.send(old))
        self.assertEqual(self.calls.read_bytes(), before)
        self.assertEqual(self.send(read)["rows"], [["Latest"]])

    def test_board_receipt_matches_a_single_public_row(self):
        shutil.copyfile(RUNTIME.parent.parent / "examples/board/board.py", self.source)
        self.start("file.py")
        _, form, table = self.send(OPEN)["root"]["children"]
        self.assertEqual(form["clear_on_success"], ["text"])
        self.assertEqual(form["focus_on_success"], "text")
        self.assertEqual(table["refresh"], form["id"])
        self.assertEqual(table["columns"], ["Created", "Text"])
        read = {"action": "read", "id": table["id"]}
        self.assertEqual(self.send(read), {"rows": []})
        post = {
            "action": "submit",
            "id": form["id"],
            "values": {"email": "private-canary@example.org", "text": "Hello"},
        }
        self.assertEqual(self.send(post), {"result": "Saved."})
        (row,) = self.send(read)["rows"]
        self.assertEqual(len(row), 2)
        self.assertEqual(row[1], "Hello")

    def test_optional_notes_distinguish_null_empty_and_false(self):
        self.source.write_text(
            "def event(notes: str | None = None, urgent: bool | None = None):\n"
            "    return [notes, urgent]\n"
        )
        self.start("file.py")
        root = self.send(OPEN)["root"]
        self.assertEqual([f["nullable"] for f in root["fields"]], [True, True])
        for notes, urgent in ((None, None), ("", False), ("note", True)):
            result = self.send(
                {
                    "action": "submit",
                    "id": "event",
                    "values": {"notes": notes, "urgent": urgent},
                }
            )
            self.assertEqual(json.loads(result["result"]), [notes, urgent])

    def test_stub_control_takes_precedence_over_text_fallback(self):
        self.source.write_text("def cost(weight): return weight * 1.25\n")
        self.source.with_suffix(".pyi").write_text(
            "def cost(weight: float) -> float: ...\n"
        )
        self.start("cost")
        (field,) = self.send(OPEN)["root"]["fields"]
        self.assertEqual(field["kind"], "float")
        self.assertNotIn("Python type unknown", field.get("hint") or "")
        reply = self.send(
            {"action": "submit", "id": "cost", "values": {"weight": "10"}}
        )
        self.assertEqual(reply, {"result": "12.5"})

    def test_named_adjacent_example_is_reviewed_before_import(self):
        source = """from pathlib import Path
import hug
Path("imported").touch()
@hug.example(weight=10, international=True).returns(45.0)
def quote(weight, international=False):
    Path("calls").touch()
    return weight * (4.50 if international else 1.25)
"""
        stub = self.source.with_suffix(".pyi")
        declaration = (
            "def quote(weight: float, international: bool = ...) -> float: ..."
        )
        stub.write_text(declaration.replace("weight", "mass"))
        self.refuse("quote", source)
        stub.write_text(declaration)
        self.refuse("file.py", source)
        self.refuse("quote", source.replace("weight=10", "weight='wrong'"))
        self.refuse("quote", source.replace("@hug.example", "@unknown\n@hug.example"))
        self.refuse("quote", source + '\n@hug.get("/")\ndef other(): pass\n')
        self.assertFalse((self.root / "imported").exists())
        self.source.write_text(source)
        self.start("file.py:quote")
        form = self.send(OPEN)["root"]
        self.assertEqual([f["kind"] for f in form["fields"]], ["float", "bool"])
        self.assertEqual(form["examples"][0]["inputs"], QUOTE["values"])
        self.assertFalse(self.calls.exists())
        self.assertIn("errors", self.send({**QUOTE, "values": {"weight": "bad"}}))
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(QUOTE), {"result": "45.0"})

    def test_named_stub_form_loads_only_typed_example_inputs(self):
        self.source.write_text(
            "from pathlib import Path\n"
            'def cost(weight):\n    Path("calls").touch()\n    return weight * 1.25\n'
        )
        self.source.with_suffix(".pyi").write_text(
            "def cost(weight: float) -> float: ...\n"
        )
        (self.root / "file.cost.examples.json").write_text(
            '{"version":1,"cases":[{"id":"small","name":"Sample",'
            '"inputs":{"weight":2.25},"expectation":{"kind":"returns","value":913572}}]}'
        )
        self.start("cost")
        form = self.send(OPEN)["root"]
        self.assertEqual(
            form["examples"], [{"name": "Sample", "inputs": {"weight": "2.25"}}]
        )
        self.assertNotIn("913572", json.dumps(form))
        self.assertFalse(self.calls.exists())

    def test_named_form_reviews_both_bare_and_stubbed_inputs(self):
        self.source.write_text("def cost(weight, note): return [weight * 1.25, note]\n")
        self.source.with_suffix(".pyi").write_text(
            "def cost(weight: float, note): ...\n"
        )
        self.start("cost")
        weight, note = self.send(OPEN)["root"]["fields"]
        self.assertEqual(weight["kind"], "float")
        self.assertIn("Python type unknown", note.get("hint") or "")
        reply = self.send(
            {
                "action": "submit",
                "id": "cost",
                "values": {"weight": "10", "note": "001"},
            }
        )
        self.assertEqual(json.loads(reply["result"]), [12.5, "001"])

    def test_named_greeting_preserves_raw_text_and_missing_is_distinct(self):
        from hug import _worker

        if not hasattr(_worker, "selected_signature"):
            self.skipTest("This pinned worker predates named text forms.")
        self.source.write_text(
            """from pathlib import Path
def greeting(name):
    with Path("calls").open("a") as log:
        print(repr(name), file=log)
    return f"Hello {name}"
"""
        )
        self.start("greeting")
        root = self.send(OPEN)["root"]
        (field,) = root["fields"]
        self.assertEqual((field["name"], field["kind"]), ("name", "str"))
        self.assertIn("Python type unknown", field["hint"])

        def submit(**values):
            return self.send({"action": "submit", "id": "greeting", "values": values})

        self.assertIn("name", submit()["errors"])
        for bad in (None, True, 7):
            self.assertIn("error", submit(name=bad))
        self.assertFalse(self.calls.exists())
        values = ("Ada", "007", "  Ada  ", "")
        for value in values:
            self.assertEqual(submit(name=value), {"result": "Hello " + value})
        self.assertEqual(self.calls.read_text().splitlines(), list(map(repr, values)))

    def test_named_text_hint_survives_label_and_typed_sibling(self):
        from hug import _worker

        if not hasattr(_worker, "selected_signature"):
            self.skipTest("This pinned worker predates named text forms.")
        self.source.write_text(
            TOOLS + "\ndef greeting(name, times: int = 1): return [name, times]\n"
        )
        (self.root / "file.hug.toml").write_text(
            '[greeting.fields.name]\nlabel = "Recipient"\nhint = "Try Ada"\n'
        )
        self.start("file.py:greeting")
        name, times = self.send(OPEN)["root"]["fields"]
        self.assertEqual(name["label"], "Recipient")
        self.assertIn("Python type unknown", name["hint"])
        self.assertIn("Try Ada", name["hint"])
        self.assertEqual(times["kind"], "int")
        result = self.send(
            {
                "action": "submit",
                "id": "greeting",
                "values": {"name": "007", "times": "2"},
            }
        )
        self.assertEqual(json.loads(result["result"]), ["007", 2])
        self.assertFalse(self.calls.exists())

    def test_named_text_refuses_unreviewed_declarations_before_import(self):
        marker = 'from pathlib import Path\nPath("imported").touch()\n'
        greet = "def greeting(name): return name\n"
        for src in (
            "def greeting(name, _actor): pass",
            "def greeting(name, *args): pass",
            "def greeting(name, other: Unknown): pass",
            "def greeting(name, other=int('1')): pass",
            "def greeting(name, other: int=int('1')): pass",
            "def greeting(name): raise NotImplementedError()",
            "def greeting(name, values: list[str]): pass",
            "def greeting(token): pass",
            greet + "__all__ = []",
            greet + 'import hug\n@hug.get("/")\ndef _private(): pass',
        ):
            with self.subTest(source=src):
                self.refuse("greeting", marker + src)
                self.assertFalse((self.root / "imported").exists())
        for target in (".", "file.py"):
            self.refuse(target, marker + greet)
            self.assertFalse((self.root / "imported").exists())
        (self.root / "hug.layout.toml").write_text(
            '[modules."file.py"]\nhidden = ["file.py:greeting"]\n'
        )
        self.refuse("greeting", marker + greet)
        self.assertFalse((self.root / "imported").exists())

    def test_adaptive_tools(self):
        self.start(".")
        root = self.send(OPEN)["root"]
        self.assertEqual(root["kind"], "grid")
        forms = {f["id"]: f for f in root["children"]}
        self.assertEqual(set(forms), {"quote", "sum"})
        self.assertEqual(forms["quote"]["description"], "Calculate postage.")
        self.assertEqual(
            [f["kind"] for f in forms["quote"]["fields"]], ["float", "bool"]
        )
        self.assertFalse(self.calls.exists())
        invalid = self.send({**QUOTE, "values": {"weight": "1,25"}})
        self.assertEqual(set(invalid), {"errors", "error"})
        self.assertEqual(set(invalid["errors"]), {"weight"})
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(QUOTE), {"result": "45.0"})
        self.assertEqual(
            self.send({**QUOTE, "values": {"weight": "10"}}), {"result": "12.5"}
        )
        self.assertEqual(
            self.send(
                {"action": "submit", "id": "sum", "values": {"a": "12", "b": "8"}}
            ),
            {"result": "20"},
        )
        self.assertEqual(
            self.calls.read_text().splitlines(), ["10.0 True", "10.0 False"]
        )

    def test_named_selection_rejects_other_ids_bad_requests_and_unknown_actions(self):
        self.start("quote")
        root = self.send(OPEN)["root"]
        self.assertEqual((root["kind"], root["id"]), ("form", "quote"))
        for message in (
            None,
            [],
            {},
            {"action": "delete", "id": "quote"},
            {**QUOTE, "id": "sum", "values": {"a": "2", "b": "3"}},
            {**QUOTE, "action": "read"},
            {**QUOTE, "trust": True},
            {**QUOTE, "values": {"weight": "10", "_actor": "private-canary"}},
            {**QUOTE, "values": {"weight": 12}},
            {**QUOTE, "values": []},
        ):
            self.assertEqual(set(self.send(message)), {"error"})
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            set(self.send({**QUOTE, "values": {"weight": "-1"}})), {"error"}
        )
        self.assertEqual(self.calls.read_text().splitlines(), ["-1.0 False"])

    def test_browser_launch_restricted_bind_or_listen(self):
        for method in ("server_bind", "server_activate"):
            patch = f"""
import runpy, socketserver, sys
def blocked(self):
    raise PermissionError("private-canary")
socketserver.TCPServer.{method} = blocked
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name="__main__")
"""
            run = subprocess.run(
                [*self.command[:2], "-c", patch, *self.command[2:], "quote"],
                check=False,
                cwd=self.root,
                capture_output=True,
                timeout=8,
            )
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stdout, b"")
            self.assertIn(b"127.0.0.1", run.stderr)
            self.assertNotIn(b"private-canary", run.stderr)
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertFalse(self.calls.exists())

    def opener_failure(self, missing):
        patch = f"""
import os, runpy, subprocess, sys
os.environ.update(WORKSHOP_KIM="private-canary", BROWSER="custom", TZ="UTC")
original = subprocess.Popen
def launch(args, **options):
    if args[0] != "/usr/bin/xdg-open":
        return original(args, **options)
    env = options["env"]
    assert "WORKSHOP_KIM" not in env and "BROWSER" not in env
    assert env["TZ"] == "UTC" and env["PATH"].startswith("/usr/bin:/bin")
    if {missing}:
        raise FileNotFoundError("private-canary " + args[1])
    return original(["/bin/sh", "-c", 'echo private-canary "$1" >&2; exit 9', "test", args[1]], **options)
subprocess.Popen = launch
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        self.command = [*self.command[:2], "-c", patch, *self.command[2:-1]]
        self.source.write_text(
            'import os\nassert os.environ.get("WORKSHOP_KIM") == "private-canary"\n'
            + TOOLS
        )
        self.start("quote")
        deadline = time.monotonic() + 4
        while (
            "still running" not in self.errors.read_text()
            and time.monotonic() < deadline
        ):
            time.sleep(0.02)
        message = self.errors.read_text()
        self.assertIn("still running", message)
        self.assertNotIn(self.headers["X-Hug-Session"], message)
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(QUOTE), {"result": "45.0"})
        self.assertEqual(self.calls.read_text().splitlines(), ["10.0 True"])

    def test_browser_launch_missing_opener(self):
        self.opener_failure(True)

    def test_browser_launch_failed_opener(self):
        self.opener_failure(False)

    def test_desktop_launch_failure_and_post_dispatch_close(self):
        binary = self.root / ".client/build/linux/x64/release/bundle/hug_flutter"
        binary.parent.mkdir(parents=True)

        def launch(script):
            binary.write_text(script)
            binary.chmod(0o700)
            return subprocess.run(
                [*self.command[:3], "quote"],
                check=False,
                env={
                    **os.environ,
                    "DISPLAY": "private-canary",
                    "WORKSHOP_JO": "private-canary",
                    "BROWSER": "custom",
                    "TZ": "UTC",
                    "GTK_PATH": "/missing",
                },
                cwd=self.root,
                capture_output=True,
                timeout=8,
            )

        for script, guidance in (
            ("#!/missing/private-canary\n", b"executable permissions"),
            ("#!/bin/sh\necho private-canary >&2\nexit 4\n", b"graphical session"),
        ):
            run = launch(script)
            self.assertEqual(run.returncode, 2)
            self.assertIn(guidance, run.stderr)
            self.assertNotIn(b"private-canary", run.stderr)
            self.assertNotIn(bytes(self.root), run.stderr)
            self.assertFalse(self.calls.exists())
        closed = launch(
            "#!/bin/sh\n"
            '[ "$DISPLAY" = "private-canary" ] && [ "$TZ" = "UTC" ] || exit 8\n'
            '[ -z "$WORKSHOP_JO$BROWSER$GTK_PATH" ] || exit 9\n'
            f"echo 'hug:1 {json.dumps(QUOTE)}'\nread reply\nexit 4\n"
        )
        self.assertEqual(closed.returncode, 4)
        self.assertNotIn(b"Could not start", closed.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), ["10.0 True"])

    def shell_get(self, path, expected, **headers):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            self.assertEqual(response.status, expected)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            return response.read(), response.headers["Content-Type"]
        finally:
            connection.close()

    def test_private_shell_is_absent_from_unsigned_launch(self):
        shutil.copytree(
            RUNTIME.parent / "web/install", self.root / ".client/build/web/install"
        )
        self.start("quote")
        for path in ("/install/", "/install/index.html", "/install/app.webmanifest"):
            self.shell_get(path, 404, **{"X-Forwarded-Proto": "https"})
        self.assertFalse(self.calls.exists())

    def test_private_shell_assets_never_authorize_an_open(self):
        shutil.copytree(
            RUNTIME.parent / "web/install", self.root / ".client/build/web/install"
        )
        self.source.write_text(SHARED_WORKSHOP, encoding="utf-8")
        self.command.append("--sign-in")
        self.start("file.py")
        self.shell_get("/install/", 404, Host="unrelated.invalid")
        self.shell_get("/install/index.html", 404)
        page, _ = self.shell_get("/install/", 200)
        manifest, kind = self.shell_get("/install/app.webmanifest", 200)
        self.assertEqual(kind, "application/manifest+json")
        self.assertNotIn(self.headers["X-Hug-Session"].encode(), page + manifest)
        self.send(OPEN, status=403, headers={"X-Hug-Session": ""})
        self.assertEqual(self.send(OPEN), {"sign_in": "/"})

    def test_session_requires_local_origin_and_token(self):
        self.start("quote")
        for headers in (
            {"Host": "unrelated.invalid"},
            {"Origin": "null"},
            {"Origin": "https://unrelated.invalid"},
            {"X-Hug-Session": ""},
            {"X-Hug-Session": "wrong"},
            {"Content-Type": "text/plain"},
        ):
            self.send(QUOTE, status=403, headers=headers)
        self.send(b"{", status=400)
        self.send(b"x" * 65537, status=400)
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.send(QUOTE), {"result": "45.0"})

    def test_incomplete_save_refuses_before_import(self):
        for suffix in ("tmp", "recovery"):
            marker = self.root / (".guibuilder-" + "a" * 32 + "." + suffix)
            if suffix == "tmp":
                marker.touch()
            else:
                marker.mkdir()
            self.refuse("quote", TOOLS)
            self.assertFalse((self.root / "imported").exists())
            self.assertTrue(marker.exists())
            marker.rename(marker.with_suffix("." + suffix + ".reviewed"))

    def test_unresolved_name_never_imports(self):
        self.refuse("missing", TOOLS)
        self.assertFalse((self.root / "imported").exists())

    def test_dot_keeps_only_eligible_public_forms_and_ignores_build_outputs(self):
        for name in ("dist", "build", "node_modules", "__pycache__", "venv"):
            directory = self.root / name
            directory.mkdir()
            (directory / "other.py").write_text("def unfinished(", encoding="utf-8")
        (self.root / "venv/pyvenv.cfg").touch()
        self.source.write_text(
            TOOLS
            + """
def _helper(number: int): pass
def untyped(number): pass
def private(number: int, _account='private-canary'): pass
def placeholder(number: int): raise NotImplementedError()
def computed(number: int = int("12")): pass
def supported(numbers: list[str]): pass
def counts(numbers: list[int]): pass
def coordinates(values: tuple[float, ...]): pass
def unsupported(numbers: list[list[int]]): pass
""",
            encoding="utf-8",
        )
        self.start(".")
        tools = self.send(OPEN)["root"]["children"]
        self.assertEqual(
            [tool["id"] for tool in tools],
            ["quote", "sum", "supported", "counts", "coordinates"],
        )

    def test_explicit_file_can_recover_from_ambiguous_project(self):
        (self.root / "_other.py").write_text("def unfinished(", encoding="utf-8")
        shipping = (RUNTIME.parent.parent / "examples/shipping/file.py").read_text(
            encoding="utf-8"
        )
        self.refuse(
            ".", 'from pathlib import Path\nPath("imported").touch()\n' + shipping
        )
        self.assertFalse((self.root / "imported").exists())
        self.start("file.py")
        self.assertEqual(self.send(OPEN)["root"]["id"], "calculate_shipping")

    def test_hidden_services_block_implicit_and_named_imports(self):
        for action in (
            '@hug.get("/")\ndef _service(): pass',
            '@hug.cli("status")\ndef _status(): pass',
        ):
            for target in (".", "file.py", "quote"):
                with self.subTest(target=target, action=action):
                    self.refuse(target, TOOLS + "\nimport hug\n" + action + "\n")
                    self.assertFalse((self.root / "imported").exists())

    def test_hidden_or_unsupported_function_does_not_import_siblings(self):
        for source in (
            TOOLS + '\n__all__ = ["sum"]\n',
            TOOLS.replace("weight: float", "weight: Unknown"),
            TOOLS.replace("False):", "False, _secret=1):"),
        ):
            with self.subTest(signature=source.splitlines()[3]):
                self.refuse("quote", source)
                self.assertFalse((self.root / "imported").exists())

    def test_script_requirements_checked_before_any_import(self):
        for target in (".", "quote"):
            with self.subTest(target=target):
                self.refuse(
                    target, '# /// script\n# requires-python = ">=99"\n# ///\n' + TOOLS
                )
                self.assertFalse((self.root / "imported").exists())

    def test_layout_never_silently_restores_hidden_tools(self):
        (self.root / "hug.layout.toml").write_text(
            '[modules."file.py"]\nhidden = ["file.py:quote"]\n', encoding="utf-8"
        )
        self.refuse("quote", TOOLS)
        self.assertFalse((self.root / "imported").exists())
        self.start(".")
        self.assertEqual(self.send(OPEN)["root"]["id"], "sum")
        self.assertNotIn("result", self.send(QUOTE))
        self.assertFalse(self.calls.exists())

    def test_saved_layout_order_and_presentation(self):
        (self.root / "hug.layout.toml").write_text(
            '[modules."file.py"]\nlayout="sidebar"\norder=["file.py:sum"]\n',
            encoding="utf-8",
        )
        (self.root / "file.hug.toml").write_text(
            '[sum]\nresult_label="Total"\nwrap_result=false\n',
            encoding="utf-8",
        )
        self.start(".")
        model = self.send(OPEN)["root"]
        self.assertEqual(model["kind"], "sidebar")
        self.assertEqual([f["id"] for f in model["children"]], ["sum", "quote"])
        first = model["children"][0]
        self.assertEqual(first["result_label"], "Total")
        self.assertFalse(first["wrap_result"])
        self.assertFalse(self.calls.exists())

    def test_private_parameter_cannot_become_a_form(self):
        self.refuse(
            "quote", 'def quote(weight: float, *, _actor="private-canary"): pass\n'
        )

    def test_guarded_route_rechecks_identity_and_never_replays(self):
        self.source.write_text(
            """from pathlib import Path
import hug

def member(request):
    if request.authorization != 'private-canary' or Path('revoked').exists():
        raise PermissionError
    return 'Reader'

def approve(item: str, *, _actor: str):
    with Path("calls").open("a") as log:
        print(_actor, item, file=log)
    Path('revoked').touch()
    return 'private-canary'

def items(*, _actor: str):
    return [{'item':'review'}]

@hug.page('/review',provide={'_actor':member})
def review(*, _actor: str):
    return hug.column(hug.form(approve),hug.table(items,columns=['item']))
""",
            encoding="utf-8",
        )
        self.command.extend(["--page", "/review", "--sign-in", "--focus-node", "0.1"])
        self.start("file.py")
        self.assertEqual(self.send(OPEN), {"sign_in": "/review"})
        login = {"action": "sign_in", "authorization": "private-canary"}
        self.assertTrue(self.send({**login, "authorization": "wrong"})["denied"])
        opened = self.send(login)
        access = opened["access"]
        action, table = opened["root"]["children"]
        self.assertTrue(table["initial_target"])
        self.assertNotIn("initial_path", action)
        read = {"action": "read", "id": table["id"]}
        self.assertTrue(self.send(read)["denied"])
        self.assertTrue(self.send({**read, "access": "wrong"})["denied"])
        self.assertEqual(self.send({**read, "access": access})["rows"], [["review"]])
        write = {
            "action": "submit",
            "id": action["id"],
            "values": {"item": "A"},
            "access": access,
        }
        self.assertFalse(self.calls.exists())
        self.assertTrue(self.send(write)["denied"])
        self.assertTrue(self.send(write)["denied"])
        self.assertTrue(self.send({**read, "access": access})["denied"])
        self.assertEqual(self.calls.read_text(), "Reader A\n")

    def test_owned_lookup_checks_actor_query_placement_and_final_value(self):
        self.source.write_text(
            SHARED_WORKSHOP.split("@hug.page(")[0]
            + """
from typing import Annotated

for n in range(21):
    entries.add(Entry("Oak " + str(n), "Kim"))
entries.add(Entry("private-canary", "Jo"))

Project = Annotated[int, hug.Reference(entries, label="material", owner="author")]

def save(project: Project, *, _actor):
    with Path("calls").open("a") as f:
        print(project, _actor, file=f)
    return project

@hug.page("/", provide={"_actor": identify})
def page(*, _actor):
    return hug.column(hug.form(save))
""",
            encoding="utf-8",
        )
        self.command.append("--sign-in")
        self.start("file.py")
        a, b = (
            self.send({"action": "sign_in", "authorization": identity})["access"]
            for identity in ("Test A", "Test B")
        )
        search = {
            "action": "lookup",
            "id": "save",
            "access": a,
            "field": "project",
            "query": "oAk",
        }
        self.assertTrue(self.send(search | {"access": "unknown"})["denied"])
        result = self.send(search)
        self.assertEqual(len(result["items"]), 20)
        following = search | {"page": result["next"]}
        for wrong in (
            {"field": "other"},
            {"id": "other"},
            {"query": "O"},
            {"access": b},
            {"actor": "Kim"},
        ):
            self.assertNotIn("items", self.send(following | wrong))
        self.assertEqual(self.send(following)["items"], [{"id": "1", "label": "Oak 0"}])
        submit = {
            "action": "submit",
            "id": "save",
            "access": a,
            "values": {"project": "22"},
        }
        self.assertIn("project", self.send(submit)["errors"])
        self.assertFalse(self.calls.exists())
        self.assertIn("result", self.send(submit | {"values": {"project": "1"}}))
        (self.root / "Kim.revoked").touch()
        self.assertTrue(self.send(search)["denied"])
        self.assertTrue(self.send(submit)["denied"])
        self.assertEqual(self.calls.read_text().splitlines(), ["1 Kim"])

    def test_web_clients_share_records_but_isolate_sign_in_and_cursors(self):
        self.source.write_text(SHARED_WORKSHOP, encoding="utf-8")
        self.command.append("--sign-in")
        self.start("file.py")

        def login(identity):
            return self.send({"action": "sign_in", "authorization": identity})

        def read(client, **page):
            return self.send(
                {"action": "read", "id": "recent", "access": client, **page}
            )

        def submit(client, action, **values):
            return self.send(
                {"action": "submit", "id": action, "access": client, "values": values}
            )

        self.assertTrue(login("Unknown")["denied"])
        first = login("Test A")
        self.assertEqual(self.send(OPEN), {"sign_in": "/"})
        second = login("Test B")
        self.assertEqual(first["root"]["children"][0]["text"], "Workshop for Kim")
        self.assertEqual(second["root"]["children"][0]["text"], "Workshop for Jo")
        a, b = first["access"], second["access"]
        self.assertNotEqual(a, b)
        self.assertTrue(first["can_sign_out"])
        self.assertTrue(read(self.headers["X-Hug-Session"])["denied"])
        self.assertTrue(read(None)["denied"])
        self.assertIn("result", submit(a, "record", material="Birch"))
        self.assertIn("result", submit(b, "record", material="Elm"))
        snapshot = read(b)
        self.assertEqual(snapshot["rows"], [["2", "1", "Elm", "Jo"]])
        self.assertNotIn("rows", read(a, page=snapshot["next"]))
        self.assertEqual(
            read(b, page=snapshot["next"])["rows"], [["1", "1", "Birch", "Kim"]]
        )
        old = {"entry": "2", "revision": "1"}
        self.assertIn("result", submit(a, "correct", **old, replacement="Ash"))
        self.assertIn("errors", submit(b, "correct", **old, replacement="Maple"))
        self.assertEqual(read(b)["rows"], [["2", "2", "Ash", "Kim"]])
        (self.root / "Kim.revoked").touch()
        self.assertTrue(submit(a, "record", material="Denied")["denied"])
        self.assertTrue(read(a)["denied"])
        self.assertEqual(read(b)["rows"], [["2", "2", "Ash", "Kim"]])
        self.assertEqual(
            self.send({"action": "sign_out", "access": b}), {"signed_out": True}
        )
        self.assertTrue(read(b)["denied"])
        self.assertNotEqual(login("Test B")["access"], b)

    def test_web_client_limits_and_retirement_release_credentials(self):
        from hug import _worker

        self.source.write_text(SHARED_WORKSHOP, encoding="utf-8")
        runtime = runpy.run_path(str(RUNTIME))

        def exercise(aw):
            seed = runtime["Session"]()
            runtime["prepare"](
                seed,
                _worker._load(self.source),
                self.source,
                None,
                aw,
                None,
                {"sign_in": True},
            )
            clients = runtime["_WebAccounts"](seed)
            clients.MAX_CLIENTS = 1
            login = {"action": "sign_in", "authorization": "Test A"}
            key = clients.respond(login)["access"]
            first = clients.clients[key][0].account
            self.assertTrue(clients.respond(login)["denied"])
            self.assertFalse(first.expired_or_closed)
            clients.IDLE_SECONDS = 0
            clients.expire()
            self.assertTrue(first.expired_or_closed)
            self.assertEqual(clients.clients, {})
            clients.IDLE_SECONDS = 1800
            next_key = clients.respond(login)["access"]
            self.assertTrue(
                clients.respond({"action": "read", "id": "recent", "access": key})[
                    "denied"
                ]
            )
            second = clients.clients[next_key][0].account
            clients.close()
            self.assertTrue(second.expired_or_closed)
            self.assertEqual(clients.clients, {})

        with chdir(self.root):
            _worker._async_worker(exercise)

    def test_guarded_page_cannot_run_anonymous(self):
        self.refuse(
            "file.py",
            """import hug
from pathlib import Path
def identify(request):
    Path("calls").touch()
@hug.page("/",provide={"_actor":identify})
def home(*, _actor):
    Path("calls").touch()
    return hug.text("private-canary")
""",
        )

    def test_destructive_action_requires_review_in_the_flutter_client(self):
        self.source.write_text(
            """import hug
from pathlib import Path
def delete(number:int):
    Path("calls").touch()
@hug.page("/")
def home():
    return hug.form(delete,button="Delete",destructive=True)
""",
            encoding="utf-8",
        )
        self.start("file.py")
        form = self.send(OPEN)["root"]
        self.assertIs(form["destructive"], True)
        self.assertIn("permanently", form["confirmation"])
        self.assertEqual(form["button"], "Delete")
        request = {
            "action": "submit",
            "id": form["id"],
            "values": {"number": "invalid"},
        }
        self.assertIn("number", self.send(request)["errors"])
        self.assertFalse(self.calls.exists())
        self.send({**request, "values": {"number": "7"}})
        self.assertTrue(self.calls.exists())

    def test_import_failures_omit_application_details(self):
        for exception in ("RuntimeError", "ValueError"):
            with self.subTest(exception=exception):
                self.refuse("quote", f'raise {exception}("private-canary")\n' + TOOLS)


if __name__ == "__main__":
    unittest.main()

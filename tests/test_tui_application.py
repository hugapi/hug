"""Installed runtime rehearsals. Run with an isolated interpreter and disposable projects."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ApplicationTests(unittest.TestCase):
    def launch(self, example, scenario):
        with tempfile.TemporaryDirectory() as temp:
            shutil.copyfile(EXAMPLES / example / "app.py", Path(temp) / "app.py")
            subprocess.run(
                [sys.executable, "-IB", __file__, scenario],
                cwd=temp,
                check=True,
                timeout=20,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k not in ("DISPLAY", "WAYLAND_DISPLAY")
                },
            )

    def test_household_clock(self):
        self.launch("household_clock", "clock")

    def test_denial_and_revocation(self):
        self.launch("workshop_team", "guard")


def exercise(session):
    calls = []

    class Trace:
        def respond(self, m):
            calls.append(m["action"])
            result = session.respond(m)
            if result.get("error"):
                print(m["action"], result["error"], result.get("errors"))
            return result

    client = tui.Application(Trace())
    s = Mock(cols=80)
    s.confirm.return_value = True

    def go(route):
        client.go(s, "navigate", path=route)
        assert client.nav["route"] == route, (route, s.message)

    def submit(name, /, **fields):
        form = next(n for n in client.nodes if n.get("id") == name)
        key = (client.nav["route"], name)
        vals = client.drafts.setdefault(key, {})
        vals.update(fields)
        client.submit(s, form, key, vals)
        assert "result" in client.results[key], client.results[key]

    go("/activities")
    submit("create_activity", name="Paint", unit="ml")
    assert len(client.tables["catalog"][0]["rows"]) == 1
    go("/")
    node = next(n for n in client.nodes if n.get("id") == "record")
    key = ("/", "record")
    fields = client.drafts.setdefault(key, {})
    s.ask.return_value = ""
    with patch.object(tui, "menu", return_value=0):
        client.choose_reference(s, key, node["fields"][0], fields)
    assert fields.get("activity") == "1", fields
    for i in range(4):
        submit("record", quantity="120", note="test")
    go("/journal")
    rows = client.tables["recent"][0]["rows"]
    assert len(rows) == 4
    before = list(calls)
    client.select_row(s, client.editors["correct"], rows[0])
    assert calls == before
    submit("correct", note="changed")
    assert calls[-2:] == ["submit", "read"]
    # Replay the older draft after a correction. The writer must refuse it.
    client.select_row(s, client.editors["correct"], rows[0])
    draft = client.drafts[("/journal", "correct")]
    draft["note"] = "stale"
    form = next(n for n in client.nodes if n.get("id") == "correct")
    client.submit(s, form, ("/journal", "correct"), draft)
    assert calls[-1] == "submit" and draft["note"] == "stale"
    assert "result" not in client.results[("/journal", "correct")]
    go("/timeline")
    table = next(n for n in client.nodes if n.get("id") == "timeline")
    for i in range(3):
        rows = client.tables["timeline"][0]["rows"]
        assert sum(int(row[2]) for row in rows) == 4
        assert sum(int(row[3]) for row in rows) == 480
        client.filter_table(table, table["filters"][0])
    assert calls.count("lookup") == 1 and calls.count("submit") == 7

    go("/activities")
    row = client.tables["catalog"][0]["rows"][0]
    client.select_row(s, client.editors["change_activity"], row)
    submit("change_activity", name="Glaze", minutes="1", repeat="180", anchor="Start")
    go("/")
    submit("record", activity="1", action="Start", minutes_ago="3", quantity="")
    timers = client.tables["timers"][0]["rows"]
    assert any("over" in status for _, status in timers), timers
    assert any("Due" in status for _, status in timers), timers
    go("/journal")
    current = client.tables["recent"][0]["rows"]
    assert len(current) == 5 and all("Glaze" in row[2] for row in current)
    running = next(row for row in current if row[3] == "Running")
    client.select_row(s, client.editors["correct"], running)
    draft = client.drafts[("/journal", "correct")]
    draft["state"] = "Done"
    client.submit(s, form, ("/journal", "correct"), draft)
    assert calls[-1] == "submit" and draft["state"] == "Done"
    assert "result" not in client.results[("/journal", "correct")]
    submit("correct", quantity="0")
    assert calls[-2:] == ["submit", "read"]
    assert all(row[3] == "Done" for row in client.tables["recent"][0]["rows"])


def guard(session):
    s = Mock()
    app = tui.Application(session)
    assert app.locked and not app.tables
    s.ask.return_value = "invalid"
    app.login(s)
    assert not app.tables and app.locked
    s.ask.return_value = os.environ["WORKSHOP_KIM"]
    app.login(s)
    assert not app.locked and app.tables
    print("Signed in")
    Path("Kim.revoked").touch()
    try:
        app.read(next(n for n in app.nodes if n["kind"] == "table"))
    except tui.AccessEnded:
        assert not app.drafts and not app.tables and not app.access
        print("Revoked")
    else:
        raise AssertionError("access")


if __name__ == "__main__":
    import secrets
    from unittest.mock import Mock, patch

    from hug import _app_session as runtime
    from hug import tui

    if sys.argv[1:] == ["guard"]:
        os.environ.update(
            WORKSHOP_KIM=secrets.token_hex(32), WORKSHOP_JO=secrets.token_hex(32)
        )
        sys.argv = ["hug", "--sign-in", "--page", "/", "app.py"]
        runtime.main(terminal=guard)
    elif sys.argv[1:] == ["clock"]:
        sys.argv = ["hug", "app.py"]
        runtime.main(terminal=exercise)
    else:
        unittest.main()

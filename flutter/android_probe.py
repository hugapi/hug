"""Disposable on-emulator workshop check. Use the packaged test executable."""

import platform
import sys
from pathlib import Path

import renderer
import workshop

from hug import _native, _worker


def exercise(aw):
    session = renderer.Session()
    renderer.prepare(session, workshop, Path("workshop.py"), None, aw, ())
    _, create, table, _, edit = session.respond({"action": "open"})["root"]["children"]

    correction = table["edit"]
    assert correction["id"] == edit["id"]
    assert correction["identity"] == "entry" and correction["revision"] == "revision"

    def rows():
        return session.respond({"action": "read", "id": table["id"]})["rows"]

    def submit(form, **values):
        return session.respond({"action": "submit", "id": form["id"], "values": values})

    if sys.argv[1] == "create":
        assert rows() == []
        event = {"task": "Sand", "note": "Birch", "minutes_ago": "1"}
        assert "quantity" in submit(create, quantity="0", **event)["errors"]
        assert rows() == []
        assert "result" in submit(create, quantity="1", **event)
        (before,) = rows()
        assert before[:2] == ["1", "1"]
        draft = {name: before[index] for name, index in correction["fields"].items()}
        assert draft.pop("new_quantity") == "1"
        values = draft
        assert "error" in submit(edit, new_quantity="3", _actor="guest", **values)
        assert rows() == [before]
        assert "result" in submit(edit, new_quantity="4", **values)
        assert "revision" in submit(edit, new_quantity="3", **values)["errors"]
        assert rows()[0][2] == before[2]
    (saved,) = rows()
    assert saved[:2] == ["1", "2"] and saved[-3:] == ["Sand", "4", "Birch"]
    print(sys.argv[1], "retained one corrected row", saved)


if __name__ == "__main__":
    if (
        not __debug__
        or sys.platform != "android"
        or sys.argv[1:]
        not in (
            ["create"],
            ["reopen"],
        )
    ):
        raise SystemExit("Run the Android probe with assertions and create or reopen.")
    _worker._handshake("3.0.0-alpha.2+protocol.28")
    print(
        platform.machine(), sys.version.split()[0], _native.version(), _native.PROTOCOL
    )
    _worker._async_worker(exercise)

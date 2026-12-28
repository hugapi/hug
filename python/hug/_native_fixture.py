"""Exercise one installed Flutter session in a disposable child, without a GUI."""

import json

from . import _native, _worker
from ._fixtures import _equal, _public_path


def send(session, **message):
    """Round-trip the desktop JSON frames without a window or another dispatch."""
    request = json.dumps(
        message, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    if len(b"hug:1 " + request + b"\n") > session.request_limit:
        raise ValueError("Native fixture request exceeds the desktop frame limit.")
    return json.loads(json.dumps(session.respond(json.loads(request)), allow_nan=False))


def probe():
    """Check the installed bridge before importing even the disposable project."""
    try:
        from hug_flutter import PROTOCOL_TAG, runtime

        _worker._handshake(PROTOCOL_TAG)
        session = runtime.Session()
        session.root = session.component(("text", "Ready"))
        if send(session, action="open") != {"root": {"kind": "text", "text": "Ready"}}:
            raise ValueError
        return runtime
    except (ImportError, AttributeError, TypeError, ValueError, SystemExit):
        raise SystemExit(2) from None


def draft(form, values, booleans):
    """Model scalar wire values from the returned controls, including omitted defaults."""
    fields = form["fields"]
    if not form["button"] or not values.keys() <= {f["name"] for f in fields}:
        raise ValueError
    result = {}
    for field in fields:
        name, kind = field["name"], field["kind"]
        if not _public_path(name) or not field["label"] or kind in ("file", "strings"):
            raise ValueError
        value = values.get(name, field["default"])
        if value is None:
            if field["nullable"] and (name in values or not field["required"]):
                result[name] = None
                continue
            if name in values:
                raise ValueError
            if kind == "choice":
                continue
            value = False if kind == "bool" else ""
        if name in booleans:
            if type(value) is not bool:
                raise ValueError
            if kind == "choice":
                value = str(value).lower()
        elif name not in values:
            value = str(value)
        if kind == "choice":
            if value not in field["choices"]:
                raise ValueError
        elif kind != "bool":
            if not isinstance(value, str):
                raise ValueError
            text = value
            if field["rows"]:
                value = value.replace("\r\n", "\n").replace("\r", "\n")
                text = value.replace("\n", "").replace("\t", "")
            if any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in text):
                raise ValueError
        result[name] = value
    return result


def _matches(reply, wire, case):
    if "error" in case:
        error = case["error"]
        key = error["field"]
        return bool(
            reply["status"] == "invalid"
            and reply.get("codes", {}).get(key) == error["code"]
            and wire.get("error")
            and wire.get("errors", {}).get(key)
            and wire["errors"] == reply["errors"]
            and "result" not in wire
        )
    if reply["status"] != "ok" or not _equal(reply["value"], case["expect"]):
        return False
    value = reply["value"]
    text = (
        "Saved."
        if value is None
        else value
        if isinstance(value, str)
        else json.dumps(value)
    )
    return wire == {"result": text}


def run(runtime, function, case, source=None) -> bool:
    def check(plan):
        _, name, doc, fields = plan
        settings = json.loads(_worker._fixture_settings(source, plan))
        prepared = _native.desktop_form(plan)

        class Submission:
            # The public response contains presentation text only. Observe
            # the same binding once to distinguish e.g. 1 from "1" and True.
            reply = None

            def submit(self, inputs):
                if self.reply is not None:
                    raise ValueError
                self.reply = prepared.submit(inputs)
                return self.reply

        submission = Submission()
        session = runtime.Session()
        session.root = session.form(name, (submission, name, doc, fields), settings)
        form = send(session, action="open")["root"]
        booleans = {key for key, kind, *_ in fields if kind == "bool"}
        values = draft(form, case["native"], booleans)
        wire = send(session, action="submit", id=form["id"], values=values)
        return submission.reply is not None and _matches(submission.reply, wire, case)

    return _worker._fixture_plan(function, "ui", check)

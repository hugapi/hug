"""Disposable worker sessions for managed operation simulation and fixtures."""

import json
import os
import sys
from pathlib import Path
from threading import Lock

from . import _effects
from ._effects import EffectError, _encode
from ._signatures import _hide_default

_LIMIT = 256 * 1024
_COUNT = 256


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise EffectError("Duplicate fixture fields.")
    return result


def _read(path, target):
    with path.open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise EffectError("Fixture exceeds 256 KiB.")
    doc = json.loads(raw, object_pairs_hook=_unique)
    if (
        type(doc) is not dict
        or set(doc) != {"version", "target", "events"}
        or type(doc["version"]) is not int
        or doc["version"] != 1
        or doc["target"] != target
        or type(doc["events"]) is not list
        or len(doc["events"]) > _COUNT
        or any(
            type(e) is not dict or e.get("outcome") != "completed" or "result" not in e
            for e in doc["events"]
        )
    ):
        raise EffectError("Expected a complete, replayable v1 fixture for this target.")
    _encode(doc)
    return doc["events"]


def _event(op, values):
    event = {"operation": op.identity, "contract": op.contract, "kind": op.kind}
    if op.public and not any(map(_hide_default, values)):
        event["inputs"] = values
    return event


class Session:
    def __init__(self, mode, events):
        self.pid = os.getpid()
        self.mode = mode
        self.events = events
        self.index = 0
        self.lock = Lock()
        self.failed = False

    def report(self, item):
        if item["status"] in ("denied", "uncertain"):
            self.failed = True
        print(_encode(item), file=sys.stderr)

    def substitute(self, op, values):
        if self.mode == "dry-run":
            if op.simulate is None:
                raise EffectError(f"No simulator for {op.identity}.")
            return op.simulate
        with self.lock:
            if self.index >= len(self.events):
                raise EffectError("Replay exhausted.")
            saved = self.events[self.index]
            expected = _event(op, values)
            if "inputs" not in expected or _encode(saved) != _encode(
                dict(expected, outcome="completed", result=saved["result"])
            ):
                raise EffectError(f"Replay mismatch at event {self.index + 1}.")
            self.index += 1
            return lambda *a, **kw: saved["result"]

    def begin(self, op, values):
        if self.mode == "record":
            with self.lock:
                event = _event(op, values)
                if (
                    len(self.events) >= _COUNT
                    or len(_encode(self.events + [event])) > _LIMIT
                ):
                    raise EffectError("Recording limit reached.")
                event["outcome"] = "uncertain"
                self.events.append(event)
                return event

    def finish(self, slot, result):
        if slot is not None:
            if "inputs" in slot:
                slot.update(result=result, outcome="completed")
            else:
                slot.update(outcome="redacted")


def run(action, path, name, args, application):
    try:
        if action == "effects-inspect":
            from ._effect_source import inspect_effects

            if sorted(args) not in (["--effects"], ["--effects", "--json"]):
                raise EffectError("Use --effects with optional --json.")
            return inspect_effects(path, name, "--json" in args)
        if os.environ.get("HUG_INTERNAL_EFFECT_GUARD"):
            raise EffectError("A child process cannot start another managed session.")
        options = (
            ["--replay"] if action == "effects-test" else ["--dry-run", "--record"]
        )
        switches = args[: args.index("--")] if "--" in args else args
        flags = [v for v in switches if v in options]
        from ._effect_source import analyze
        from ._surfaces import scan

        source = scan(path)
        fn = source.functions.get(name)
        managed = name in source.managed or bool(analyze(path, name)["inferred"])
        if fn and action == "effects-run":
            own = {
                "--" + arg.arg.replace("_", "-")
                for arg in (*fn.args.args, *fn.args.kwonlyargs)
            }
            if own.intersection(flags):
                if managed or not set(flags) <= own:
                    raise EffectError(
                        "Effect option conflicts with an application parameter. Use hug run --local for application flags."
                    )
                return application(str(path), name, "run", args, None, None)
        if len(flags) != 1:
            raise EffectError("Select one effect mode.")
        flag = flags[0]
        pos = args.index(flag)
        if not managed:
            raise EffectError(
                "No recognizable managed calls. Declare @hug.effects before rehearsal."
            )
        args.pop(pos)
        target = f"{path.stem}.{name}"
        if flag != "--dry-run":
            if pos >= len(args) or args[pos].startswith("-"):
                raise EffectError("Supply a fixture path.")
            fixture = Path(args.pop(pos))
        events = _read(fixture, target) if flag == "--replay" else []
        session = Session(flag[2:], events)
        stream = None
        if flag == "--record":
            stream = os.fdopen(
                os.open(fixture, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
            )
        print(
            "Executing trusted Python, including imports and raw I/O. Only managed operations are controlled.",
            file=sys.stderr,
        )
        os.environ["HUG_INTERNAL_EFFECT_GUARD"] = "1"
        _effects._session = session
        try:
            code = application(str(path), name, "run", args, None, None)
            if flag == "--replay" and session.index != len(events):
                raise EffectError("Replay has unused events.")
            if stream is not None:
                document = {"version": 1, "target": target, "events": events}
                if code or session.failed:
                    # A caught denial or a failed body must not leave a valid prefix.
                    document["failed"] = True
                payload = _encode(document)
                if len(payload) > _LIMIT:
                    raise EffectError("Recording exceeds 256 KiB.")
                stream.write(payload)
            return code or int(session.failed)
        finally:
            if stream is not None:
                stream.close()
            # Keep the guard installed through worker shutdown (including atexit).
    except EffectError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, RecursionError, SyntaxError):
        print(
            "Check the source or fixture. Use a fresh path for recording.",
            file=sys.stderr,
        )
    return 2

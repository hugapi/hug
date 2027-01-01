"""Native example authoring over one desktop process's private request pipe."""

import contextlib
import json
import secrets
import subprocess

from ._example_draft import Draft
from ._example_suite import ADAPTERS
from ._save_example import Refused, _steps


def _require(condition):
    if not condition:
        raise Refused("Unexpected editor action. Reopen the example and review again.")


class _Editor(Draft):
    error_text = ""

    def browse(self, target, report, cases, stub):
        options = self.choices(target, report, cases, stub)
        action = yield {"page": "browse", "options": options}
        index = action.get("index")
        _require(
            type(index) is int
            and 0 <= index < len(options)
            and action == {"action": "choose", "index": index}
        )
        self.select(index)

    def edit(self, parse):
        keys = {}
        fields = []

        def entry(key, label):
            identifier = str(len(fields))
            keys[identifier] = key
            fields.append(
                {"key": identifier, "label": label, "value": self.values[key]}
            )

        if self.index is None:
            entry("Name", "Name")
        for field in self.fields:
            key = field["name"]
            default = "" if field["required"] else " (blank uses default)"
            entry(("input", key), f"{key} / {field['type']}{default}")
        entry("Expected JSON", "Expected JSON")
        hint = (
            "Public fictional JSON only. Quote text. Supply your own expected return."
        )
        if self.index is not None:
            hint = f"Editing {self.values['Name']}. " + hint
        if self.index is None or self.suite:
            entry("Adapters", "Adapters")
            hint += (
                " Leave blank for automatic selection, type ALL, or choose space-separated names from "
                + " ".join(ADAPTERS)
                + "."
            )
        if self.stub:
            hint += " Adjacent stub. Choose interfaces for HTTP observation."
        while True:
            page = {"page": "edit", "fields": fields, "hint": hint}
            if self.error_text:
                page["error"] = self.error_text
            answer = yield page
            values = answer.get("values")
            _require(
                isinstance(values, dict)
                and values.keys() == keys.keys()
                and answer == {"action": "review", "values": values}
            )
            for field in fields:
                key = field["key"]
                value = values[key]
                _require(type(value) is str and len(value) <= 65536)
                self.values[keys[key]] = field["value"] = value
            self.error_text = ""
            try:
                return self.parse(parse)
            except ValueError as exc:
                self.error_text = str(exc)

    def approve(self, draft, suite, run):
        page = {
            "page": "review",
            "name": draft["name"],
            "inputs": json.dumps(draft["inputs"]),
            "expected": json.dumps(draft["expect"]),
            "adapters": " ".join(draft["adapters"]) if suite else "Python",
            "method": "HTTP" if suite else "Python",
            "canRun": suite or not self.stub,
        }
        action = yield page
        if page["canRun"] and action == {"action": "run", "confirm": "RUN"}:
            action = yield {**page, "canRun": False, "observed": run()}
        if action == {"action": "edit"}:
            return False
        _require(action == {"action": "approve", "confirm": "APPROVE"})
        return True

    def save(self, title, edit):
        action = yield {"page": "save", "title": title, "edit": edit}
        _require(action == {"action": "save", "confirm": "SAVE"})

    def pages(self, target):
        with contextlib.closing(_steps(target, True)) as steps:
            answer = None
            while True:
                try:
                    operation, *args = steps.send(answer)
                except StopIteration as finished:
                    return finished.value
                if operation == "error":
                    self.error_text = args[0]
                    answer = None
                else:
                    answer = yield from getattr(self, operation)(*args)


class Session:
    """Each reply permits one transition. Closing never implies consent."""

    example_author = True
    request_limit = 1 << 20

    def __init__(self, target):
        self.target = target
        self.pages = _Editor().pages(target)
        self.step = None
        self.result = None
        self.failure = None
        self.ended = False

    def respond(self, message):
        opening = self.step is None
        try:
            _require(not self.ended and type(message) is dict)
            if opening:
                _require(message == {"action": "open"})
                answer = None
            else:
                answer = message.copy()
                _require(answer.pop("step", None) == self.step)
                if answer == {"action": "cancel"}:
                    raise EOFError
            page = self.pages.send(answer)
        except StopIteration as done:
            self.result = done.value
            label, destination, suite = self.result
            replay = "--interfaces --plan" if suite else f"--example {label}"
            page = {
                "page": "done",
                "message": f"Saved {label} in {destination}. Next, use hug test with your target and {replay}.",
            }
        except EOFError:
            page = {"page": "cancelled", "message": "Cancelled. No assertion saved."}
        except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as exc:
            self.failure = (
                str(exc)
                if isinstance(exc, Refused)
                else "Check local files, permissions and example data."
            )
            page = {"page": "error", "message": self.failure}
        if page["page"] in ("done", "cancelled", "error"):
            self.ended = True
            self.pages.close()
        self.step = secrets.token_hex(16)
        reply = {**page, "step": self.step, "target": self.target}
        return {"example_author": reply} if opening else reply


def launch(target):
    try:
        from hug_flutter import runtime
    except ImportError:
        raise Refused("Install the matching hug-flutter wheel or omit --ui.") from None
    if getattr(runtime, "EXAMPLE_AUTHOR_VERSION", None) != 1:
        raise Refused("Update the hug-flutter wheel for native authoring or omit --ui.")
    session = Session(target)
    try:
        status = runtime.desktop(session)
    except runtime.Unsupported as exc:
        raise Refused(str(exc)) from exc
    finally:
        session.pages.close()
    if session.result:
        return session.result
    if session.failure:
        raise Refused(session.failure)
    if status or session.step is None:
        raise Refused("Check the installed Flutter renderer and desktop session.")
    raise EOFError

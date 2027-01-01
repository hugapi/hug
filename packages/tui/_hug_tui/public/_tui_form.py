"""One function as a form in the terminal, with the rules of the core."""

import os
import shlex
from contextlib import redirect_stderr, redirect_stdout
from threading import get_ident

import hug
from hug._formats import formats, projection
from hug._meaning import plain
from hug.running import execution


class Form:
    """Each input is a button that edits it. Nothing runs before Submit."""

    refreshable = False

    def __init__(self, function):
        from typing import Any, get_type_hints

        self.prepared = hug.prepare(function)
        for name, marks in self.prepared.markers.items():
            # How a command spells an input says nothing about a form.
            if any(type(m).__module__.partition(".")[0] != "_hug_cli" for m in marks):
                raise TypeError(f"{name}: a form cannot keep what this type says.")
        about = self.prepared.description
        self.title = function.__name__.replace("_", " ").capitalize()
        self.text, self.inputs = about["text"], about["inputs"]
        hints = get_type_hints(self.prepared.function, include_extras=True)
        self.dynamic = hints.get("return", Any) is Any
        self.publish = projection(
            hints.get("return", Any), formats(function, "ui", "tui")
        )
        self.draft = {}

    def render(self, screen):
        if self.text:
            screen.paragraph(self.text)
        for item in self.inputs:
            screen.button(
                f"{item['name']}: {self.shown(item)}", self.edit, screen, item
            )
            if item.get("help"):
                screen.paragraph(item["help"])
            asked = item.get("requirement") or ""
            if item.get("choices"):
                asked = f"One of {', '.join(map(str, item['choices']))}."
            if asked:
                screen.line(f"  {asked}")
        if text := self.prepared.description.get("return_description"):
            screen.paragraph(f"Returns: {text}")
        screen.button("Submit", self.submit, screen)
        screen.button("Quit", screen.stop)

    def shown(self, item):
        if item["name"] in self.draft:
            given = self.draft[item["name"]]
            return "•" * 8 if item.get("sensitive") else given or "(empty)"
        if item["required"]:
            return "(needed)"
        if item.get("sensitive") or "default" not in item:
            return "(default)"
        if item["default"] is None:
            return "(none)"
        return self.start(item) or "(empty)"

    @staticmethod
    def start(item):
        """The default as text to edit, or nothing."""
        held = item.get("default")
        if held is None or item.get("sensitive"):
            return ""
        return shlex.join(map(str, held)) if isinstance(held, list) else str(held)

    def edit(self, screen, item):
        name = item["name"]
        if item["kind"] == "bool" and not item.get("many"):
            held = self.draft.get(name, str(item.get("default", False)))
            self.draft[name] = "false" if held.lower() == "true" else "true"
            return
        label = f"{name} (separate with spaces)" if item.get("many") else name
        secret = bool(item.get("sensitive"))
        first = self.start(item)
        start = "" if secret else self.draft.get(name, first)
        given = screen.ask(label, start, secret=secret)
        if given is None:
            return
        self.draft[name] = given
        # Text and lists can be empty. For anything else that means the default.
        empty = item["kind"] == "str" or item.get("many")
        if not item["required"] and (
            given == first or given == "" and not (empty and first)
        ):
            del self.draft[name]

    def values(self):
        found = dict(self.draft)
        for item in self.inputs:
            if item.get("many") and item["name"] in found:
                try:
                    found[item["name"]] = shlex.split(found[item["name"]])
                except ValueError:
                    message = "Close the quotes around a value."
                    raise hug.InputError(item["name"], message) from None
        return found

    def submit(self, screen):
        confirmed = False
        if text := self.prepared.confirm:
            try:
                self.prepared.read(self.values(), "text")
            except hug.InputError as error:
                screen.message = self.correction(error)
                return
            confirmed = screen.confirm(text)
            if not confirmed:
                screen.message = "Stopped. Nothing was done."
                return
        # What the function prints would break the screen.
        with (
            open(os.devnull, "w") as quiet,
            redirect_stdout(quiet),
            redirect_stderr(quiet),
            execution(self._reporter(screen)),
        ):
            screen.message = self.answer(confirmed=confirmed)

    def _reporter(self, screen):
        """Draw hug.progress below the form. Only the thread of the screen may."""
        thread = get_ident()

        def report(progress):
            text = f"{int(progress.fraction * 100)}% {progress.message}".rstrip()
            if get_ident() == thread and text != screen.message:
                screen.message = text
                screen.draw(self)

        return report

    def correction(self, error):
        error = self.prepared.correct(error)
        return f"{error.field}: {error.message}" if error.field else error.message

    def answer(self, *, confirmed=False):
        """The result, or what to correct. Nothing is tried a second time."""
        try:
            shown = self.prepared.call(
                self.values(),
                "text",
                confirmed=confirmed,
                publish=lambda result: self.publish(
                    plain(result) if self.dynamic else result
                ),
            )
        except hug.InputError as error:
            return self.correction(error)
        except hug.Busy:
            return "Busy. Wait a moment, then submit again."
        except hug.GuaranteeError as error:
            return str(error)
        except Exception:  # noqa: BLE001 - its details may be private
            return "It failed. Check the outcome before you try again."
        return "Done." if shown is None else _text(shown)

    def key(self, screen, key):
        if key == "q":
            screen.stop()

    def tick(self, screen):
        pass


def _text(value):
    if isinstance(value, dict):
        return ", ".join(f"{name}: {_text(item)}" for name, item in value.items())
    if isinstance(value, list):
        return "; ".join(map(_text, value)) or "(nothing)"
    return str(value)

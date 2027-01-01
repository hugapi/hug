"""One function as a form in the terminal, with the rules of the core."""

import os
import shlex
from contextlib import redirect_stdout

import hug
from hug._public import publisher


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
        hints = get_type_hints(function, include_extras=True)
        self.publish = publisher(hints.get("return", Any))
        self.draft = {}

    def render(self, screen):
        if self.text:
            screen.paragraph(self.text)
        for item in self.inputs:
            screen.button(
                f"{item['name']}: {self.shown(item)}", self.edit, screen, item
            )
            asked = item.get("requirement") or ""
            if item.get("choices"):
                asked = f"One of {', '.join(map(str, item['choices']))}."
            if asked:
                screen.line(f"  {asked}")
        screen.button("Submit", self.submit, screen)
        screen.button("Quit", screen.stop)

    def shown(self, item):
        if item["name"] in self.draft:
            given = self.draft[item["name"]]
            return "•" * 8 if item.get("sensitive") else given
        if item["required"]:
            return "(needed)"
        if item.get("sensitive") or "default" not in item:
            return "(default)"
        held = item["default"]
        if isinstance(held, list):
            return shlex.join(map(str, held))
        return "(none)" if held is None else str(held)

    def edit(self, screen, item):
        name = item["name"]
        if item["kind"] == "bool" and not item.get("many"):
            held = self.draft.get(name, str(item.get("default", False)))
            self.draft[name] = "false" if held.lower() == "true" else "true"
            return
        label = f"{name} (separate with spaces)" if item.get("many") else name
        secret = bool(item.get("sensitive"))
        start = self.draft.get(name)
        if start is None:
            shown = self.shown(item)
            start = "" if shown[:1] == "(" else shown
        given = screen.ask(label, "" if secret else start, secret=secret)
        if given is not None:
            self.draft[name] = given
            if given == "" and not item["required"]:
                del self.draft[name]  # Back to the default.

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
        if text := self.prepared.confirm:
            try:
                self.prepared.read(self.values(), "text")
            except hug.InputError:
                pass  # The answer below says what to correct.
            else:
                if not screen.confirm(text):
                    screen.message = "Stopped. Nothing was done."
                    return
        # What the function prints would break the screen.
        with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
            screen.message = self.answer()

    def answer(self):
        """The result, or what to correct. Nothing is tried a second time."""
        try:
            shown = self.publish(
                self.prepared.call(self.values(), "text", confirmed=True)
            )
        except hug.InputError as error:
            return f"{error.field}: {error.message}" if error.field else error.message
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

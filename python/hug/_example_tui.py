"""In-memory editor for the same public drafts as the line prompts."""

import curses
import json

from . import _example_suite
from ._example_draft import Draft
from .tui import Screen


class Author(Draft):
    refreshable = False

    def __init__(self, window):
        self.window = window

    def browse(self, target, report, cases, stub):
        options = self.choices(target, report, cases, stub)
        choice = Screen(self.window).choose("Examples / " + self.target, options)
        if choice is None:
            raise EOFError
        self.select(choice)

    def tick(self, screen):
        pass

    def key(self, screen, key):
        pass

    def page(self, title, render):
        self.title = title
        self.render = render
        self.action = None
        screen = Screen(self.window)
        screen.loop(self)
        if self.action is None:
            raise EOFError
        return self.action

    def choose(self, screen, action):
        self.action = action
        screen.stop()

    def error(self, message):
        Screen(self.window).dialog("Check draft", [message], "Back", info=True)

    def change(self, screen, key, title):
        value = screen.ask(title, self.values[key], limit=65536)
        if value is not None:
            self.values[key] = value
            screen.step(1)

    def form(self, s):
        def entry(key, title):
            s.button(title + "  " + self.values[key], self.change, s, key, title)

        if self.index is None:
            entry("Name", "Name")
        else:
            s.heading("Editing " + self.values["Name"])
        for field in self.fields:
            key = field["name"]
            hint = "" if field["required"] else " (blank uses default)"
            value = self.values["input", key] or (
                "(required)" if field["required"] else "(default)"
            )
            s.button(
                f"{key}  {value} / {field['type']}",
                self.change,
                s,
                ("input", key),
                f"{key} / {field['type']}{hint}",
            )
        entry("Expected JSON", "Expected JSON")
        if self.index is None or self.suite:
            entry("Adapters", "Adapters")
        s.button("Review draft", self.choose, s, "review")
        s.paragraph(
            "Public fictional JSON only. Quote text. Supply your own expected return."
        )
        if self.index is None or self.suite:
            s.paragraph(
                "Leave Adapters blank for a scalar example when possible, "
                "else python cli http. Enter ALL or select from "
                + " ".join(_example_suite.ADAPTERS)
            )
        if self.stub:
            s.paragraph("Adjacent stub. Choose interfaces to run through HTTP.")
        s.message = "Tab move / Enter edit / q cancel"

    def edit(self, parse):
        while True:
            self.page("Public JSON / " + self.target, self.form)
            try:
                return self.parse(parse)
            except ValueError as exc:
                self.error(str(exc))

    def confirm(self, screen, word):
        # Discard typeahead from previous screens before accepting a decision.
        curses.flushinp()
        if screen.ask("Type " + word, limit=80) == word:
            self.choose(screen, word)
        else:
            screen.message = "No change. Type " + word + " exactly."

    @staticmethod
    def literal(s, text):
        # Preserve whitespace in quoted JSON and the exact proposed bytes.
        width = max(1, s.cols - 10)
        for i in range(0, len(text), width):
            s.line(text[i : i + width])

    def approve(self, draft, suite, run):
        observed = None

        def review(s):
            self.literal(s, self.target + " / " + draft["name"])
            s.paragraph(
                "Replay via " + (" ".join(draft["adapters"]) if suite else "Python")
            )
            self.literal(s, "Inputs " + json.dumps(draft["inputs"]))
            self.literal(s, "Expected " + json.dumps(draft["expect"]))
            if observed is None:
                method = "HTTP" if suite else "Python"
                s.paragraph(
                    f"RUN trusts imports and calls once via {method}. Real effects possible. Shows public result."
                )
                if suite or not self.stub:
                    s.button("Run trusted copy", self.confirm, s, "RUN")
                else:
                    s.paragraph(
                        "Python cannot verify the stub. Skip or create an interface case."
                    )
            else:
                self.literal(s, observed)
            s.button("Approve expectation", self.confirm, s, "APPROVE")
            s.button("Edit draft", self.choose, s, "edit")

        action = self.page("Review", review)
        if action == "RUN":
            observed = run()
            action = self.page("Comparison", review)
        return action == "APPROVE"

    def save(self, title, edit):
        def proposal(s):
            self.literal(s, title)
            self.literal(s, edit)
            s.button("Save assertion", self.confirm, s, "SAVE")

        self.page("Approved / review edit", proposal)

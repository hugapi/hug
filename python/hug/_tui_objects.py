"""A local terminal view over the shared child-owned object workspace."""

import curses
import json
import os
from concurrent.futures import ThreadPoolExecutor, wait
from functools import partial


class Objects:
    refreshable = False

    def __init__(self, workspace):
        self.workspace = workspace
        self.objects = []
        self.result = None
        self.grants = set()

    def open(self, screen, module, symbol):
        from .tui import Screen

        self.module = module
        self.symbol = symbol
        self.title = f"Objects · {module}.{symbol['name']}"
        self.prepare()
        nested = Screen(screen.window)
        nested.back = True
        nested.loop(self)

    def prepare(self, method=None):
        self.method = method
        self.args = []
        self.kwargs = {}
        self.label = ""
        self.refs = []
        self.suggestions = []

    def discard(self):
        self.objects = []
        self.result = None
        self.grants.clear()
        self.prepare()

    def interruptible(self, s, message):
        # Only the UI thread may use curses. Keep fast operations flicker-free.
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(self.workspace.request, message)
            if wait([task], timeout=0.15).done:
                return task.result()
            window = s.window
            window.timeout(100)
            try:
                while not task.done():
                    window.erase()
                    s.put(0, 0, "Running · Esc stops and discards all objects", 1)
                    s.put(1, 0, "Previous effects cannot be undone.", 2)
                    window.refresh()
                    try:
                        if window.get_wch() == "\x1b":
                            self.workspace.request({"op": "stop"})
                            self.discard()
                            s.message = (
                                "Stopped. Objects, approvals and history cleared."
                            )
                            return None
                    except curses.error:
                        continue
                return task.result()
            finally:
                window.timeout(1000)
                if not task.done():
                    self.workspace.close()

    def request(self, s, op, **fields):
        message = {"op": op, **fields}
        if op in {"call", "invoke", "take", "decode", "inspect"}:
            reply = self.interruptible(s, message)
            if reply is None:
                return None
        else:
            reply = self.workspace.request(message)
        if not reply["ok"]:
            if "objects and approvals expired" in reply["error"]:
                self.discard()
            s.dialog("Workspace error", [reply["error"]], "Close", info=True)
            return None
        self.objects = reply["objects"]
        if "result" in reply:
            self.result = reply["result"]
            if "offset" not in fields:
                self.prepare()
            s.top = s.index = 0
        return reply

    def page(self, s, offset):
        self.request(s, "inspect", token=self.result["token"], offset=offset)

    def edit(self, s, field):
        value = getattr(self, field)
        text = s.ask(
            "Positional arguments · JSON array"
            if field == "args"
            else "Keywords · JSON object",
            json.dumps(value, ensure_ascii=False) if value else "",
        )
        if text is None:
            return
        try:
            parsed = json.loads(text) if text else type(value)()
            if type(parsed) is not type(value):
                raise ValueError
        except (ValueError, RecursionError):
            s.message = (
                "Expected a JSON array like [1, 2]."
                if field == "args"
                else 'Expected a JSON object like {"year": 2028}.'
            )
            return
        setattr(self, field, parsed)

    def name(self, s):
        text = s.ask("Result name · blank for automatic", self.label, limit=80)
        if text is not None:
            self.label = text.strip()

    def pick(self, s, reuse=False):
        index = s.choose(
            "Append to positional arguments" if reuse else "Inspect an object",
            [f"{item['label']} · {item['type']}" for item in self.objects],
        )
        if index is not None:
            item = self.objects[index]
            if reuse:
                self.refs.append(item)
            else:
                self.request(s, "inspect", token=item["token"])

    def convert(self, s, kind):
        fields = {"token": self.result["token"], "approval": "once"}
        if kind == "iterator":
            text = s.ask("Items to consume · 1–50", "20", limit=2)
            if text is None:
                return
            if not text.isdecimal() or not 1 <= int(text) <= 50:
                s.message = "Choose 1–50 items."
                return
            if s.confirm(
                f"Advance once by up to {text} items? Iteration can run Python and change state."
            ):
                self.request(s, "take", limit=int(text), **fields)
        else:
            options = ["utf-8", "ascii", "hex"]
            index = s.choose("Convert retained bytes", options)
            if index is not None and s.confirm(
                f"Convert bytes to {options[index]} once?"
            ):
                self.request(s, "decode", encoding=options[index], **fields)

    def read_attribute(self, s):
        name = s.ask("Public attribute · may execute Python", limit=128)
        if not name:
            return
        if not name.isidentifier() or name.startswith("_"):
            s.message = "Enter one public attribute name."
            return
        if s.confirm(
            f"Read {self.result['label']}.{name} once? A property can execute trusted Python with your account's access."
        ):
            self.request(
                s,
                "call",
                module="builtins",
                name="getattr",
                args=[{"$ref": self.result["token"]}, name],
                kwargs={},
                approval="once",
            )

    def method_choice(self, s):
        names = self.result["members"]
        text = s.ask("Method name · blank lists all", limit=128)
        if text is None:
            return
        matches = [name for name in names if text.casefold() in name.casefold()]
        if text in names:
            self.prepare(text)
        elif not matches:
            s.message = "No matching public method. Leave blank to list all."
            return
        elif (index := s.choose("Choose a method", matches)) is not None:
            self.prepare(matches[index])
        else:
            return
        reply = self.request(
            s, "suggestions", token=self.result["token"], name=self.method
        )
        if reply:
            self.suggestions = reply["suggestions"]

    def history(self, s):
        if reply := self.request(s, "history"):
            lines = [
                f"{item['label']} · {item['callable']} · {item['status']} · {item['replay']}"
                for item in reply["history"]
            ]
            s.dialog(
                "Operation history", lines or ["No calls yet."], "Close", info=True
            )

    def run(self, s):
        if self.method:
            target = f"{self.result['label']}.{self.method}"
            fields = {"token": self.result["token"], "name": self.method}
            key = (fields["token"], self.method)
        else:
            target = f"{self.module}.{self.symbol['name']}"
            fields = {"module": self.module, "name": self.symbol["name"]}
            key = (self.module, fields["name"])
        if key not in self.grants:
            choice = s.confirm_library(
                f"Run {target}? Trusted local Python can change files and access your account. Inputs may appear in Python export."
            )
            if choice not in ("once", "session"):
                return
            fields["approval"] = choice
        if self.label:
            fields["label"] = self.label
        args = self.args + [{"$ref": item["token"]} for item in self.refs]
        reply = self.request(
            s,
            "invoke" if self.method else "call",
            args=args,
            kwargs=self.kwargs,
            **fields,
        )
        if not reply:
            self.grants.discard(key)
        elif fields.get("approval") == "session":
            self.grants.add(key)

    def clear(self, s, op):
        fields = {}
        if op == "release":
            fields["token"] = self.result["token"]
            question = f"Release {self.result['label']}? Export history remains."
        else:
            question = (
                "Reset all objects and Python history?"
                if op == "reset"
                else "Revoke all object approvals?"
            )
        if s.confirm(question) and self.request(s, op, **fields):
            if op != "release":
                self.grants.clear()
            if op != "revoke":
                self.result = None
                self.prepare()
            s.message = {
                "reset": "Workspace reset.",
                "release": "Object released.",
                "revoke": "Approvals revoked.",
            }[op]

    def source(self, s, save=False):
        if not (reply := self.request(s, "source")):
            return
        source = reply["source"]
        if not save:
            s.dialog(
                "Python · review before replay", source.splitlines(), "Close", info=True
            )
            return
        path = s.ask("New .py file · may include inputs")
        if not path:
            return
        if not path.endswith(".py"):
            s.message = "Choose a new .py file."
            return
        try:
            with os.fdopen(
                os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                "w",
                encoding="utf-8",
            ) as file:
                file.write(source)
        except (OSError, ValueError):
            s.message = "Could not create file. Choose a new writable path."
            return
        s.message = "Saved Python. Review inputs and effects before running."

    def render(self, s):
        def action(key, text, callback, *args):
            s.shortcut(key, text.split(" · ")[0], partial(callback, s, *args))
            s.button(f"[{key}] {text}", callback, s, *args)

        if self.result:
            result = self.result
            preview = result["preview"]
            s.heading(f"{result['label']} · {result['type']}")
            s.paragraph(preview["text"])
            for line in preview.get("ascii", []):
                s.line(line)
            if preview.get("columns"):
                s.line(" │ ".join(preview["columns"]), color=2)
                for row in preview["rows"]:
                    s.line(" │ ".join(row))
                offset = preview.get("offset", 0)
                if offset:
                    action("[", "Previous rows", self.page, max(0, offset - 20))
                if offset + 20 < preview.get("count", 0):
                    action("]", "Next rows", self.page, offset + 20)
            if preview.get("kind") in {"iterator", "bytes"}:
                action(
                    "c",
                    "Take items" if preview["kind"] == "iterator" else "Convert bytes",
                    self.convert,
                    preview["kind"],
                )
            if result["members"]:
                action(
                    "m",
                    f"Method on {result['label']} · {len(result['members'])} available",
                    self.method_choice,
                )
            action("g", "Read public attribute once", self.read_attribute)
        if self.objects:
            action("i", f"Inspect retained objects ({len(self.objects)})", self.pick)
        if self.method:
            target = f"{self.result['label']}.{self.method}"
            s.button("Return to constructor or function", self.prepare)
            if self.suggestions:
                s.line("Type hints · check compatibility before appending an object")
                labels = {item["token"]: item["label"] for item in self.objects}
                for hint in self.suggestions:
                    choices = [labels[t] for t in hint["tokens"] if t in labels]
                    s.paragraph(
                        f"{hint['parameter']} · {hint['type']}"
                        + (" · " + ", ".join(choices) if choices else "")
                    )
        else:
            target = f"{self.module}.{self.symbol['name']}"
            s.paragraph(target + self.symbol["signature"])
        action(
            "a",
            "Arguments · " + json.dumps(self.args, ensure_ascii=False),
            self.edit,
            "args",
        )
        if self.objects:
            action(
                "v",
                "Append object" + "".join(" · " + item["label"] for item in self.refs),
                self.pick,
                True,
            )
            if self.refs:
                s.button("Remove last appended object", self.refs.pop)
        action(
            "k",
            "Keywords · " + json.dumps(self.kwargs, ensure_ascii=False),
            self.edit,
            "kwargs",
        )
        action("n", "Name · " + (self.label or "automatic"), self.name)
        key = (
            (self.result["token"], self.method)
            if self.method
            else (self.module, self.symbol["name"])
        )
        if key in self.grants:
            s.line("Approved for this session · [t] Revoke")
        action("r", "Run " + target, self.run)
        action("h", "Operation history", self.history)
        action("p", "Review Python", self.source)
        action("e", "Export Python", self.source, True)
        if self.result:
            action("d", "Release " + self.result["label"], self.clear, "release")
        action("t", "Revoke approvals", self.clear, "revoke")
        action("x", "Reset workspace", self.clear, "reset")
        s.button("Back to library · keep objects until exit", s.stop)

    def tick(self, s):
        pass

    def key(self, s, key):
        pass

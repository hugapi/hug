"""Keyboard and pointer views over the local, static library catalog."""

import curses
import json
from functools import partial

from ._doc_label import parts
from ._explorer import type_details


def field_hint(field):
    if field["kind"] == "VAR_POSITIONAL":
        return "JSON array"
    if field["kind"] == "VAR_KEYWORD":
        return "JSON object"
    control = field["control"]
    return {
        "auto": "JSON or text",
        "json": "JSON",
        "utf8": "UTF-8 bytes",
        "boolean": "Enter toggles",
    }.get(control, control)


class ProjectBrowser:
    """A temporary view over the same launch-folder picker as Flutter."""

    refreshable = False

    def __init__(self):
        from ._launcher import Launcher

        self.launcher = Launcher()
        self.recent = []

    def open(self, s):
        from .tui import Screen

        nested = Screen(s.window)
        nested.back = True
        # Freeze the order while browsing so Back still selects the same row.
        self.pinned = tuple(self.recent)
        self.stack = []
        self.location = {}
        try:
            self.refresh()
            nested.loop(self)
        finally:
            # Drop queries and previews. Only the session's names survive.
            self.pinned = ()
            self.stack.clear()
            self.location = {}
            self.data = {}

    def refresh(self):
        self.data = self.launcher.respond({"action": "launcher", **self.location})

    def enter(self, s, location):
        self.stack.append((self.location, s.index, s.top))
        self.location = location
        s.index = s.top = 0
        self.refresh()
        if "module" in location and "error" not in self.data:
            self.visited(location["module"])

    def visited(self, module):
        root = module.split(".")[0]
        self.recent = [root, *(m for m in self.recent if m != root)][:5]

    def back(self, s):
        if not self.stack:
            s.stop()
            return
        self.location, s.index, s.top = self.stack.pop()
        self.refresh()

    def search(self, s):
        query = s.ask(
            "Find a project function", self.location.get("query", ""), limit=128
        )
        if query and query.strip():
            if "query" in self.location:
                self.location = {"query": query.strip()}
                self.refresh()
                s.index = s.top = 0
            else:
                self.enter(s, {"query": query.strip()})

    def review(self, s, module, name=""):
        data = self.launcher.respond(
            {"action": "launcher", "module": module, "name": name}
        )
        if "error" in data:
            s.dialog("Project changed", [data["error"]], "Close", info=True)
            return
        self.visited(module)
        lines = [module]
        if name:
            lines += [name + (data["signature"] or ""), data["doc"] or ""]
            if data["origin"] != f"{module}.{name}":
                lines.append(f"From {data['origin']}")
            for field in data["fields"] or []:
                required = "required" if field["required"] else "optional"
                details = [
                    field["name"],
                    field.get("type") or field.get("control"),
                    required,
                ]
                if field.get("default") is not None:
                    details.append(f"Default {field['default']}")
                lines.append(" · ".join(filter(None, details)))
            if data.get("examples"):
                lines.append("Example inputs")
                for example in data["examples"]:
                    if example["name"]:
                        lines.append(example["name"])
                    lines.append(example["inputs"])
        lines.extend(data["warnings"])
        lines += ["", "Review source and imports before running."]
        for label, command in data["commands"].items():
            # App and package picks share the exact reviewed target with TUI.
            # Named functions already have their own eligibility-checked links.
            if label in {"Open app", "Browse"} and command.startswith("hug ui "):
                lines.append("hug tui " + command.removeprefix("hug ui "))
            lines.append(command)
        s.dialog("Static preview", lines, "Close", info=True)

    @property
    def title(self):
        if "query" in self.location:
            return "Results · " + self.location["query"]
        return self.location.get("module") or "Current project"

    def render(self, s):
        data = self.data
        s.shortcut("/", "Search", partial(self.search, s))
        s.shortcut("F5", "Refresh", self.refresh)
        if self.stack:
            s.shortcut("Esc", "Back", partial(self.back, s))
        if "error" in data:
            s.paragraph(data["error"])
        elif "matches" in data:
            for match in data["matches"]:
                self.function(s, match)
            if not data["matches"]:
                s.paragraph("No matches. Press / to change the search.")
            if data["truncated"]:
                s.paragraph("More matches available. Narrow the search with /.")
            if data["skipped"]:
                s.paragraph(f"Skipped {data['skipped']} modules.")
        elif "module" in data:
            for child in data["modules"]:
                self.module(s, child)
            for item in data["functions"]:
                s.button(item["name"], self.review, s, data["module"], item["name"])
            if not data["modules"] and not data["functions"]:
                s.paragraph("No visible modules or functions.")
            s.button("Review app commands", self.review, s, data["module"])
        else:
            for item in data["saved_functions"]:
                self.function(s, item, "Saved · ")
            s.button("[/] Find a function", self.search, s)
            names = [p["name"] for p in data["projects"]]
            for name in self.pinned:
                if name in names:
                    self.module(s, name, "Recent · ")
            remaining = [name for name in names if name not in self.pinned]
            if remaining:
                s.heading("Launch folder")
                for name in remaining:
                    self.module(s, name)
            if not names:
                s.paragraph(
                    data.get("notice")
                    or "No visible modules. Try the new Python starter from F5 in the library."
                )
            s.button("How to open this project", self.help, s)
        s.button("Back", self.back, s)

    def help(self, s):
        s.dialog(
            "Launch folder",
            [self.data["docs"], "hug docs --manual"],
            "Close",
            info=True,
        )

    def function(self, s, item, prefix=""):
        module, name = item["module"], item["name"]
        s.button(f"{prefix}{module}.{name}", self.review, s, module, name)

    def module(self, s, name, prefix=""):
        s.button(prefix + name, self.enter, s, {"module": name, "name": ""})

    def tick(self, s):
        pass

    def key(self, s, key):
        pass


class Library:
    refreshable = False

    def __init__(self, explorer):
        self.objects = None
        self.browser = ProjectBrowser()
        self.load_catalog(explorer, explorer.request({"action": "inventory"}))

    def load_catalog(self, explorer, inventory):
        self.explorer = explorer
        if error := inventory.get("error"):
            raise ValueError(error)
        self.external = inventory.get("external", False)
        self.modules = {m["name"]: m for m in inventory["modules"]}
        self.reviewed = inventory.get("reviewed", {})
        self.approvals = set()
        self.history = []
        self.recent = []
        self.last = None
        self.module = None
        self.open_symbol(None)
        self.query = self.notice = ""
        self.focus = True
        if name := inventory["module"]:
            self.describe(name)
            if symbol := inventory["symbol"]:
                if item := self.symbols.get(symbol):
                    self.open_symbol(item)
                elif not self.notice:
                    self.notice = f"No declaration for {symbol}. Choose a listed name."

    @property
    def title(self):
        if self.symbol:
            return self.module["name"] + "." + self.symbol["name"]
        return (
            self.module["name"]
            if self.module
            else ("Installed package" if self.external else "Python standard library")
        )

    def describe(self, name):
        self.module = self.modules[name]
        self.symbols = {}
        self.notice = self.module["reason"]
        if self.module["available"]:
            data = self.explorer.request({"action": "describe", "module": name})
            self.notice = data.get("error", "")
            if not self.notice:
                self.module = data
                self.modules.update(
                    (child["name"], child) for child in data.get("children", ())
                )
                self.symbols = {item["name"]: item for item in data["symbols"]}

    def open_symbol(self, item, *, constructor=None):
        self.symbol = item
        self.constructor = constructor
        self.values = {}
        self.reply = {}

    def choose(self, s, item, module):
        self.history.append((self.module, self.query, s.index, s.top))
        if module:
            self.query = ""
            self.describe(item["name"])
        else:
            self.open_symbol(item)
        self.focus = True

    def lookup(self, s, module, symbol):
        self.choose(s, self.modules[module], True)
        if symbol in self.symbols:
            self.history.append((self.module, "", 0, 0))
            self.open_symbol(self.symbols[symbol])
        else:
            self.notice = (
                self.notice or f"No declaration for {symbol} on this interpreter."
            )

    def back(self, s):
        s.message = ""
        if self.constructor:
            item, values = self.constructor
            self.open_symbol(item)
            self.values = values
            self.focus = True
            return
        if not self.module:
            return
        if self.history:
            previous, self.query, s.index, s.top = self.history.pop()
            if not self.symbol:
                self.notice = ""
                self.module = previous
                if previous:
                    # Re-establish the worker's current module after a package visit.
                    self.describe(previous["name"])
        else:
            if not self.symbol:
                self.module = None
                self.notice = self.query = ""
            self.focus = True
        self.open_symbol(None)

    def reopen(self, s):
        index = s.choose(
            "Recent calls · open without running", [m + "." + n for m, n in self.recent]
        )
        if index is None:
            return
        module, name = self.recent[index]
        s.message = ""
        self.history.clear()
        self.query = ""
        self.open_symbol(None)
        self.describe(module)
        if name in self.symbols:
            self.open_symbol(self.symbols[name])
        else:
            self.notice = "Declaration changed. Choose a listed function."
        self.focus = True

    def forget(self, s):
        if self.last and self.reply is self.last[1]:
            self.reply = {}
            self.focus = True
        self.last = None
        s.message = "Result forgotten. Existing inputs are unchanged."

    def use_last(self, s):
        title, reply = self.last
        value = reply["result"]
        if data := reply.get("bytes"):
            choices = {"Python display": value, "Hex": data["hex"]}
            if "utf8" in data:
                choices["UTF-8"] = data["utf8"]
            selected = s.choose(
                title, [k + " · " + json.dumps(v)[:90] for k, v in choices.items()]
            )
            if selected is None:
                return
            key, value = list(choices.items())[selected]
            title += " · " + key
        path = "$"
        parents = []
        while isinstance(value, (dict, list)):
            entries = list(
                value.items() if isinstance(value, dict) else enumerate(value)
            )
            labels = ["Use this value · " + str(len(entries)) + " items"]
            if parents:
                labels.append("Up one level")
            offset = len(labels)
            for key, item in entries:
                summary = (
                    f"{len(item)} items"
                    if isinstance(item, (dict, list))
                    else json.dumps(item, ensure_ascii=False)
                )
                labels.append(
                    f"[{json.dumps(key, ensure_ascii=False)}] · {summary[:96]}"
                )
            selection = s.choose(f"{title} · {path}", labels)
            if selection is None:
                return
            if selection == 0:
                break
            if parents and selection == 1:
                path, value = parents.pop()
                continue
            parents.append((path, value))
            key, value = entries[selection - offset]
            path += f"[{json.dumps(key, ensure_ascii=False)}]"
        if parents:
            title += " · " + path
        fields = self.symbol["parameters"]
        index = s.choose(
            f"Insert result of {title} · review before running",
            [p["name"] for p in fields],
        )
        if index is None:
            return
        field = fields[index]
        text = (
            value
            if isinstance(value, str) and field["control"] not in {"auto", "json"}
            else json.dumps(value, ensure_ascii=False)
        )
        if len(text) > 4096:
            s.message = "Result too long to edit. Choose a smaller input."
            return
        if field["control"] == "choice" and text not in field["choices"]:
            s.message = "The result is not one of the listed choices."
            return
        if s.confirm(f"Replace {field['name']} with {text[:120]}?"):
            self.set_value(field, text)
            self.focus = True

    def methods(self, s):
        prefix = self.symbol["name"] + "."
        choices = [
            item
            for name, item in self.symbols.items()
            if name.startswith(prefix)
            and item["kind"] in ("method", "property")
            and not item["reason"]
        ]
        if not choices:
            s.message = "No reviewed methods available."
            return
        index = s.choose(
            "Recreate this object on Run · choose a method",
            [c["name"] for c in choices],
        )
        if index is None:
            return
        item = choices[index]
        s.message = ""
        drafts = {"new." + name: value for name, value in self.values.items()}
        self.open_symbol(item, constructor=(self.symbol, self.values))
        self.values = {
            p["name"]: drafts[p["name"]]
            for p in item["parameters"]
            if p["name"] in drafts
        }
        self.focus = True

    def about(self, s):
        s.dialog(
            self.module["name"],
            [self.module["origin"], *self.module.get("doc", "").splitlines()],
            "Close",
            info=True,
        )

    def search(self, s):
        query = s.ask("Filter names · blank clears", self.query, limit=128)
        if query is not None:
            self.query = query.strip()
            self.focus = True

    def edit(self, s, field):
        name = field["name"]
        control = field["control"]
        if control == "choice":
            choices = field["choices"]
            options = choices if field["required"] else [*choices, "Use default"]
            selected = s.choose(name, options)
            if selected is None:
                return
            value = choices[selected] if selected < len(choices) else ""
        elif control == "boolean":
            current = self.values.get(name, field["default"].lower())
            value = "false" if current == "true" else "true"
        else:
            hint = field_hint(field)
            if not field["required"]:
                hint += " · blank uses default"
            value = s.ask(f"{name} · {hint}", self.values.get(name, ""))
            if value is None:
                return
        self.set_value(field, value)
        s.step(1)

    def set_value(self, field, value):
        name = field["name"]
        if value or field["required"]:
            self.values[name] = value
        else:
            self.values.pop(name, None)
        self.reply = {}

    def variant(self, s):
        item = self.symbol
        index = s.choose(
            "Change signature resets form · Esc cancels",
            [
                f"{i + 1} {'(current) ' if i == item['variant'] else ''}{choice['signature']}"
                for i, choice in enumerate(item["variants"])
            ],
        )
        if index is None or index == item["variant"]:
            return
        s.message = ""
        self.open_symbol(
            {**item, **item["variants"][index], "variant": index},
            constructor=self.constructor,
        )
        self.focus = True

    def approval_key(self):
        return (
            self.module["name"],
            self.symbol["name"],
            self.module["origin"],
            self.module["revision"],
        )

    def forget_approval(self, s):
        self.approvals.discard(self.approval_key())
        s.message = "Approval cleared. The next run will ask again."

    def launcher(self, s):
        from . import _distributions
        from ._explorer import Explorer

        choice = s.choose(
            "Explore Python",
            [
                "Standard library",
                "Installed packages",
                "Open a dotted name",
                "Current project and saves",
                "Review a new Python starter",
                "Documentation",
                "Examples · editable forms",
            ],
        )
        if choice is None:
            return
        if choice == 5:
            s.dialog(
                "Documentation",
                [
                    "For an editable form, choose Examples from F5. Change the inputs and press r to run.",
                    "For project examples, choose Current project and saves, then / to find a function. Preview shows available public inputs without running code.",
                    "From your shell:",
                    "hug docs --manual",
                    "hug tui --help",
                    "hug --help",
                ],
                "Close",
                info=True,
            )
            return
        if choice in (3, 4):
            self.projects(s, choice == 4)
            return
        target = "stdlib"
        draft = {}
        if choice == 6:
            examples = [
                ("math.sqrt", {"x": "144"}),
                ("datetime.date", {"year": "2024", "month": "2", "day": "29"}),
                ("statistics.mean", {"data": "[10, 20, 30]"}),
                ("collections.Counter", {"iterable": "aba"}),
                ("pathlib.PurePath", {"args": '["reports", "trial.csv"]'}),
            ]
            index = s.choose("Open without running", [name for name, _ in examples])
            if index is None:
                return
            target, draft = examples[index]
        elif choice == 1:
            query = s.ask("Find packages · blank lists all")
            if query is None:
                return
            packages = [
                (item["name"], root)
                for item in _distributions.discover(query)
                for root in item["roots"]
            ]
            if not packages:
                s.message = "No matching installed imports. Try a distribution name."
                return
            selected = s.choose(
                "Choose an installed import",
                [f"{name} · {root}" for name, root in packages],
            )
            if selected is None:
                return
            target = packages[selected][1]
        elif choice == 2:
            target = s.ask("Python name · e.g. datetime.date or PIL.Image.new")
            if not target:
                return
            target = target.strip()
        if self.symbol and self.values:
            prompt = "Leave this form and discard its inputs?"
            if self.objects and self.objects.objects:
                prompt += " Your live objects stay available."
            if not s.confirm(prompt, review=()):
                return
        try:
            explorer = Explorer(target, local_results=True)
            inventory = explorer.request({"action": "inventory"})
            if "error" in inventory:
                raise ValueError(inventory["error"])
        except ValueError as exc:
            s.message = str(exc)
            return
        self.load_catalog(explorer, inventory)
        s.index = s.top = 0
        s.message = ""
        if draft and self.symbol and not self.symbol["reason"]:
            if draft.keys() <= {p["name"] for p in self.symbol["parameters"]}:
                self.values = draft
                s.message = "Example · edit or press r to run"
            else:
                s.message = "Example inputs differ on this interpreter."

    def projects(self, s, create):
        if not create:
            self.browser.open(s)
            return
        launcher = self.browser.launcher
        info = launcher.respond({"action": "launcher"})
        filename = info["file"]
        if not s.dialog(
            f"Review {filename}", info["create"].splitlines(), "Continue", info=True
        ):
            return
        if s.confirm(f"Create {filename} in this directory without running it?"):
            reply = launcher.respond(
                {"action": "create_project", "review": info["review"]}
            )
            s.message = reply.get("error") or f"Saved {filename} · F5 for projects"

    def open_objects(self, s):
        if self.objects is None:
            from ._tui_objects import Objects
            from ._workspace import Workspace

            self.objects = Objects(Workspace(), self.browser)
        self.objects.open(s, self.module["name"], self.symbol, self.values)

    def close(self):
        if self.objects is not None:
            self.objects.workspace.close()
            self.objects = None

    def return_to_inputs(self):
        self.focus = True

    def run(self, s):
        s.message = ""
        if self.external and self.approval_key() not in self.approvals:
            choice = s.confirm_library(
                f"Run {self.title}? Imports and calls Python with your account's access. "
                f"Origin: {self.module['origin']}"
            )
            if choice not in ("once", "session"):
                return
            if choice == "session":
                self.approvals.add(self.approval_key())
        self.reply = self.explorer.request(
            {
                "action": "run",
                **({"trust": True} if self.external else {}),
                "module": self.module["name"],
                "symbol": self.symbol["name"],
                "values": self.values.copy(),
                **(
                    {"variant": self.symbol["variant"]}
                    if self.symbol.get("variants")
                    else {}
                ),
            }
        )
        if "result" in self.reply:
            key = (self.module["name"], self.symbol["name"])
            self.recent = [key] + [item for item in self.recent if item != key][:11]
            self.last = None if self.reply["truncated"] else (self.title, self.reply)
        self.show_result = True

    def form(self, s):
        item = self.symbol
        source = f"{item['kind']} · {item['source']}"
        if reference := item.get("doc_source"):
            source += f" · Help from {reference}"
        s.line(source)
        s.line(item["name"] + item["signature"])
        doc, examples = parts(item["doc"])
        summary = " ".join(doc.partition("\n\n")[0].split())
        if summary:
            s.paragraph(summary if len(summary) <= 240 else summary[:237] + "…")
        if choices := item.get("variants"):
            s.button(
                f"Signature {item['variant'] + 1} of {len(choices)}  [o] Change",
                self.variant,
                s,
            )
        self.first(s)
        if reason := item["reason"]:
            s.paragraph("Browse only · " + reason.removeprefix("Browse only. "))
            if item.get("value"):
                s.paragraph(item["value"])
        else:
            for field in item["parameters"]:
                name = field["name"]
                value = self.values.get(name)
                if value is None:
                    default = field["default"]
                    if field["required"]:
                        value = "required"
                    elif default in ("", "..."):
                        value = "optional"
                    else:
                        value = "default " + default
                elif not value:
                    value = "(empty text)"
                s.button(
                    f"{name}  ‹ {value} ›  {field_hint(field)}", self.edit, s, field
                )
            if not self.external:
                s.paragraph("Run imports this module and calls Python locally.")
            s.button("Run " + self.title + "  [r]", self.run, s)
            if item["kind"] in {"function", "class"}:
                s.button(
                    "[w] Objects · reuse results, call methods and save Python",
                    self.open_objects,
                    s,
                )
            if self.external and self.approval_key() in self.approvals:
                s.shortcut("t", "Forget approval", partial(self.forget_approval, s))
                s.button(
                    "Approved for this session · Forget approval  [t]",
                    self.forget_approval,
                    s,
                )
            if self.reply:
                if self.show_result:
                    s.index = len(s.rows)
                    s.top = max(0, s.index - 3)
                    self.show_result = False
                if error := self.reply.get("error"):
                    if item["parameters"]:
                        s.shortcut("e", "Edit inputs", self.return_to_inputs)
                        s.button("[e] Back to inputs", self.return_to_inputs)
                    s.paragraph("Error · " + error)
                else:
                    s.line(
                        "Result" + (" · truncated" if self.reply["truncated"] else ""),
                        color=2,
                    )
                    if self.reply.get("iterator_preview") is True:
                        s.paragraph(
                            "This iterator preview cannot continue. "
                            "[r] Run calls Python again."
                        )
                        if item["kind"] in {"function", "class"}:
                            s.paragraph(
                                "[w] Objects · Review current inputs. "
                                "Run there to start fresh, then [c] Take items."
                            )
                    s.paragraph(self.reply["display"] or repr(self.reply["result"]))
                    if hint := self.reply.get("guidance"):
                        s.paragraph(hint)
        if item["kind"] == "class" and not item["reason"]:
            s.button("[m] Choose a method using these inputs", self.methods, s)
        parent = self.module["name"]
        if self.constructor:
            parent += "." + self.constructor[0]["name"]
        s.button("Back to " + parent, self.back, s)
        s.button("[F5] Launcher", self.launcher, s)
        s.heading("Declaration")
        s.paragraph(item["name"] + item["signature"])
        if not item.get("variants"):
            for signature in item.get("overloads", []):
                if signature != item["signature"]:
                    s.paragraph(signature)
        if source := item.get("defined_in"):
            s.paragraph(f"Defined in {source}")
        s.paragraph(self.module["origin"])
        for field in item["parameters"]:
            for detail in type_details(field):
                s.paragraph(field["name"] + " · " + detail)
        for detail in type_details(item.get("return_type", {})):
            s.paragraph("Return · " + detail)
        for diagnostic in self.module.get("diagnostics", ()):
            if diagnostic.startswith(item["name"] + ":"):
                s.paragraph(diagnostic)
        if doc and (len(summary) > 240 or "\n\n" in doc):
            s.heading("Documentation")
            s.paragraph(doc)
        if examples:
            s.heading("Docstring examples")
            s.paragraph(examples)
        if (
            item["signature"]
            and not item.get("requires_own_interface")
            and item["kind"] in {"function", "class", "classmethod", "staticmethod"}
        ):
            s.paragraph(
                "Preview an editable wrapper with hug adapt "
                + self.title
                + " --preview"
            )

    def first(self, s):
        if self.focus:
            s.top = 0
            s.index = len(s.rows)
            self.focus = False

    def render(self, s):
        s.typeahead = not self.symbol
        if not self.symbol and self.query:
            s.shortcut("Esc", "Clear", partial(self.key, s, "\x15"))
        elif self.symbol:
            s.shortcut("Esc", "Back", partial(self.back, s), "b")
        elif self.module:
            s.shortcut("Esc", "Back", partial(self.back, s))
        if not self.symbol:
            s.shortcut("/", "Filter", partial(self.search, s))
        else:
            if not self.symbol["reason"]:
                s.shortcut("r", "Run", partial(self.run, s))
                if self.symbol["kind"] in {"function", "class"}:
                    s.shortcut("w", "Objects", partial(self.open_objects, s))
                    if self.focus and not self.reply and not s.message:
                        if self.objects and self.objects.objects:
                            s.message = "[w] Objects · reuse live results"
                        elif s.cols < 41:  # The fourth shortcut no longer fits.
                            s.message = "[w] Objects for reuse · F5 Launcher"
            if self.symbol.get("variants"):
                s.shortcut("o", "Overloads", partial(self.variant, s))
        s.shortcut("F5", "Launcher", partial(self.launcher, s))
        if self.recent:
            s.shortcut("h" if self.symbol else "F3", "Recent", partial(self.reopen, s))
        if self.symbol and not self.symbol["reason"]:
            if self.symbol["kind"] == "class":
                s.shortcut("m", "Methods", partial(self.methods, s))
            if self.last and self.symbol["parameters"]:
                s.shortcut("v", "Use result", partial(self.use_last, s))
        if self.last:
            s.shortcut(
                "x" if self.symbol else "F4", "Forget result", partial(self.forget, s)
            )
        if self.module:
            s.shortcut(
                "i" if self.symbol else "F2", "Module info", partial(self.about, s)
            )
        if self.symbol:
            self.form(s)
            return
        if self.module:
            s.button("Back", self.back, s)
        s.button("Filter  [/]  " + (self.query or "Type to search"), self.search, s)
        if self.module:
            s.button("Module info  [F2]  " + self.module["origin"], self.about, s)
        if not self.module and not self.query:
            s.button("F5  Projects, packages, docs", self.launcher, s)
        if self.notice:
            s.paragraph(self.notice)
        name = self.module["name"] if self.module else ""
        query = self.query.casefold()
        modules = [
            m
            for key, m in self.modules.items()
            if (key.rpartition(".")[0] == name or (query and not name))
            and query in key.casefold()
        ]
        symbols = (
            [v for key, v in self.symbols.items() if query in key.casefold()]
            if name
            else []
        )

        def rank(module, item):
            key = item["name"].casefold()
            # Inside PIL, "Image" should select PIL.Image before PIL.AvifImagePlugin.
            if module and name and "." not in query:
                key = key.rpartition(".")[2]
            return key != query, not key.startswith(query), item["name"].startswith("_")

        for group, items, module in (
            ("Modules", modules, True),
            ("Declarations", symbols, False),
        ):
            if not items:
                continue
            items.sort(key=partial(rank, module))
            s.heading(f"{group} · {len(items)}")
            self.first(s)
            for item in items:
                label = f"{item['name']}  ·  {item['kind']}"
                if item["reason"]:
                    label += "  ·  browse only"
                s.button(label, self.choose, s, item, module)
        if not name and len(query) >= 2:
            matches = [
                (module, symbol)
                for module, hints in self.reviewed.items()
                for symbol in hints
                if query in symbol.casefold()
                or ("." in query and f"{module}.{symbol}".casefold().startswith(query))
            ]
            if matches:
                s.heading(
                    f"Reviewed names · check availability on open · {len(matches)}"
                )
                self.first(s)
                for module, symbol in sorted(
                    matches,
                    key=lambda pair: (
                        ".".join(pair).casefold() != query,
                        pair[1].casefold() != query,
                        not pair[1].casefold().startswith(query),
                        len(pair[0]),
                        pair,
                    ),
                ):
                    s.button(f"{module}.{symbol}", self.lookup, s, module, symbol)
                return
        if not modules and not symbols:
            s.paragraph(
                "No matches. Backspace to edit or Esc to clear."
                if query
                else "No declarations."
            )
            if self.focus:
                s.index = int(bool(name))
                self.focus = False

    def key(self, s, key):
        if self.symbol:
            return
        if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
            self.query = self.query[:-1]
        elif key == "\x15":
            self.query = ""
        elif isinstance(key, str) and key.isprintable() and len(self.query) < 128:
            self.query += key
        else:
            return
        s.message = ""
        self.focus = True

    def tick(self, s):
        pass

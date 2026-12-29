"""A local terminal view over the shared child-owned object workspace."""

import curses
import json
import os
import textwrap
from concurrent.futures import ThreadPoolExecutor, wait


class Objects:
    refreshable = False

    def __init__(self, workspace, browser=None):
        from ._tui_explorer import ProjectBrowser

        self.browser = browser or ProjectBrowser()
        self.workspace = workspace
        self.objects = []
        self.result = None
        self.grants = set()
        self.stale = False
        self.base = {}
        self.table = {}

    def open(self, screen, module, symbol, values=None):
        from .tui import Screen

        self.module = module
        self.symbol = symbol
        self.title = f"Objects · {module}.{symbol['name']}"
        self.base = symbol
        self.prepare()
        reviewed = not self.stale and self.describe(
            screen, module=module, name=symbol["name"]
        )
        if self.stale:
            # A changed import can prevent every new description. Keep
            # inspection, release and explicit reset reachable from the library.
            values = None
        elif not reviewed:
            return
        elif "variant" in symbol:
            index = symbol["variant"]
            choices = self.description.get("variants", [])
            if (
                not 0 <= index < len(choices)
                or choices[index]["signature"] != symbol["signature"]
            ):
                screen.dialog(
                    "Review changed signature",
                    [
                        "Reopen the library and choose a current signature. No inputs were copied."
                    ],
                    "Close",
                    info=True,
                )
                return
            self.select_signature(index)
        self.base = self.description
        if values:
            from ._stdlib_inputs import _rule

            names = {p["name"] for p in self.parameters()}
            if values.keys() <= names and not any(
                _rule(module, symbol["name"], key) for key in values
            ):
                self.draft = values.copy()
            else:
                screen.dialog(
                    "Review object inputs",
                    [
                        "This form uses different conversions. Enter arguments for the Python call."
                    ],
                    "Close",
                    info=True,
                )
        nested = Screen(screen.window)
        nested.back = True
        if self.stale:
            nested.message = "Source changed · [x] Reset"
        elif self.objects:
            nested.message = "Esc keeps objects · u Save function"
        elif self.parameters():
            nested.message = "[f] Edit inputs · [a] JSON arguments"
        else:
            nested.message = "[a] Arguments · [k] Keywords"
        nested.loop(self)
        screen.message = "F5 new call · w reuses live objects" if self.objects else ""

    def prepare(self, method=None):
        self.description = {} if method else self.base
        self.draft = {}
        self.method = method
        self.raw = False
        self.args = []
        self.kwargs = {}
        self.label = ""
        self.refs = []
        self.suggestions = []

    def review(self, s, **fields):
        reply = self.request(s, "describe", **fields)
        return reply["description"] if reply else None

    def describe(self, s, **fields):
        description = self.review(s, **fields)
        if description is None:
            return False
        self.description = description
        key = (fields.get("module") or fields.get("token"), fields["name"])
        if self.description.get("has_grant"):
            self.grants.add(key)
        else:
            self.grants.discard(key)
        return True

    def parameters(self):
        return self.description.get("parameters", [])

    def select_signature(self, index):
        self.description = {
            **self.description,
            **self.description["variants"][index],
            "variant": index,
            "revision": self.description["revision"],
        }
        self.draft.clear()
        self.raw = False
        self.args, self.kwargs, self.refs = [], {}, []

    def change_signature(self, s):
        variants = self.description["variants"]
        current = self.description.get("variant", 0)
        index = s.choose(
            "Change signature and clear inputs",
            [
                ("(current) " if i == current else "") + v["signature"]
                for i, v in enumerate(variants)
            ],
        )
        if index is not None and index != self.description.get("variant"):
            self.select_signature(index)

    def field_value(self, name):
        value = self.draft[name]
        if type(value) is dict:
            return f"{name} ← {value['$ref']}"
        return f"{name}={value}"

    def reference_advice(self, parameter, value):
        expected = parameter.get("reference_types")
        if not expected or type(value) is not dict:
            return None
        for item in self.objects:
            if item["label"] == value["$ref"] and item["type"] not in expected:
                return (
                    f"Check {parameter['name']}: declared {parameter['annotation']}. "
                    f"{item['label']} passes through unchanged as {item['type']}."
                )
        return None

    def field(self, s, bind=False):
        from ._tui_explorer import field_hint

        params = self.parameters()
        index = s.choose(
            "Use a retained value" if bind else "Edit a parameter",
            [
                (self.field_value(p["name"]) if p["name"] in self.draft else p["name"])
                + f" · {field_hint(p)}"
                + (
                    ""
                    if p["name"] in self.draft
                    else " · required"
                    if p["required"]
                    else " · default " + (p["default"] or "optional")
                )
                for p in params
            ],
        )
        if index is None:
            return
        p = params[index]
        name = p["name"]
        current = self.draft.get(name, "")
        if bind:
            if p["kind"].startswith("VAR_"):
                s.message = "Use a nested reference in the JSON array or object."
                return
            index = s.choose(
                "Choose an object for " + name,
                [item["label"] + " · " + item["type"] for item in self.objects],
            )
            if index is None:
                return
            value = {"$ref": self.objects[index]["label"]}
        elif p["control"] in {"boolean", "choice"}:
            choices = ["true", "false"] if p["control"] == "boolean" else p["choices"]
            index = s.choose(
                name, choices if p["required"] else [*choices, "Use default"]
            )
            if index is None:
                return
            value = choices[index] if index < len(choices) else ""
        else:
            value = s.ask(
                f"{name} · {field_hint(p)}"
                + ("" if p["required"] else " · blank for default"),
                current if type(current) is str else "",
            )
            if value is None:
                return
        if (self.args or self.kwargs or self.refs) and not s.confirm(
            "Replace raw arguments with parameter inputs?", review=()
        ):
            return
        self.args, self.kwargs, self.refs = [], {}, []
        self.raw = False
        if bind:
            s.message = (
                self.reference_advice(p, value) or f"{name} ← {value['$ref']} · [r] Run"
            )
        if value or p["required"]:
            self.draft[name] = value
        else:
            self.draft.pop(name, None)

    def typed(self):
        # An explicit [] or {} still selects the raw callable.
        return not (self.raw or self.args or self.kwargs or self.refs)

    def inputs(self):
        from ._explorer_call import _arguments

        if self.typed():
            # Reuse one-shot argument ordering. Never instantiate an input
            # object in this process. References are resolved in the child.
            fields = [
                # A bound value is already an object. Apply no literal
                # conversion (including TypedDict JSON parsing) to its label.
                {
                    "name": p["name"],
                    "kind": p["kind"],
                    "required": p["required"],
                    "control": "text",
                }
                if type(self.draft.get(p["name"])) is dict
                else p
                for p in self.parameters()
            ]
            args, kwargs = _arguments(fields, self.draft)
        else:
            args, kwargs = self.args, self.kwargs
        labels = {item["label"]: item["token"] for item in self.objects}

        def resolve(value):
            if type(value) is bytes:
                return {"$utf8": value.decode("utf-8")}
            if type(value) is dict:
                if value.keys() == {"$ref"}:
                    label = value["$ref"]
                    if type(label) is not str or label not in labels:
                        raise ValueError("Choose a live object label for $ref.")
                    return {"$ref": labels[label]}
                return {key: resolve(item) for key, item in value.items()}
            if type(value) is list:
                return [resolve(item) for item in value]
            return value

        return resolve(args) + [{"$ref": item["token"]} for item in self.refs], resolve(
            kwargs
        )

    def discard(self):
        self.stale = False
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
        if op in {"call", "invoke", "take", "decode", "inspect", "describe"}:
            reply = self.interruptible(s, message)
            if reply is None:
                return None
        else:
            reply = self.workspace.request(message)
        if (
            op in ("source", "function_options")
            and not reply["ok"]
            and reply.get("recoverable")
        ):
            if reply.get("guarded"):
                prompt = "Use only steps before the first replay stop? The guarded operation and all later steps will be omitted."
            elif reply.get("interrupted"):
                prompt = "The worker stopped. Use only the Python before interruption? Check files and other effects before running it."
            else:
                prompt = (
                    "A failed operation may have changed live objects. "
                    "Use only the Python before that failure? The failed call and all later steps will be omitted."
                )
            if not s.confirm(prompt, review=()):
                return None
            reply = self.workspace.request({"op": op, "prefix": True})
        if not reply["ok"]:
            if reply.get("expired"):
                self.discard()
            elif reply["error"].startswith("Source changed."):
                self.stale = True
                self.grants.clear()
                s.top = s.index = 0
            s.dialog("Workspace error", [reply["error"]], "Close", info=True)
            return None
        self.objects = reply["objects"]
        if "result" in reply:
            self.result = reply["result"]
            if "offset" not in fields:
                self.table = {}
                self.prepare()
                s.message = (
                    "Source changed · [x] Reset"
                    if self.stale
                    else "Esc keeps objects · u Save function"
                )
            s.top = s.index = 0
        return reply

    def page(self, s, offset):
        self.request(
            s, "inspect", token=self.result["token"], offset=offset, **self.table
        )

    def table_options(self, s):
        preview = self.result["preview"]
        columns = preview.get("all_columns", preview["columns"])
        options = [
            "Search visible cells",
            "Sort ascending",
            "Sort descending",
            "Show one column",
            "Reset view",
        ]
        choice = s.choose("Table view · first 1,000 rows for search and sort", options)
        if choice is None:
            return
        settings = self.table.copy()
        if choice == 0:
            query = s.ask(
                "Find rows · blank clears", settings.get("query", ""), limit=256
            )
            if query is None:
                return
            settings["query"] = query
        elif choice == 4:
            settings.clear()
        else:
            index = s.choose(options[choice], columns)
            if index is None:
                return
            if choice == 3:
                settings = {"columns": [index]}
            else:
                if "columns" in settings and index not in settings["columns"]:
                    settings.pop("columns")
                settings.update(sort=index, descending=choice == 2)
        if self.request(s, "inspect", token=self.result["token"], offset=0, **settings):
            self.table = settings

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
        if self.draft and not s.confirm(
            "Replace parameter inputs with raw arguments?", review=()
        ):
            return
        self.draft.clear()
        self.raw = True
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
                if self.draft:
                    s.message = "Use Bind to choose a parameter for this object."
                    return
                self.refs.append(item)
                s.message = f"Argument {len(self.args) + len(self.refs)} ← {item['label']} · [r] Run"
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
                f"Advance once by up to {text} items? Iteration can run Python and change state.",
                review=[f"Object · {self.result['label']}"],
            ):
                self.request(s, "take", limit=int(text), **fields)
        else:
            options = ["utf-8", "ascii", "hex"]
            index = s.choose("Convert retained bytes", options)
            if index is not None and s.confirm(
                f"Convert bytes to {options[index]} once?",
                review=[f"Object · {self.result['label']}"],
            ):
                self.request(s, "decode", encoding=options[index], **fields)

    def select_item(self, s):
        text = s.ask('Key or index · "city" or 0', limit=256)
        if text is None:
            return
        try:
            key = json.loads(text)
            if type(key) not in (str, int):
                raise ValueError
        except ValueError:
            s.message = 'Enter a quoted JSON key like "city" or an integer index.'
            return
        description = self.review(s, module="operator", name="getitem")
        if description is None:
            return
        # A preview can be clipped, sorted or filtered. Never infer a Python
        # key from a displayed row number or column heading.
        selection = f"{self.result['label']}[{json.dumps(key)}]"
        if s.confirm(
            f"Run operator.getitem once for {selection}? Uses the original object, "
            "ignoring preview filters and sorting. Lookup can run Python with your "
            "account's access. The key may appear in Python export.",
            review=(),
        ):
            self.request(
                s,
                "call",
                module="operator",
                name="getitem",
                revision=description["revision"],
                args=[{"$ref": self.result["token"]}, key],
                kwargs={},
                approval="once",
            )

    def read_attribute(self, s):
        name = s.ask("Public attribute · may execute Python", limit=128)
        if not name:
            return
        if not name.isidentifier() or name.startswith("_"):
            s.message = "Enter one public attribute name."
            return
        description = self.review(s, module="builtins", name="getattr")
        if description is None:
            return
        if s.confirm(
            f"Read {self.result['label']}.{name} once? A property can execute trusted Python with your account's access.",
            review=(),
        ):
            self.request(
                s,
                "call",
                module="builtins",
                name="getattr",
                revision=description["revision"],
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
        if not self.describe(s, token=self.result["token"], name=self.method):
            self.prepare()
            return
        reply = self.request(
            s, "suggestions", token=self.result["token"], name=self.method
        )
        if reply:
            self.suggestions = reply["suggestions"]
            s.message = f"{self.result['label']}.{self.method} · [r] Run"

    def history(self, s):
        if reply := self.request(s, "history"):
            effects = {
                "review": "Reviewed operation",
                "unknown": "Effects unknown",
                "consequential": "Stops before replay",
            }
            lines = []
            for item in reply["history"]:
                status = item["status"]
                if "exception" in item:
                    status += f" ({item['exception']})"
                lines.append(
                    f"{item['label']} · {item['callable']} · {status} · {effects[item['replay']]}"
                )
            s.dialog(
                "Operation history", lines or ["No calls yet."], "Close", info=True
            )

    def effect_warning(self):
        if self.description.get("requires_once"):
            return "One-time approval required · review effects before running"
        if self.description.get("replay") == "unknown":
            return "Effects unknown · review before running"

    def call_review(self):
        # Show the user's labels, never the worker tokens in resolved inputs.
        lines = []
        if warning := self.effect_warning():
            lines.append(warning)
        if self.description.get("reason"):
            lines.append(self.description["reason"])
        if self.typed():
            if self.description.get("variants"):
                lines.append(self.description["signature"])
            lines.append("Inputs · " + json.dumps(self.draft, ensure_ascii=False))
            for p in self.parameters():
                if advice := self.reference_advice(p, self.draft.get(p["name"])):
                    lines.append(advice)
        else:
            args = self.args + [{"$ref": item["label"]} for item in self.refs]
            lines.append("Arguments · " + json.dumps(args, ensure_ascii=False))
            lines.append("Keywords · " + json.dumps(self.kwargs, ensure_ascii=False))
        lines.append("Result name · " + (self.label or "automatic"))
        return lines

    def run(self, s):
        if self.method:
            target = f"{self.result['label']}.{self.method}"
            fields = {"token": self.result["token"], "name": self.method}
            key = (fields["token"], self.method)
        else:
            target = f"{self.module}.{self.symbol['name']}"
            fields = {"module": self.module, "name": self.symbol["name"]}
            key = (self.module, fields["name"])
        try:
            args, kwargs = self.inputs()
        except (ValueError, RecursionError) as error:
            s.message = str(error)
            return
        revision = self.description.get("revision")
        if not revision:
            s.message = "Reopen Objects to review the operation."
            return
        if self.typed() and self.description.get("variants"):
            selected = self.description["variants"][self.description.get("variant", 0)]
            revision = selected["revision"]
        fields["revision"] = revision
        origin = self.description.get("origin")
        location = f" Origin · {origin}" if origin else ""
        if self.description.get("requires_once"):
            if not s.confirm(
                f"Run {target} once? This can change files and use your account. Inputs may appear in Python export.{location}",
                review=self.call_review(),
            ):
                return
            fields["approval"] = "once"
        elif key not in self.grants:
            choice = s.confirm_library(
                f"Run {target}? Trusted local Python can change files and access your account. Inputs may appear in Python export.{location}",
                review=self.call_review(),
            )
            if choice not in ("once", "session"):
                return
            fields["approval"] = choice
        if self.label:
            fields["label"] = self.label
        reply = self.request(
            s,
            "invoke" if self.method else "call",
            args=args,
            kwargs=kwargs,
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
        if s.confirm(question, review=()) and self.request(s, op, **fields):
            if op != "release":
                self.grants.clear()
            if op != "revoke":
                self.result = None
                self.prepare()
            if op == "reset" and self.stale:
                self.stale = False
                self.base = {}
                if not self.describe(s, module=self.module, name=self.symbol["name"]):
                    s.stop()
                    return
                self.base = self.description
                s.top = s.index = 0
                s.message = "Workspace reset · Review new inputs"
                return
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

    def function(self, s):
        if not (reply := self.request(s, "function_options")):
            return
        options = reply["options"]
        name = s.ask("Function name", "my_workflow", limit=80)
        if not name:
            return
        labels = options["results"][::-1]
        result = s.choose(
            "Return from earlier steps"
            if options.get("prefix")
            else "Return after all steps",
            labels,
        )
        if result is None:
            return
        titles = {
            "raw": "Original Python value",
            "text": "Text",
            "field": "Public field",
            "image": "Image mode, size and first pixel",
            "array": "Array as a list",
            "items": "First 100 items",
            "records": "Rows as records",
            "columns": "Columns as lists",
            "hex": "Bytes as hexadecimal",
            "utf-8": "Decode bytes as UTF-8",
            "ascii": "Decode bytes as ASCII",
            "float": "Finite float · may round",
            "integer": "Exact integer · no rounding",
        }
        formats = options["projections"]
        index = s.choose("Return format", [titles.get(key, key) for key in formats])
        if index is None:
            return
        projection = formats[index]
        field = None
        if projection == "field":
            field = s.ask("Public field · reading it may run code", limit=80)
            if not field:
                return
        parameters = {}
        require_inputs = False
        inputs = options["inputs"]
        while inputs:
            choices = [
                f"{item['operation']} · {parameters.get(item['id'], 'Fixed')} · "
                f"{item['label']} = {item['default']} ({item['type']})"
                for item in inputs
            ]
            actions = ["Preview function", *choices]
            if parameters:
                actions.append("Preview without defaults · require named inputs")
            choice = s.choose("Name inputs or keep values fixed", actions)
            if choice is None:
                return
            if choice == 0:
                break
            if choice > len(inputs):
                require_inputs = True
                break
            key = inputs[choice - 1]["id"]
            new = s.ask(
                "Input name · blank to keep fixed", parameters.get(key, ""), limit=80
            )
            if new is not None:
                if new.strip():
                    parameters[key] = new.strip()
                else:
                    parameters.pop(key, None)
        plan = {
            "revision": options["revision"],
            "name": name.strip(),
            "result": labels[result],
            "projection": projection,
            "parameters": parameters,
            "field": field,
        }
        if options.get("prefix"):
            plan["prefix"] = True
        if require_inputs:
            plan["require_inputs"] = True
        if not (preview := self.request(s, "function_preview", **plan)):
            return
        if not s.dialog(
            "Review function",
            [
                "Only the earlier steps shown below will run."
                if options.get("prefix")
                else "Each run repeats all steps.",
                "Named values omitted. Check fixed values for private data."
                if require_inputs
                else "The file includes fixed values and input defaults.",
                *preview["source"].splitlines(),
            ],
            "Choose file",
            info=True,
        ):
            return
        filename = "app.py"
        while filename := s.ask(
            "New .py file in launch folder · Esc cancels", filename, limit=103
        ):
            if self.request(
                s, "save_function", **plan, filename=filename, digest=preview["digest"]
            ):
                self.browser.launcher.remember(filename, plan["name"])
                receipt = f"Saved {filename} · F5 review"
                full = f"{receipt} · hug inspect {filename}:{plan['name']} --types"
                if len(full) <= s.cols - 2:
                    s.message = full
                elif len(receipt) <= s.cols - 2:
                    s.message = receipt
                else:
                    s.message = "Saved · F5 to review"
                return

    def render(self, s):
        def shortcut(key, label, callback, *args):
            def activate():
                s.message = ""
                callback(s, *args)

            s.shortcut(key, label, activate)
            return activate

        def action(key, text, callback, *args):
            activate = shortcut(key, text.split(" · ")[0], callback, *args)
            s.button(f"[{key}] {text}", activate)

        # The footer stays visible even when a long result fills the viewport.
        if self.stale:
            s.paragraph(
                "Source changed. Inspect or release objects before resetting the workspace."
            )
            action("x", "Reset workspace", self.clear, "reset")
            action("h", "Operation history", self.history)
            if self.objects:
                action(
                    "i", f"Inspect retained objects ({len(self.objects)})", self.pick
                )
            if self.result:
                action("d", "Release " + self.result["label"], self.clear, "release")
        else:
            if self.objects and self.parameters():
                bind = shortcut("b", "Bind", self.field, True)
            run = shortcut("r", "Run", self.run)
            function = shortcut("u", "Save", self.function)
            if self.objects:
                append = shortcut("v", "Append", self.pick, True)

        if self.result:
            result = self.result
            preview = result["preview"]
            s.heading(f"{result['label']} · {result['type']}")
            s.paragraph(preview["text"])
            for line in preview.get("ascii", []):
                s.line(line)
            if preview.get("kind") == "table" and preview.get("columns"):
                action("l", "Search, sort or choose columns", self.table_options)
            if not self.stale and result["type"] in {
                "list",
                "dict",
                "tuple",
                "collections.Counter",
                "pandas.DataFrame",
                "pandas.Series",
                "numpy.ndarray",
            }:
                action("s", "Select item by key, column or index", self.select_item)
            if preview.get("columns"):
                s.line(" │ ".join(preview["columns"]), color=2)
                for row in preview["rows"]:
                    s.line(" │ ".join(row))
                offset = preview.get("offset", 0)
                if offset:
                    action("[", "Previous rows", self.page, max(0, offset - 20))
                if offset + 20 < preview.get("count", 0):
                    action("]", "Next rows", self.page, offset + 20)
        if self.stale:
            return
        if self.result:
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
        s.paragraph(
            target
            + self.description.get(
                "signature", "" if self.method else self.symbol["signature"]
            )
        )
        if doc := self.description.get("doc"):
            s.paragraph(textwrap.shorten(doc, width=180, placeholder="…"))
        if warning := self.effect_warning():
            s.line(warning)
        if self.description.get("reason"):
            s.paragraph(self.description["reason"])
        if self.description.get("variants"):
            action("o", "Choose signature", self.change_signature)
        if self.parameters():
            summary = ", ".join(self.field_value(k) for k in self.draft)
            action(
                "f",
                "Edit parameters" + (" · " + summary if summary else ""),
                self.field,
            )
            if self.objects:
                s.button("[b] Bind an object to a parameter", bind)
        if self.objects:
            s.line(
                'Nested JSON reference · {"$ref": "' + self.objects[0]["label"] + '"}'
            )
        action(
            "a",
            "Arguments · " + json.dumps(self.args, ensure_ascii=False),
            self.edit,
            "args",
        )
        if self.objects:
            labels = "".join(" · " + item["label"] for item in self.refs)
            s.button("[v] Append object" + labels, append)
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
        s.button("[r] Run " + target, run)
        action("h", "Operation history", self.history)
        action("p", "Review Python", self.source)
        action("e", "Export Python", self.source, True)
        s.button("[u] Save as function", function)
        action("F5", "Review project and saves", self.browser.open)
        if self.result:
            action("d", "Release " + self.result["label"], self.clear, "release")
        action("t", "Revoke approvals", self.clear, "revoke")
        action("x", "Reset workspace", self.clear, "reset")
        s.button("Back to library · keep objects until exit", s.stop)

    def tick(self, s):
        pass

    def key(self, s, key):
        pass

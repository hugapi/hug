"""Keyboard and pointer views over the local, static library catalog."""

from functools import partial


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


class Library:
    refreshable = False

    def __init__(self, explorer):
        self.explorer = explorer
        inventory = explorer.request({"action": "inventory"})
        if error := inventory.get("error"):
            raise ValueError(error)
        self.external = inventory.get("external", False)
        self.modules = {m["name"]: m for m in inventory["modules"]}
        self.history = []
        self.module = self.symbol = None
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
                self.symbols = {item["name"]: item for item in data["symbols"]}

    def open_symbol(self, item):
        self.symbol = item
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

    def back(self, s):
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
        self.symbol = None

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
        if value or field["required"]:
            self.values[name] = value
        else:
            self.values.pop(name, None)
        self.reply = {}
        s.step(1)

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
        self.open_symbol({**item, **item["variants"][index], "variant": index})
        self.focus = True

    def run(self, s):
        if not s.confirm(
            (f"Trust {self.module['origin']}? " if self.external else "")
            + f"Run {self.title}? Imports Python code and can affect this computer."
        ):
            return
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
        self.show_result = True

    def form(self, s):
        item = self.symbol
        s.line(f"{item['kind']} · {item['source']}")
        s.line(item["name"] + item["signature"])
        if choices := item.get("variants"):
            s.button(
                f"Signature {item['variant'] + 1} of {len(choices)}  [o] Change",
                self.variant,
                s,
            )
        self.first(s)
        if reason := item["reason"]:
            s.paragraph("Browse only · " + reason)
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
            s.button("Run " + self.title + "  [r]", self.run, s)
            if self.reply:
                if self.show_result:
                    s.index = len(s.rows)
                    s.top = max(0, s.index - 3)
                    self.show_result = False
                if error := self.reply.get("error"):
                    s.paragraph("Error · " + error)
                else:
                    s.line(
                        "Result" + (" · truncated" if self.reply["truncated"] else ""),
                        color=2,
                    )
                    s.paragraph(self.reply["display"] or repr(self.reply["result"]))
        s.button("Back to " + self.module["name"], self.back, s)
        s.heading("Declaration")
        s.paragraph(item["name"] + item["signature"])
        if not item.get("variants"):
            for signature in item.get("overloads", []):
                if signature != item["signature"]:
                    s.paragraph(signature)
        if source := item.get("defined_in"):
            s.paragraph(f"Defined in {source}")
        s.paragraph(self.module["origin"])
        s.paragraph(item["doc"])

    def first(self, s):
        if self.focus:
            s.top = 0
            s.index = len(s.rows)
            self.focus = False

    def render(self, s):
        if self.module:
            s.shortcut("Esc", "Back", partial(self.back, s), "b")
        if not self.symbol:
            s.shortcut("/", "Filter", partial(self.search, s), "f")
        else:
            if not self.symbol["reason"]:
                s.shortcut("r", "Run", partial(self.run, s))
            if self.symbol.get("variants"):
                s.shortcut("o", "Overloads", partial(self.variant, s))
        if self.module:
            s.shortcut("i", "Module info", partial(self.about, s))
        if self.symbol:
            self.form(s)
            return
        if self.module:
            s.button("Back  [b]", self.back, s)
        s.button("Filter  [f]  " + (self.query or "all names"), self.search, s)
        if self.module:
            s.button("Module info  [i]  " + self.module["origin"], self.about, s)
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
        for group, items, module in (
            ("Modules", modules, True),
            ("Declarations", symbols, False),
        ):
            if not items:
                continue
            items.sort(
                key=lambda i: (i["name"].casefold() != query, i["name"].startswith("_"))
            )
            s.heading(f"{group} · {len(items)}")
            self.first(s)
            for item in items:
                label = f"{item['name']}  ·  {item['kind']}"
                if item["reason"]:
                    label += "  ·  browse only"
                s.button(label, self.choose, s, item, module)
        if not modules and not symbols:
            s.paragraph(
                "No matches. Press f to change the filter."
                if query
                else "No declarations."
            )
            if self.focus:
                s.index = int(bool(name))
                self.focus = False

    def key(self, s, key):
        pass

    def tick(self, s):
        pass

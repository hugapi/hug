"""Two windows onto the same calculator design. Use --page /modern for ink."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from arithmetic import add, divide, multiply, subtract

import hug
from hug import ui

OPERATIONS = {"+": add, "−": subtract, "×": multiply, "÷": divide}
KEYS = {
    **{key: (key,) for key in "0123456789.+%"},
    "−": ("-",),
    "×": ("*",),
    "÷": ("/",),
    "C": ("Escape", "c"),
    "CE": ("Delete",),
    "Back": ("Backspace",),
    "=": ("=", "Enter"),
    "±": ("F9",),
}


@dataclass
class Calculator:
    entry: str = "0"
    left: Decimal = Decimal(0)
    operator: str = ""
    fresh: bool = True

    def press(self, key):
        if key == "C" or self.entry == "Error":
            self.entry, self.left = "0", Decimal(0)
            self.operator, self.fresh = "", True
        if key == "CE":
            self.entry, self.fresh = "0", False
        elif key == "Back" and not self.fresh:
            self.entry = self.entry[:-1].rstrip("-") or "0"
        elif key.isdigit() or key == ".":
            if self.fresh:
                self.entry, self.fresh = "0", False
            if key == "." and "." in self.entry:
                return
            if len(self.entry) < 16:
                self.entry = (
                    "" if self.entry == "0" and key != "." else self.entry
                ) + key
        elif key == "±":
            self.entry = (
                self.entry[1:] if self.entry.startswith("-") else "-" + self.entry
            )
            self.fresh = False
        elif key in OPERATIONS or key in ("=", "%"):
            try:
                with localcontext(prec=16):
                    self.calculate(key)
            except (ArithmeticError, hug.InputError):
                self.operator = ""
                self.entry = "Error"

    def calculate(self, key):
        value = Decimal(self.entry)
        if key == "%":
            value /= 100
            if self.operator in ("+", "−"):
                value *= self.left
        else:
            if self.operator and (not self.fresh or key == "="):
                value = OPERATIONS[self.operator](self.left, value)
            self.left = value
            self.operator = "" if key == "=" else key
        self.entry = (
            str(value.normalize())
            if value and abs(value).adjusted() not in range(-15, 16)
            else format(value.normalize(), "f")
        )
        self.fresh = key != "%"


def keypad(calc, modern=False):
    ink, paper, panel = (
        ("#f7f7ff", "#242938", "#151925")
        if modern
        else ("#101c56", "#ffffff", "#ece9d8")
    )
    accent = "#6952c8" if modern else "#17468e"
    radius = 14 if modern else 3

    def style(key):
        color = "#ffffff" if key == "=" else ink
        if key in ("C", "CE", "Back"):
            color = "#ffa79c" if modern else "#a11b24"
        return ui.Style(
            color=color,
            background=accent if key == "=" else paper,
            radius=radius,
            size=16 if key == "Back" else 19,
            bold=True,
            focus="#2086e0",
            pressed="#72b5f5",
        )

    *pad, percent = ui.buttons(
        ("CE", "C", "Back", "÷", *"789×456−123+±0.=%"),
        calc.press,
        style=style,
        shortcuts=KEYS,
    )
    return ui.column(
        ui.display(
            "Calculator",
            style=ui.Style(
                background=accent, color="#ffffff", padding=8, align="start", bold=True
            ),
        ),
        ui.display(
            calc.operator + "  " + calc.entry,
            style=ui.Style(
                size=25 if len(calc.entry) < 14 else 18,
                padding=12,
                align="end",
                background=paper,
                color=ink,
                radius=radius,
            ),
        ),
        ui.grid(
            *pad,
            columns=4,
            style=ui.Style(gap=6),
        ),
        percent,
        style=ui.Style(width=338, padding=12, gap=10, background=panel, radius=radius),
    )


@ui.page(
    "/",
    state=Calculator,
    fallback="Use hug ui app.py --page / or the arithmetic.py commands.",
)
def classic(calculator):
    return keypad(calculator)


@ui.page("/modern", state=Calculator)
def modern(calculator):
    return keypad(calculator, True)

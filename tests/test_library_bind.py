"""An application owns imports, page visibility and deliberate submissions."""

import calendar
import colorsys
import inspect
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

import hug
from hug import _pages, _worker
from test_runtime import request, server

SQRT_APP = """from math import sqrt
import hug

root = hug.library.bind(sqrt, x=float)

@hug.page("/")
def home():
    return hug.form(root)
"""


def desktop(action):
    layout = _pages.describe(
        lambda: hug.form(action), lambda value: value, _worker._handler, desktop=True
    )()
    assert layout[0] == "form"
    return layout[2][0]


class BoundForm(unittest.TestCase):
    def module(self, name, code, **items):
        module = ModuleType(name)
        previous = sys.modules.get(name)
        if previous is not None:
            self.addCleanup(sys.modules.__setitem__, name, previous)
        sys.modules[name] = module
        self.addCleanup(sys.modules.pop, name, None)
        vars(module).update(items)
        exec(code, vars(module))  # noqa: S102 - fixed fixture declarations only
        return module

    def test_desktop_plans_use_confirmed_types_without_mutating_the_original(self):
        before = inspect.signature(calendar.isleap)
        leap = hug.library.bind(calendar.isleap, year=int)
        self.assertEqual(inspect.signature(calendar.isleap), before)
        self.assertIs(inspect.signature(leap).parameters["year"].annotation, int)
        self.assertEqual(leap.__doc__, calendar.isleap.__doc__)
        plan = desktop(leap)
        self.assertIs(plan.submit({"year": "2024"})["value"], True)
        self.assertIs(plan.submit({"year": "1900"})["value"], False)
        self.assertEqual(plan.submit({"year": "two"})["status"], "invalid")
        root = desktop(hug.library.bind(math.sqrt, x=float))
        self.assertEqual(root.submit({"x": "81"})["value"], 9.0)
        hsv = desktop(hug.library.bind(colorsys.rgb_to_hsv, r=float, g=float, b=float))
        self.assertEqual(hsv.submit({"r": "1", "g": "0", "b": "0"})["value"], [0, 1, 1])

    def test_rejects_guesses_private_inputs_and_hidden_signatures(self):
        lib = self.module(
            "tools_for_forms",
            """
def annotated(n: int): return n
def sensitive(token=""): return token
def hidden(n, *, _actor=None): return n
def omitted(n): return n
def _private(n): return n
__all__ = ["annotated", "sensitive", "hidden", "_private"]
""",
        )
        for function, types in (
            (lib.annotated, {}),
            (lib.annotated, {"n": float}),
            (lib.annotated, {"missing": int}),
            (lib.sensitive, {}),
            (lib.hidden, {"n": int}),
            (lib.omitted, {"n": int}),
            (lib._private, {"n": int}),
            (calendar.isleap, {"year": "int"}),
            (calendar.isleap, {}),
            ("calendar.isleap", {"year": int}),
            (lambda year: year, {"year": int}),
        ):
            with self.subTest(function=function), self.assertRaises(ValueError):
                hug.library.bind(function, **types)
        lib.annotated.__signature__ = inspect.Signature()
        with self.assertRaisesRegex(ValueError, "signature"):
            hug.library.bind(lib.annotated)

        def unreviewed():
            return "unreviewed"

        with self.assertRaisesRegex(ValueError, "module-level"):
            desktop(unreviewed)

    def test_existing_and_later_registrations_cannot_be_stripped(self):
        source = """
calls = []
def quote(n: int):
    calls.append(n)
    return n
"""
        for register_adapter in (False, True):
            with self.subTest(register_adapter=register_adapter):
                lib = self.module("prices_for_forms", source)
                quote = hug.library.bind(lib.quote, n=int)
                plan = desktop(quote)
                self.module(
                    "shop_routes",
                    """
import hug
hug.post("/charge")(chosen)
""",
                    chosen=quote if register_adapter else lib.quote,
                )
                with self.assertRaisesRegex(ValueError, "registered"):
                    hug.library.bind(lib.quote, n=int)
                self.assertEqual(plan.submit({"n": "4"})["status"], "denied")
                self.assertEqual(lib.calls, [])

    def test_protected_page_owns_access_and_never_exposes_an_extra_route(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        calls = root / "calls"
        (root / "local_tools.py").write_text("""
from pathlib import Path
def estimate(weight, /, *, rate=2):
    with Path("calls").open("a") as log:
        print(weight * rate, file=log)
    return weight * rate
""")
        (root / "app.py").write_text("""
from pathlib import Path
from local_tools import estimate as price
import hug

quote = hug.library.bind(price, weight=float, rate=int)

def identify(request):
    if request.authorization != "Demo Ada" or Path("revoked").exists():
        raise PermissionError
    return "Ada"

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.form(quote, button="Estimate")
""")
        host = self.enterContext(server(root, "app.py", dev=True))
        self.assertEqual(request(host)[0], 403)
        headers = {"Authorization": "Demo Ada"}
        self.assertEqual(request(host, path="/estimate", **headers)[0], 404)
        status, cookie, html = request(host, **headers)
        self.assertEqual(status, 200)
        headers["Cookie"] = cookie.split(";")[0]
        data = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1],
            "_hug_form": "estimate",
            "weight": "2.5",
            "rate": "4",
        }
        for extra in ({"_actor": "Ada"}, {"weight": "oops"}):
            self.assertEqual(request(host, data | extra, **headers)[0], 400)
        self.assertFalse(calls.exists())
        self.assertEqual(request(host, data, **headers)[0], 303)
        _, _, html = request(host, **headers)
        data["_hug_csrf"] = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
        (root / "revoked").touch()
        self.assertEqual(request(host, data, **headers)[0], 403)
        self.assertEqual(calls.read_text().splitlines(), ["10.0"])

    def test_compiled_sqrt_retains_the_input_for_correction(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(SQRT_APP)
        host = self.enterContext(server(root, "app.py", dev=True))
        status, cookie, html = request(host)
        self.assertEqual(status, 200)
        self.assertNotIn("<pre>", html)
        self.assertIn('inputmode="decimal"', html)
        headers = {"Cookie": cookie.split(";")[0]}
        data = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
        )
        status, _, html = request(host, data | {"x": "-1"}, **headers)
        self.assertEqual(status, 500)
        self.assertIn("Check the outcome before submitting again.", html)
        self.assertIn('value="-1"', html)
        self.assertNotIn("math domain error", html)
        self.assertNotIn("<pre>", html)
        self.assertEqual(request(host, data | {"x": "81"}, **headers)[0], 303)
        self.assertIn("<pre>9.0</pre>", request(host, **headers)[2])

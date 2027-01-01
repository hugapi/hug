"""A check allows a call by returning True. Every other answer refuses it."""

import asyncio
import functools
import io
import itertools
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from decimal import Decimal
from importlib.util import find_spec
from math import inf, nan
from pathlib import Path
from types import ModuleType
from typing import Annotated

import hug

NUMBERS = itertools.count()


def offer(function):
    """List a function as an MCP tool, or say what the list would refuse."""
    if find_spec("mcp") is None:
        from hug._registry import protected

        if protected(function):
            raise ValueError("cannot preserve binding policy")
        return []
    app = hug.MCP("tools")
    app.tool()(function)

    async def tools():
        async with hug.MCPClient(app) as client:
            return await client.list_tools()

    return asyncio.run(tools())


def run(group, *words):
    """The exit status of a group that runs itself."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        try:
            return group.main([*words]) or 0
        except SystemExit as stop:
            return stop.code or 0


class StrictChecks(unittest.TestCase):
    def reached(self, answer):
        """The interfaces whose function ran."""
        ran = []

        def check():
            return answer

        group = hug.Group(requires=check)

        @group.cli()
        @group.get("/shown")
        def shown(*, by: str = "") -> str:
            ran.append(by)
            return by

        with hug.TestClient(group) as client:
            self.assertEqual(
                client.get("/shown", params={"by": "http"}).status_code,
                200 if answer is True else 403,
            )
        result = hug.CliRunner(group).invoke(["shown", "--by=runner"])
        self.assertEqual(result.exit_code == 0, answer is True, result.stderr)
        self.assertEqual(run(group, "shown", "--by=main") == 0, answer is True)
        return ran

    def test_every_interface(self):
        self.assertEqual(self.reached(True), ["http", "runner", "main"])
        for answer in (None, False, 1, "yes", "denied", object()):
            with self.subTest(answer=answer):
                self.assertEqual(self.reached(answer), [])

    def test_a_check_belongs_to_one_entry(self):
        """Every other way to offer the function has the checks given there.

        panel= selects the runner of hug-dev.
        """
        for setting in ({}, {"panel": "Admin"}):
            with self.subTest(setting=setting):

                def show() -> str:
                    return "ok"

                def no():
                    return False

                group, other = hug.Group(), hug.Group()
                group.cli("public", **setting)(show)
                group.cli("admin", requires=no, **setting)(show)
                group.get("/admin", requires=no)(show)
                group.get("/public")(show)
                hug.Group(requires=no).cli("kept", **setting)(show)
                hug.Group(callback=no).get("/kept")(show)
                other.get("/open")(show)
                for name, status in (("public", 0), ("admin", 1)):
                    self.assertEqual(run(group, name), status)
                    result = hug.CliRunner(group).invoke([name])
                    self.assertEqual(result.exit_code, status)
                with hug.TestClient(group) as client:
                    self.assertEqual(client.get("/admin").status_code, 403)
                    self.assertEqual(client.get("/public").status_code, 200)
                with hug.TestClient(other) as client:
                    self.assertEqual(client.get("/open").status_code, 200)
                for call in (hug.managed()(show), functools.partial(hug.call, show)):
                    self.assertEqual(call(), "ok")
                if not setting:
                    self.assertEqual(hug.local(show)(), "ok")
                for app in (hug.CLI(commands=[show]), hug.CLI(default=show)):
                    words = ["show"] if "show" in app.commands else []
                    self.assertEqual(hug.CliRunner(app).invoke(words).stdout, "ok\n")
                offer(show)

    def test_a_check_of_the_function_holds_everywhere(self):
        """It asks, or the interface refuses what it cannot ask."""

        def no():
            return False

        def by_call(function):
            hug.managed(requires=no)(function)

        for guard in (
            by_call,
            hug.managed(requires=no),
            hug.cli(requires=no),
            hug.get("/own", requires=no),
        ):

            def show() -> str:
                self.fail("called without its own check")

            show = guard(show) or show
            group = hug.Group()
            group.cli("show")(show)
            group.get("/show")(show)
            group.post("/show")(show)
            self.assertNotEqual(run(group, "show"), 0)
            for app, words in (
                (group, ["show"]),
                (hug.CLI(commands=[show]), ["show"]),
                (hug.CLI(default=show), []),
                (show, []),
            ):
                self.assertNotEqual(hug.CliRunner(app).invoke(words).exit_code, 0)
            with hug.TestClient(group) as client:
                self.assertEqual(client.get("/show").status_code, 403)
                self.assertEqual(client.post("/show").status_code, 403)
            for call in (
                lambda show=show: hug.managed()(show)(),
                functools.partial(hug.call, show),
                lambda show=show: hug.local(show)(),
                lambda show=show: hug.Command(show).invoke([]),
            ):
                self.assertRaises((PermissionError, TypeError), call)
            if find_spec("mcp") is not None:
                with self.assertRaisesRegex(Exception, "Tool failed"):
                    asyncio.run(self.use_tool(show))

    async def use_tool(self, function):
        app = hug.MCP("tools")
        app.tool()(function)
        async with hug.MCPClient(app) as client:
            return await client.call_tool(function.__name__, {})

    def guarded(self, check):
        """A function with its own check, declared in each way, and called `show`."""

        def copied(function):
            return functools.wraps(function)(lambda: function())

        def linked(function):
            return functools.wraps(function, updated=())(lambda: function())

        def route(function):
            return hug.get(f"/own-{next(NUMBERS)}", requires=check)(function)

        def command(function):
            return hug.cli(f"own-{next(NUMBERS)}", requires=check)(function)

        managed = hug.managed(requires=check)
        for outer in (lambda f: f, copied, linked, lambda f: copied(linked(f))):
            for build in (
                managed,
                lambda f: route(hug.managed()(f)),
                lambda f: command(hug.managed()(f)),
                lambda f: route(managed(f)),
            ):
                yield outer(build(self.failing()))

    def failing(self):
        def show() -> list[Parcel]:
            self.fail("called without its own check")

        return show

    def test_a_wrapper_keeps_the_check(self):
        """Whoever wrapped it, and whichever decorator declared the check."""
        bearer = hug.auth.bearer(lambda token: token == "ok")
        for show in self.guarded(bearer):
            group = hug.Group()
            group.get("/show")(show)
            found = group.openapi()["paths"]["/show"]["get"]
            self.assertTrue(found["security"])
            self.assertIn("401", found["responses"])
        # No answer but True counts, and none becomes the result.
        for show in self.guarded(lambda: [Parcel(1.0)]):
            group = hug.Group()
            group.get("/show")(show)
            with hug.TestClient(group) as client:
                self.assertEqual(client.get("/show").status_code, 403)
            if find_spec("mcp") is not None:
                with self.assertRaisesRegex(Exception, "Tool failed"):
                    asyncio.run(self.use_tool(show))
            module = ModuleType("guarded_reader")
            module.hug, module.rows = hug, show
            source = "@hug.page('/')\ndef home():\n    return hug.table(rows)\n"
            exec(source, vars(module))  # noqa: S102
            with (
                redirect_stderr(io.StringIO()) as error,
                hug.TestClient(module) as client,
            ):
                self.assertEqual(client.get("/").status_code, 500)
            self.assertIn("a table cannot ask the check", error.getvalue())
        for show in self.guarded(lambda: False):
            self.assertRaises(PermissionError, hug.call, show)
        # A wrapper that both runners can use, and one that allows the call.
        group = hug.Group()
        group.cli("show")(
            functools.wraps(hug.managed(requires=lambda: True)(lambda: 1))(lambda: "ok")
        )
        self.assertEqual(run(group, "show"), 0)
        self.assertEqual(hug.CliRunner(group).invoke(["show"]).exit_code, 0)
        with self.assertRaisesRegex(TypeError, "Use a Python function"):
            hug.managed(requires=bool)(len)

    def test_a_table_refuses_a_reader_with_a_check(self):
        def rows() -> list[Parcel]:
            self.fail("read without its own check")

        guard = hug.managed(requires=lambda: [Parcel(1.0)])
        for reader in (guard(rows), rows):  # The decorated one and the function.
            module = ModuleType("guarded_table")
            module.hug, module.rows = hug, reader
            source = "@hug.page('/')\ndef home():\n    return hug.table(rows)\n"
            exec(source, vars(module))  # noqa: S102
            with (
                redirect_stderr(io.StringIO()) as error,
                hug.TestClient(module) as client,
            ):
                self.assertEqual(client.get("/").status_code, 500)
            self.assertIn("a table cannot ask the check", error.getvalue())

    def test_a_check_without_a_place_registers_nothing(self):
        class Slotted:
            __slots__ = ()
            __name__ = "slotted"

            def __call__(self) -> str:
                return "LEAK"

        module = ModuleType("slotted")
        module.hug, module.function = hug, Slotted()
        with self.assertRaisesRegex(TypeError, "give it to a group"):
            exec("hug.get('/x', requires=bool)(function)", vars(module))  # noqa: S102
        self.assertFalse(vars(module).get("__hug_bindings__"))

    def test_providers_reach_every_group_inside(self):
        """In whatever order they are put together, and through a wrapper."""
        for order in itertools.permutations(range(3)):
            for wrap in (lambda f: f, hug.managed()):

                def show(*, _actor: str = "nobody") -> str:
                    return _actor

                show = wrap(show)
                inner, middle = hug.Group("inner"), hug.Group("middle")
                outer = hug.Group(provide={"_actor": lambda: "somebody"})
                steps = (
                    lambda o=outer, m=middle: o.include(m),
                    lambda m=middle, i=inner: m.include(i),
                    lambda i=inner, f=show: i.get("/show")(f),
                )
                for step in order:
                    steps[step]()
                with self.subTest(order=order, wrap=wrap):
                    self.assertRaisesRegex(ValueError, "binding policy", offer, show)
                    self.assertEqual(hug.CliRunner(show).invoke([]).exit_code, 2)
                    with self.assertRaises(PermissionError):
                        hug.call(show, _actor="forged")

    def test_entries_show_every_check(self):
        outer, inner = hug.Group(requires=lambda: True), hug.Group("inner")
        outer.include(inner)

        def check():
            return False

        def read() -> str:
            return "read"

        def added() -> str:
            return "added"

        inner.get("/read", requires=check)(read)
        inner.add("other", "added", added)
        (entry,) = outer.entries("http")
        self.assertEqual(len(entry.requires), 2)
        self.assertRaises(PermissionError, entry.permit)
        # Filled later, with another interface, in a group of a guarded one.
        (entry,) = outer.entries("other")
        self.assertEqual(len(entry.requires), 1)

    def test_both_runners_call_a_check_alike(self):
        """One that names what hug-dev hands out gets it, however it starts."""
        for check, status in (
            (lambda: True, 0),
            (lambda answer=True: answer, 0),
            (lambda context=None: context is not None, 0),
            (lambda context=None: context is None, 1),
            (lambda module=None: module is None, 1),
            (lambda **given: "request" in given, 0),
            (lambda *given: True, 0),
            (lambda *context: True, 1),
            (functools.partial(bool, 1), 0),
        ):
            for around in (False, True):

                def show() -> str:
                    return "ok"

                group = hug.Group(requires=check if around else None)
                group.cli("show", requires=None if around else check)(show)
                with self.subTest(status=status, around=around):
                    self.assertEqual(run(group, "show"), status)
                    result = hug.CliRunner(group).invoke(["show"])
                    self.assertEqual(result.exit_code, status)

    def test_add_means_what_the_method_does(self):
        def show() -> str:
            return "shown"

        group = hug.Group()
        group.add("cli", "say", show, {"result": "silent"}, tags=["quiet"])
        group.add("cli", "admin", show, requires=lambda: False)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(group.main(["say"]), 0)
        result = hug.CliRunner(group).invoke(["say"])
        self.assertEqual((out.getvalue(), result.stdout, result.exit_code), ("", "", 0))
        self.assertEqual(group.entries()[0].tags, ("quiet",))

    def test_a_guarded_function_does_not_run_alone(self):
        """Nobody offered it without the policy of its group."""
        source = (
            "import hug\n\n\ndef secret() -> str:\n    return 'LEAK'\n\n\n"
            "def no():\n    raise PermissionError\n\n\n"
        )
        cases = [
            f"g = hug.Group({policy}=no)\ng.{add}"
            for policy in ("requires", "callback")
            for add in ("add('cli', 's', secret)", "add('other', 's', secret)")
        ]
        cases += [
            "g = hug.Group()\ng.cli('s', requires=no)(secret)",
            "g = hug.Group()\ng.add('other', 's', secret, requires=no)",
            (
                "i = hug.Group('i')\ni.add('other', 's', secret)\n"
                "g = hug.Group(requires=no)\ng.include(i)"
            ),
            "g = hug.Group(requires=no)\ng.add('other', 's', hug.local(secret))",
            "g = hug.CLI(default=secret, callback=no)",
            "g = hug.Group()\ng.include(hug.CLI('i', default=secret, callback=no))",
            "g = hug.Group(requires=no)\ng.add('other', 's', secret)\nm = g.main\ndel g",
            "g = hug.CLI()\ng.add('other', 's', secret)\ng.callback(no)",
        ]
        hug_command = Path(sys.executable).with_name(
            "hug.exe" if sys.platform == "win32" else "hug"
        )
        alone = "import app, hug\nprint(hug.CliRunner(app.secret).invoke([]).stdout)"
        with tempfile.TemporaryDirectory() as folder:
            for case in cases:
                Path(folder, "app.py").write_text(source + case + "\n", "utf-8")
                for words in (
                    [hug_command, "run", "app.py", "secret"],
                    [sys.executable, "-B", "-c", alone],
                ):
                    with self.subTest(case=case, words=words[1]):
                        done = subprocess.run(
                            words,
                            capture_output=True,
                            text=True,
                            check=False,
                            cwd=folder,
                        )
                        self.assertNotIn("LEAK", done.stdout)
                        self.assertNotIn("Traceback", done.stderr)

    def test_whatever_can_be_called_keeps_its_check(self):
        class Slotted:
            __slots__ = ()

            def __call__(self) -> str:
                return "slotted"

        @dataclass(frozen=True)
        class Frozen:
            def __call__(self) -> str:
                return "frozen"

        for function in (print, Slotted(), Frozen()):
            group = hug.Group()
            group.add("other", "x", function, requires=lambda: False)
            self.assertEqual(len(group.entries()), 1)
            self.assertRaises(PermissionError, group.entries()[0].permit)

    def test_managed_calls(self):
        for answer in (None, False, 0, ""):
            managed = hug.managed(requires=lambda answer=answer: answer)(lambda: "ran")
            with self.subTest(answer=answer), self.assertRaises(PermissionError):
                hug.call(managed)
        # Hug 2 hands any other answer to the caller instead of the result.
        managed = hug.managed(requires=lambda: "denied")(lambda: "ran")
        self.assertEqual(hug.call(managed), "denied")
        self.assertEqual(
            hug.call(hug.managed(requires=lambda: True)(lambda: "ran")), "ran"
        )


@dataclass
class Parcel:
    weight: float


class WholeNumbers(unittest.TestCase):
    """A float accepts a whole number of any size it can reach."""

    def test_nested_numbers(self):
        group = hug.Group()

        @group.post("/load")
        def load(
            total: float, parts: list[float], parcel: Parcel, parcels: list[Parcel]
        ) -> str:
            return repr((total, parts, parcel.weight, [p.weight for p in parcels]))

        for number in (2, 2**53 + 1, 2**70 + 1):
            body = {
                "total": number,
                "parts": [0.5, number],
                "parcel": {"weight": number},
                "parcels": [{"weight": 1}, {"weight": number}],
            }
            held = float(number)
            with self.subTest(number=number), hug.TestClient(group) as client:
                sent = client.post("/load", json=body)
                self.assertEqual(
                    sent.data, repr((held, [0.5, held], held, [1.0, held]))
                )


class WholeResults(unittest.TestCase):
    """A float result may be a whole number, as Python's type rules say."""

    def test_every_interface(self):
        def total() -> float:
            return 3

        def switch() -> float:
            return True

        for panel in ({}, {"panel": "Work"}):
            group = hug.Group()
            group.cli("total", **panel)(total)
            group.cli("switch", **panel)(switch)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(group.main(["total"]), 0)
            self.assertEqual(out.getvalue(), "3.0\n")
            self.assertEqual(hug.CliRunner(group).invoke(["total"]).stdout, "3.0\n")
            self.assertEqual(run(group, "switch"), 1)
        self.assertEqual(repr(hug.local(total)()), "3.0")
        with self.assertRaises(hug.GuaranteeError):
            hug.local(switch)()
        if find_spec("mcp") is not None:
            tool = asyncio.run(StrictChecks.use_tool(self, total))
            self.assertEqual(repr(tool.data), "3.0")


Share = Annotated[float, hug.Range(ge=0, le=100)]
Size = Annotated[float, hug.Range(ge=0)]


class Infinity(unittest.TestCase):
    """A float input may be infinite when somebody says so. It is never NaN."""

    def test_python_calls(self):
        def wait(timeout: float) -> str:
            return repr(timeout)

        text = hug.local(wait, text=True)
        managed = hug.managed()(wait)
        for call in (text, managed, functools.partial(hug.call, wait)):
            for word, held in (("inf", "inf"), ("-INFINITY", "-inf"), ("+Inf", "inf")):
                self.assertEqual(call(word), held)
        for call in (hug.local(wait), managed, functools.partial(hug.call, wait)):
            self.assertEqual(call(inf), "inf")
        for value in (nan, "nan", "-NaN", "1e400", 10**400):
            with self.subTest(value=str(value)[:9]):
                for call in (hug.local(wait), text):
                    with self.assertRaises(hug.InputError):
                        call(value)
                self.assertIn("timeout", managed(value)["errors"])
                self.assertIn("timeout", hug.call(wait, value)["errors"])

    def test_json_has_no_infinity(self):
        def wait(timeout: float = 1.0) -> str:
            return repr(timeout)

        prepared = hug.prepare(wait)
        for value in ("inf", inf, -inf, nan, 10**400):
            with self.subTest(value=str(value)[:9]), self.assertRaises(hug.InputError):
                prepared.read({"timeout": value}, "json")

    def test_commands(self):
        def wait(
            *,
            timeout: float = inf,
            share: Share = 1.0,
            parts: list[float] | None = None,
        ) -> str:
            return repr((timeout, share, parts))

        for panel in ({}, {"panel": "Work"}):
            group = hug.Group()
            group.cli("wait", **panel)(wait)
            runner = hug.CliRunner(group)
            for words, shown in (
                ([], "(inf, 1.0, None)"),
                (
                    ["--timeout=-inf", "--parts=inf", "--parts=2"],
                    "(-inf, 1.0, [inf, 2.0])",
                ),
            ):
                given = runner.invoke(["wait", *words])
                self.assertEqual((given.exit_code, given.stdout.strip()), (0, shown))
            for word in ("--timeout=nan", "--timeout=1e400", "--share=inf"):
                self.assertEqual(runner.invoke(["wait", word]).exit_code, 2, word)

    def test_http(self):
        group = hug.Group()

        @group.get("/wait")
        def wait(
            timeout: float = inf, size: Size = 1.0, share: Share = 1.0,
            parts: list[float] | None = None,
        ) -> str:  # fmt: skip
            return repr((timeout, size, share, parts))

        @group.post("/load")
        def load(weight: float) -> str:
            return repr(weight)

        @group.get("/endless")
        def endless() -> float:
            return inf

        with hug.TestClient(group) as client:
            for query, shown in (
                ("", "(inf, 1.0, 1.0, None)"),
                ("?timeout=-Infinity&size=inf", "(-inf, inf, 1.0, None)"),
                ("?parts=inf&parts=1", "(inf, 1.0, 1.0, [inf, 1.0])"),
            ):
                self.assertEqual(client.get("/wait" + query).data, shown)
            for query in ("timeout=nan", "timeout=1e400", "size=-inf", "share=inf"):
                self.assertEqual(client.get("/wait?" + query).status_code, 400, query)
            kind = {"content-type": "application/json"}
            for number in ("Infinity", "NaN", '"inf"', "1e400"):
                sent = client.post(
                    "/load", content=f'{{"weight": {number}}}', headers=kind
                )
                self.assertEqual(sent.status_code, 400, number)
            schema = client.get("/openapi.json").json()["paths"]["/wait"]["get"]
            self.assertNotIn("default", schema["parameters"][0]["schema"])

    def test_results_stay_finite(self):
        def total() -> float:
            return inf

        with self.assertRaises(hug.GuaranteeError):
            hug.local(total)()
        group = hug.Group()
        group.cli("total")(total)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(group.main(["total"]), 1)
        self.assertEqual(hug.CliRunner(group).invoke(["total"]).exit_code, 1)

    def test_a_default_keeps_to_its_limits(self):
        def wrong(value: Share = inf) -> None:
            self.fail("called with a default outside its limits")

        def clamped(
            value: Annotated[float, hug.Option(clamp=(0, 10))] = inf,
        ) -> None:
            self.fail("called with a default outside its limits")

        refused = hug.test.invoke(clamped)
        self.assertEqual(refused.exit_code, 2, refused)
        self.assertIn("must be inside the clamp limits", refused.stderr)

        def right(value: Size = inf) -> None:
            print(value)

        # The core says so too, for every interface that is built on it.
        for make in (lambda f: hug.local(f)(), hug.Command):
            with self.assertRaisesRegex(ValueError, "value: Invalid default"):
                make(wrong)
        refused = hug.test.invoke(wrong)
        self.assertEqual(refused.exit_code, 2, refused)
        self.assertIn("value: default is outside its limits", refused.stderr)
        self.assertEqual(hug.test.invoke(right).stdout, "inf\n")

    def test_no_default_is_nan(self):
        def wait(timeout: float = nan) -> None:
            self.fail("called with NaN")

        def clamped(
            timeout: Annotated[float, hug.Option(clamp=(0, 10))] = nan,
        ) -> None:
            self.fail("called with NaN")

        for make in (lambda f: hug.local(f)(), hug.prepare, hug.Command):
            with self.assertRaisesRegex(ValueError, "timeout: NaN cannot be"):
                make(wait)
        group = hug.Group()
        group.cli("given", defaults={"timeout": nan})(lambda timeout: None)
        for app, words in ((wait, []), (clamped, []), (group, ["given"])):
            result = hug.CliRunner(app).invoke(words)
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("timeout:", result.stderr)
            self.assertIn("default", result.stderr)
        group = hug.Group()
        group.get("/wait")(wait)
        with self.assertRaisesRegex(ValueError, "NaN"), hug.TestClient(group):
            pass

    def test_a_negative_word_after_an_option(self):
        def span(low: float, *, high: float) -> str:
            return repr((low, high))

        def quiet(
            *, x: float = 0.0, i: Annotated[bool, hug.Option("-i")] = False
        ) -> str:
            return repr((x, i))

        for panel in ({}, {"panel": "Work"}):
            group = hug.Group()
            group.cli("span", **panel)(span)
            result = hug.CliRunner(group).invoke(
                ["span", "-inf", "--high", "-Infinity"]
            )
            self.assertEqual(result.stdout.strip(), "(-inf, -inf)", result)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(group.main(["span", "-inf", "--high", "-Infinity"]), 0)
            self.assertEqual(out.getvalue().strip(), "(-inf, -inf)")
        group = hug.Group()
        group.cli("quiet")(quiet)
        self.assertEqual(run(group, "quiet", "--x", "-inf"), 2)  # -i is taken.
        self.assertEqual(
            hug.CliRunner(group).invoke(["quiet", "--x", "-inf"]).exit_code, 2
        )

    def test_a_large_decimal_is_not_infinity(self):
        with self.assertRaises(ValueError):
            hug.types.float_number(Decimal("1e400"))
        self.assertEqual(hug.types.float_number(Decimal("-Infinity")), -inf)

    @unittest.skipUnless(find_spec("mcp"), "needs hug[mcp-sdk]")
    def test_mcp_blames_the_argument(self):
        def wait(timeout: float = 1.0, parts: list[float] | None = None) -> str:
            self.fail("called")

        async def refuse():
            for strict in (False, True):
                app = hug.MCP("tools", strict_input_validation=strict)
                app.tool()(wait)
                async with hug.MCPClient(app) as client:
                    for given in (
                        *({"timeout": w} for w in ("inf", "-inf", "nan", "1e400")),
                        {"parts": ["1", "inf"]},
                    ):
                        with self.assertRaises(Exception) as caught:
                            await client.call_tool("wait", given)
                        self.assertNotIn("Tool failed", str(caught.exception))

        asyncio.run(refuse())

    def test_an_optional_number_names_its_default(self):
        group = hug.Group()

        @group.get("/wait")
        def wait(timeout: float | None = inf) -> str:
            return repr(timeout)

        with (
            self.assertRaisesRegex(ValueError, "timeout: use None or a finite default"),
            hug.TestClient(group),
        ):
            pass


class SavedCommands(unittest.TestCase):
    def test_a_group_that_gains_settings(self):
        """A saved command follows its group to the runner that it needs now."""
        plain = (
            "import hug\ngroup = hug.Group()\n@group.cli()\n"
            "def count() -> int:\n    return 7\n"
        )
        with tempfile.TemporaryDirectory() as folder:

            def run(*words):
                done = subprocess.run(
                    [sys.executable, *words],
                    check=False,
                    cwd=folder,
                    capture_output=True,
                    text=True,
                )
                return done.returncode, done.stdout.strip()

            path = Path(folder, "orders.py")
            path.write_text(plain)
            self.assertEqual(run("-m", "hug", "save", "orders:group", "go.py")[0], 0)
            self.assertEqual(run("go.py", "count"), (0, "7"))
            path.write_text(plain.replace("Group()", "Group(cli_result='silent')"))
            self.assertEqual(run("go.py", "count"), (0, ""))
            self.assertEqual(run("-m", "hug", "save", "orders:group", "new.py")[0], 2)


if __name__ == "__main__":
    unittest.main()

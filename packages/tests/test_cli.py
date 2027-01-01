"""hug-cli on the hug core, live and saved. Run where both wheels are installed.

python -I packages/tests/test_cli.py
"""

import functools
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, NotRequired, Required, TypedDict, Unpack

import hug

APP = '''
from typing import Annotated
import hug

print("imported")

@hug.require(lambda units: units != 13, field="units", message="Not thirteen.")
@hug.ensure(lambda result: result < 90)
def quote(item: str, *, units: Annotated[int, hug.Range(ge=1)] = 1, pin: int = 4321) -> int:
    """Price an order."""
    print("called")
    return len(item) * units

def note(*, text: str) -> None:
    """Keep a note."""
    print(text)
'''
COMMANDS = """
quoting = hug.Command(quote, result="print", version="1.0")
main = quoting.main
group = hug.Group()
group.cli("quote", result="print")(quote)
group.cli("note")(note)
"""


def run(command, *words):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            status = command.main(list(words))
        except SystemExit as stop:
            status = stop.code
    return status, out.getvalue(), err.getvalue()


class Live(unittest.TestCase):
    def test_a_required_input_has_a_place_and_a_name(self):
        def move(source: str, target: str, *, force: bool = False) -> str:
            return f"{source}>{target} {force}"

        command = hug.Command(move, result="print")
        for words in (
            ("a", "b"),
            ("--target=b", "a"),
            ("--target", "b", "--source", "a"),
            ("a", "--target=b"),
            ("--source=a", "b"),
        ):
            self.assertEqual(run(command, *words), (0, "a>b False\n", ""), words)
        for words in (("a",), ("a", "b", "c"), ("a", "--source=b", "c"), ()):
            self.assertEqual(run(command, *words)[0], 2, words)
        self.assertIn("usage: ", command.format_help("move"))
        self.assertIn("move [options] source target", command.format_help("move"))

    def test_every_type_a_word_can_spell(self):
        def show(
            *,
            on: date,
            size: float = 1.0,
            where: Path = Path("."),
            sure: bool,
            level: Literal[1, 2] = 1,
            days: list[date] | None = None,
        ) -> str:
            return repr((on, size, where.name, sure, level, days))

        command = hug.Command(show, result="print")
        status, out, _ = run(
            command, "--on=2027-01-31", "--size=-2.5", "--where=a/b", "--sure=no",
            "--level=+2", "--days=2027-01-01",
        )  # fmt: skip
        self.assertEqual(
            (status, out.strip()),
            (0, repr((date(2027, 1, 31), -2.5, "b", False, 2, [date(2027, 1, 1)]))),
        )
        zeros = run(
            command, "--on=2027-01-31", "--sure=1", "--size=" + "0" * 5000 + "2"
        )
        self.assertIn(", 2.0, ", zeros[1])
        endless = run(command, "--on=2027-01-31", "--sure=1", "--size=-Infinity")
        self.assertIn(", -inf, ", endless[1])
        for word, message in (
            ("--on=2027-02-30", "invalid date value"),
            ("--size=nan", "invalid float value"),
            ("--size=1e400", "invalid float value"),
            ("--sure", "expected one argument"),
            ("--level=3", "invalid choice"),
        ):
            status, out, err = run(command, "--on=2027-01-31", "--sure=1", word)
            self.assertEqual((status, out), (2, ""), word)
            self.assertIn(message, err)
        self.assertEqual(run(command, "--on=x", "--sure=1")[0], 2)

    def test_rules_read_like_any_other_mistake(self):
        calls = []

        @hug.required_if("gift", field="note", message="Write a note.")
        def wrap(
            *,
            size: Annotated[str, hug.Length(max=3)] = "s",
            gift: bool = False,
            note: str = "",
        ) -> None:
            calls.append(size)
            if note == "late":
                raise hug.InputError("note", "Too late.")
            if note == "odd":
                raise ValueError("private")

        command = hug.Command(wrap)
        for words, message in (
            (("--size=large",), "argument --size: Must be at most 3 characters long."),
            (("--gift",), "argument --note: Write a note."),
            (("--note=late",), "argument --note: Too late."),
        ):
            status, _, err = run(command, *words)
            self.assertEqual(status, 2)
            self.assertIn(message, err)
        self.assertEqual(calls, ["s"])
        with self.assertRaisesRegex(ValueError, "private"):
            command.main(["--note=odd"])
        page = command.format_help("wrap")
        self.assertIn("Must be at most 3 characters long.", page)
        self.assertIn("note is required when gift is true.", " ".join(page.split()))

    def test_results(self):
        def give(*, what: str) -> None:
            return {"none": None, "three": 3, "text": "a", "list": ["a", "b"]}[what]

        def check(policy, what):
            return run(hug.Command(give, result=policy), f"--what={what}")

        give.__annotations__.pop("return")
        self.assertEqual(check("status", "none"), (0, "", ""))
        self.assertEqual(check("status", "three"), (3, "", ""))
        self.assertEqual(check("print", "three"), (0, "3\n", ""))
        self.assertEqual(check("print", "none"), (0, "", ""))
        self.assertEqual(check("print", "list"), (0, "a\nb\n", ""))
        self.assertEqual(check("silent", "text"), (0, "", ""))
        with self.assertRaisesRegex(TypeError, 'result="print"'):
            check("status", "text")

    def test_print_projects_mappings_and_keeps_whole_numbers(self):
        from collections import UserDict

        class Public(TypedDict):
            name: str

        def mapping():
            return UserDict(name="Ada", _token="private")

        def declared() -> Public:
            return {"name": "Ada", "_token": "private"}

        def numbers() -> list[int]:
            return [2**90]

        def nested():
            return {"number": 2**90, "_token": "private"}

        for function, expected in (
            (declared, {"name": "Ada"}),
            (numbers, 2**90),
            (nested, {"number": 2**90}),
        ):
            self.assertEqual(
                run(hug.Command(function, result="print")), (0, f"{expected}\n", "")
            )
        status, out, err = run(hug.Command(mapping, result="print"))
        self.assertEqual((status, out), (1, ""))
        self.assertNotIn("private", err)

    def test_typed_output_retains_rules_and_resolves_presence(self):
        class Reply(TypedDict, total=False):
            count: "Required[Annotated[int, hug.Range(ge=2)]]"

        class Envelope(TypedDict):
            reply: Reply
            optional: "NotRequired[str]"

        def report() -> Envelope:
            return {"reply": data}

        command = hug.Command(report, result="print")
        for data in ({}, {"count": -1}):
            status, out, _ = run(command)
            self.assertEqual((status, out), (1, ""))
        data = {"count": 2}
        self.assertEqual(run(command), (0, "{'reply': {'count': 2}}\n", ""))

    def test_typed_image_prints_only_its_description(self):
        def image() -> type(hug.image("hidden", alt="Map")):
            return hug.image("hidden", alt="Map")

        self.assertEqual(run(hug.Command(image, result="print")), (0, "Map\n", ""))

    def test_options_and_sections(self):
        class Options(TypedDict, total=False):
            files: Annotated[list[str], hug.Argument(), "Files to read."]
            quiet: Annotated[bool, hug.Option("-q", exclusive="talk")]
            loud: Annotated[bool, hug.Option("-l", exclusive="talk")]
            jobs: Annotated[int, hug.Option("-j", implicit=-1)]

        seen = []

        def work(**options: Unpack[Options]) -> None:
            seen.append((options, command.supplied()))

        command = hug.Command(work, section_starts={"quiet": "Output"}, abbreviate=True)
        code, out, err = run(command, "-qj", "a", "b")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("argument -j/--jobs: invalid int value: 'a'", err)
        self.assertEqual(run(command, "a", "b", "-qj")[0], 0)
        given = {"files": ["a", "b"], "quiet": True, "jobs": -1}
        self.assertEqual(seen, [(given, given)])
        self.assertIsNone(command.supplied())
        self.assertEqual(command.parse_as(Options, ["--qui"]), {"quiet": True})
        self.assertIn("not allowed with", run(command, "-ql")[2])
        self.assertIn("Output:\n  -q, --quiet", command.format_help("work"))
        with self.assertRaises(TypeError):
            command.parse_as(dict, [])

    def test_control_characters_cannot_reach_the_terminal(self):
        def add(*, count: int) -> None: ...

        for word in ("--count=\x1b[31m", "--\x1b[31m", "\x9b1m"):
            status, _, err = run(hug.Command(add), word)
            self.assertEqual(status, 2)
            self.assertTrue(err.replace("\n", "").isprintable(), ascii(err))

    def test_mistakes_in_a_declaration(self):
        def add(*, count: int = 1, on: bool = False) -> None: ...

        def marked(*, count: Annotated[int, hug.Option("-c"), object()]) -> None: ...

        for settings in (
            {"options": {"other": hug.Option()}},
            {"options": {"count": hug.Option(implicit="x")}},
            {"options": {"count": hug.Option(choices=("x",))}},
            {"options": {"count": hug.Option(negative="--off")}},
            {"options": {"count": hug.Argument()}},
            {"options": {"on": hug.Option(implicit=1)}},
            {"error_format": "{other}"},
            {"error_format": 1},
            {"options": {"count": hug.Option(choices=(10**5000,))}},
            {"options": {"on": hug.Option(names=("--count",))}},
            {"options": {"count": "-c"}},
            {"repeat": "first"},
            {"result": "json"},
            {"help": {"A": {"other": "x"}}},
            {"section_starts": {"other": "x"}},
        ):
            with self.subTest(settings), self.assertRaises((TypeError, ValueError)):
                hug.Command(add, **settings)
        with self.assertRaises(TypeError):
            hug.Command(marked)

        def login(
            *, api_key: Annotated[str, hug.Option(implicit="s3cret")] = ""
        ) -> None:
            """A value in the source is no secret."""

        with self.assertRaisesRegex(ValueError, "sensitive") as caught:
            hug.Command(login)
        self.assertNotIn("s3cret", str(caught.exception))

        def result() -> Annotated[int, object()]:
            return 1

        with self.assertRaises(TypeError):
            hug.Command(result)
        off = hug.Command(add, options={"on": hug.Option(negative=["--off"])})
        self.assertEqual(off.parse_args(["--count=1", "--off"])["on"], False)
        for make in (
            lambda: hug.Option("-h"),
            lambda: hug.Option("--long"),
            lambda: hug.Option(choices={1, 2}),
            lambda: hug.Option(names=("no-dash",)),
            lambda: hug.Option(names="--one"),
            lambda: hug.Option(names=("--a", "--a")),
            lambda: hug.Option("-a", names=("--a",)),
            lambda: hug.Option(negative=True),
        ):
            with self.assertRaises((TypeError, ValueError)):
                make()


class Groups(unittest.TestCase):
    @unittest.skipUnless(hug._dev is None, "standalone decorators accept iterators")
    def test_reused_decorator_keeps_permission(self):
        app, calls = hug.Group(), []
        restricted = app.cli(requires=iter([lambda: False]))

        @restricted
        def first() -> None:
            calls.append(1)

        @restricted
        def second() -> None:
            calls.append(2)

        for command in ("first", "second"):
            self.assertNotEqual(run(app, command)[0], 0)
        self.assertEqual(calls, [])

    def test_every_way_to_add_a_command(self):
        group = hug.Group()

        @group.cli
        def one() -> None: ...
        @group.cli()
        def two_words(*, count: int = 1) -> None: ...
        @group.cli("list-all", options={"count": hug.Option("-c")})
        def three(*, count: int = 1) -> None: ...

        self.assertEqual(group.complete([""]), ["one", "two_words", "list-all"])
        self.assertEqual(group.complete(["list-all", "-"])[2:4], ["-c", "--count"])
        self.assertEqual(group.complete(["list-all", "--", "-"]), [])
        self.assertEqual(group.complete(["none", ""]), [])
        outer = hug.Group()
        outer.include(group, name="in")
        self.assertEqual(outer.complete(["in", "t"]), ["two_words"])
        self.assertIsNone(one())
        self.assertEqual(run(outer, "in", "list-all", "-c", "2")[0], 0)

    def test_an_entry_of_another_interface_is_left_alone(self):
        group, routes = hug.Group(), hug.Group("routes")

        def quote() -> None: ...

        group.cli(quote)
        routes.add("http", "GET /", quote, {"anything": object()})
        group.include(routes)
        self.assertEqual(run(group), (0, "quote \n", ""))

    def test_mistakes(self):
        def work() -> None: ...

        for make in (
            lambda g: g.cli(nonsense=1),
            lambda g: g.cli(123),
            lambda g: g.cli(work, 123),
            lambda g: g.cli("two words"),
            lambda g: g.cli("-x"),
            lambda g: g.cli(requires="admin")(work),
            lambda g: g.cli(work, requires=lambda: True),
            lambda g: g.cli(work, result="print"),
            lambda g: g.cli("work")(work) and g.cli("work")(work),
        ):
            group = hug.Group()
            with self.assertRaises((TypeError, ValueError)):
                make(group)
            self.assertLessEqual(len(group.entries()), 1)

        def needs(request):
            return True

        class Needs:
            def __call__(self, request):
                return True

        # hug-dev can give a check the request, and has its own runner for that.
        def may(context=None):
            return True

        refused = (needs, Needs(), functools.partial(needs), may, lambda **needs: True)
        refused = () if hug._dev else refused
        for check in refused:
            guarded = hug.Group(requires=check)
            guarded.cli(work)
            with self.assertRaisesRegex(
                TypeError, "work: .*(needs|Needs|partial|may|lambda)"
            ):
                guarded.main(["work"])
        for fine in (functools.partial(needs, 1), functools.partial(Needs(), 1)):
            guarded = hug.Group(requires=fine)
            guarded.cli(work)
            self.assertEqual(run(guarded, "work")[0], 0)
        broken = hug.Group()
        broken.cli("bad-one")(lambda x: x)
        if not hug._dev:  # It reads an input without a type as text.
            with self.assertRaisesRegex(TypeError, "bad-one: x: add a type"):
                broken.main([])
        # A command and a group, or two groups, cannot share a name.
        group, flat, inner = hug.Group(), hug.Group(), hug.Group("work")
        inner.cli(work)
        group.include(inner)
        group.include(flat)
        flat.cli(work)
        with self.assertRaisesRegex(ValueError, "same name|hides a nested"):
            group.main(["work"])


class Saved(unittest.TestCase):
    """The launch module stands beside an application that changes under it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.write(APP)

    def write(self, text):
        (self.folder / "orders.py").write_text(text + COMMANDS, "utf-8")

    def python(self, *words):
        result = subprocess.run(
            # Two versions of a file within a second would share cached bytecode.
            [sys.executable, "-B", *words],
            cwd=self.folder,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        return result.returncode, result.stdout, result.stderr

    def save(self, source="orders:main", *more):
        return self.python("-m", "hug", "save", source, "launch.py", *more)

    def test_help_and_mistakes_never_import_the_application(self):
        self.assertEqual(self.save()[0], 0)
        for words, status, text in (
            (("--help",), 0, "Price an order."),
            (("--version",), 0, "1.0"),
            (("tea", "--units=x"), 2, "invalid int value"),
            (("--nope", "tea"), 2, "unrecognized"),
            ((), 2, "required"),
        ):
            code, out, err = self.python("launch.py", *words)
            self.assertEqual(code, status, err)
            self.assertIn(text, out + err)
            self.assertNotIn("imported", out)

    def test_it_runs_with_every_rule(self):
        self.save()
        for words, status, text in (
            (("tea", "--units=2"), 0, "called\n6\n"),
            (("tea", "--units=0"), 2, "Must be at least 1."),
            (("tea", "--units=13"), 2, "Not thirteen."),
            (("tea", "--units=30"), 1, "Result withheld."),
        ):
            code, out, err = self.python("launch.py", *words)
            self.assertEqual(code, status, err)
            self.assertIn(text, out + err)
            self.assertEqual("called" in out, status != 2)
            self.assertNotIn("\n90\n", out)

    def test_a_group(self):
        self.save("orders:group")
        code, out, _ = self.python("launch.py")
        self.assertEqual((code, out), (0, "quote Price an order.\nnote Keep a note.\n"))
        self.assertEqual(self.python("launch.py", "other")[0], 2)
        code, out, _ = self.python("launch.py", "note", "--text=hi")
        self.assertEqual((code, out), (0, "imported\nhi\n"))
        code, out, _ = self.python("launch.py", "quote", "--help")
        self.assertIn("usage: launch.py quote [options] item", out)

    def test_check_fails_when_the_function_changed(self):
        self.save()
        self.assertEqual(self.save("orders:main", "--check")[0], 0)
        self.write(APP.replace("Price an order.", "Price many orders."))
        before = (self.folder / "launch.py").read_bytes()
        code, _, err = self.save("orders:main", "--check")
        self.assertEqual(code, 1)
        self.assertIn("python -m hug save orders:main launch.py", err)
        self.assertEqual((self.folder / "launch.py").read_bytes(), before)

    def test_a_stale_plan_never_skips_a_rule(self):
        """The live command takes over, with every rule it has by now."""
        self.save()
        ruled = APP.replace("hug.Range(ge=1)", "hug.Range(le=1)")
        for text, words, status, shown in (
            (ruled, ("tea", "--units=2"), 2, "at most 1"),
            (APP.replace("units != 13", "units != 2"), ("tea", "--units=2"), 2, "Not"),
            (APP.replace("Not thirteen", "Never"), ("tea", "--units=13"), 2, "Never"),
            (APP.replace("pin: int = 4321", "pin: int"), ("tea",), 2, "--pin"),
            (APP.replace("pin: int = 4321", "pin: str = ''"), ("tea",), 0, "3"),
            (APP.replace("item: str", "thing: str").replace("(item)", "(thing)"),
             ("tea",), 0, "3"),
        ):  # fmt: skip
            self.write(text)
            code, out, err = self.python("launch.py", *words)
            self.assertEqual(code, status, (out, err))
            self.assertIn(shown, out + err)
            # A rule's own code is read live in any case, so it needs no warning.
            changed = "units != 2" not in text
            self.assertEqual("python -m hug save orders:main" in err, changed, err)
        # The same holds where annotations are kept as text.
        future = "from __future__ import annotations\n"
        self.write(future + APP)
        self.assertEqual(self.save()[0], 0)
        self.assertEqual(self.python("launch.py", "tea")[2], "")
        self.write(future + ruled)
        self.assertEqual(self.python("launch.py", "tea", "--units=2")[0], 2)

    def differ(self, before, after, *words, status=2, changed=True):
        """Save, change the function beside the command, and compare with live."""
        head = "import hug\nfrom typing import *\n"
        commands = (
            head + "import work\nmain = hug.Command(work.go, result='print').main\n"
        )
        (self.folder / "orders.py").write_text(commands)
        (self.folder / "live.py").write_text(
            "import sys, orders\nsys.exit(orders.main(sys.argv[1:]))\n"
        )
        (self.folder / "launch.py").unlink(missing_ok=True)
        for future in ("", "from __future__ import annotations\n"):
            with self.subTest(after=after, future=bool(future)):
                (self.folder / "work.py").write_text(future + head + before)
                self.assertEqual(self.save()[0], 0)
                self.assertEqual(self.python("launch.py", *words)[::2], (0, ""))
                (self.folder / "work.py").write_text(future + head + after)
                live = self.python("live.py", *words)
                code, out, err = self.python("launch.py", *words)
                self.assertEqual((code, out), live[:2], err)
                self.assertEqual(code, status, err)
                self.assertEqual("changed after" in err, changed, err)

    def test_every_change_to_the_function_is_noticed(self):
        """The command is in a module that the function does not import."""
        one = "def go(*, x: {} = 1): return repr(x)\n"
        rule = "Annotated[int, hug.Range(le={})]"
        # A limit, a choice and a type behind a name.
        for left, right in ((rule.format(5), rule.format(1)), ("int", "int | None")):
            status = 2 if "Range" in right else 0
            self.differ(
                f"X = {left}\n" + one.format("X"),
                f"X = {right}\n" + one.format("X"),
                "--x=2",
                status=status,
            )
        self.differ(
            "X = Literal['a', 'b']\ndef go(*, x: X = 'a'): return x\n",
            "X = Literal['a']\ndef go(*, x: X = 'a'): return x\n",
            "--x=b",
        )
        if sys.version_info >= (3, 12):
            for left, right, status in (
                (rule.format(5), rule.format(1), 2),
                ("int", "str", 0),
            ):
                self.differ(
                    f"type X = {left}\n" + one.format("X"),
                    f"type X = {right}\n" + one.format("X"),
                    "--x=2",
                    status=status,
                )
        # How each parameter is given.
        for after, status in (("*, x: int", 2), ("x: int, /", 1), ("x: int, *y", 1)):
            self.differ(
                "def go(x: int): return x\n",
                f"def go({after}): return x\n",
                "2",
                status=status,
            )
        # Another interface's policy, another library's rule, an option, a shape.
        other = "class Admin: pass\n"
        for mark, status in (("Admin()", 1), ("hug.Option(choices=(1,))", 2)):
            self.differ(
                other + one.format("int"),
                other + one.format(f"Annotated[int, {mark}]"),
                "--x=2",
                status=status,
            )
        self.differ(one.format("int"), one.format("set[int]"), "--x=2", status=1)
        # An empty implicit value, how a switch ends, a union and a second help.
        text = "def go(*, x: {} = {}): return repr(x)\n"
        switch = text.format("Annotated[bool, hug.Option(names=('--x',))]", "{}")
        for before, after, words, status in (
            (
                text.format("Annotated[str, hug.Option(implicit='')]", "'a'"),
                text.format("Annotated[str, hug.Option()]", "'a'"),
                ["--x"],
                2,
            ),
            (switch.format(True), switch.format(False), ["--no-x"], 2),
            (
                text.format("list[int] | None", None),
                text.format("list[int | None]", None),
                ["--x=1"],
                1,
            ),
            (
                text.format("Annotated[int, 'a']", 1),
                text.format("Annotated[int, 'a', 'b']", 1),
                ["--x=1"],
                1,
            ),
        ):
            self.differ(before, after, *words, status=status)
        # The live command cannot be made any more, and nothing else runs.
        self.write(APP)
        self.save()
        self.write(APP.replace("def quote", "def quoted"))
        code, out, _ = self.python("launch.py", "tea")
        self.assertEqual(code, 1)
        self.assertNotIn("called", out)

    def test_changed_settings_in_another_module_are_noticed(self):
        (self.folder / "work.py").write_text(
            "def go(*, x: int = 1): return x\ndef other(*, x: int = 1): return -x\n"
        )
        make = "import hug, work\nmain = hug.Command({}).main\n"
        for before, after, status, shown in (
            ("work.go, result='print'", "work.other, result='print'", 0, "-2\n"),
            (
                "work.go, options={'x': hug.Option(choices=(1, 2))}, result='print'",
                "work.go, options={'x': hug.Option(choices=(1,))}, result='print'",
                2,
                "",
            ),
            ("work.go, result='print'", "work.go, result='status'", 2, ""),
        ):
            (self.folder / "orders.py").write_text(make.format(before))
            self.assertEqual(self.save()[0], 0)
            self.assertEqual(self.python("launch.py", "--x=2"), (0, "2\n", ""))
            (self.folder / "orders.py").write_text(make.format(after))
            code, out, err = self.python("launch.py", "--x=2")
            self.assertEqual((code, out), (status, shown), err)
            self.assertIn("changed after", err)

    def nested(self, **changes):
        """A command two groups deep, with the function in its own module."""
        given = {"outer": "None", "inner": "None", "own": "None", "add": "", **changes}
        (self.folder / "work.py").write_text(
            'print("imported")\n'
            "def purge(*, days: int = 1) -> str:\n"
            '    """Delete old orders."""\n'
            '    print("purged")\n    return f"{days} days"\n'
        )
        (self.folder / "orders.py").write_text(
            """
import hug, work
def yes(): print("asked"); return True
def no(): print("asked no"); return False
def nothing(): pass
def word(): return "yes"
def refuse(): raise PermissionError("s3cret")
def broken(): raise RuntimeError("s3cret")
old = hug.Group("old", requires={own})
old.cli(result="print")(work.purge)
admin = hug.Group("admin", description="Look after it.\\nMore.", requires={inner})
admin.include(old)
app = hug.Group(version="2.0", description="Orders.", requires={outer})
app.include(admin)
{add}
main = app.main
""".replace("{outer}", given["outer"])
            .replace("{inner}", given["inner"])
            .replace("{own}", given["own"])
            .replace("{add}", given["add"])
        )
        (self.folder / "live.py").write_text(
            "import sys, orders\nsys.exit(orders.main(sys.argv[1:]))\n"
        )

    def test_groups_inside_groups(self):
        self.nested()
        self.assertEqual(self.save()[0], 0)
        for words, status, shown in (
            ([], 0, "Orders.\n\nadmin Look after it.\n"),
            (["--version"], 0, "2.0\n"),
            (["admin"], 0, "Look after it.\nMore.\n\nold \n"),
            (["admin", "old", "-h"], 0, "purge Delete old orders.\n"),
            (["admin", "purge"], 2, ""),
            (["admin", "--version"], 2, ""),
            (["admin", "old", "purge", "--days=x"], 2, ""),
        ):
            with self.subTest(words):
                saved = self.python("launch.py", *words)
                self.assertEqual(saved[:2], (status, shown))  # Nothing is imported.
                code, out, err = self.python("live.py", *words)
                self.assertEqual((code, out), (status, "imported\n" + shown))
                self.assertEqual(err.replace("live.py", "launch.py"), saved[2])
        words = ["admin", "old", "purge", "--days=3"]
        for file in ("launch.py", "live.py"):
            self.assertEqual(
                self.python(file, *words), (0, "imported\npurged\n3 days\n", "")
            )

    def test_permission_is_asked_however_the_command_starts(self):
        """The plan is saved before any check exists, so each one is new to it."""
        self.nested()
        self.save()
        words = ("admin", "old", "purge")
        for given, status, shown, said in (
            ({"outer": "yes", "inner": "yes", "own": "[yes]"}, 0, "asked\npurged", ""),
            ({"outer": "no", "inner": "yes"}, 1, "asked no\n", "Permission denied.\n"),
            ({"outer": "yes", "own": "no"}, 1, "asked\nasked no\n", "denied.\n"),
            ({"inner": "refuse"}, 1, "", "Permission denied.\n"),
            ({"own": "broken"}, 1, "", "A check failed."),
            ({"own": "nothing"}, 1, "", "did not return True or False."),
            ({"own": "word"}, 1, "", "did not return True or False."),
        ):
            with self.subTest(given):
                self.nested(**given)
                live = self.python("live.py", *words)
                saved = self.python("launch.py", *words)
                self.assertEqual(saved[:2], live[:2])
                self.assertEqual(saved[2], live[2].replace("live.py", "launch.py"))
                code, out, err = saved
                self.assertEqual(code, status, err)
                self.assertTrue(out.startswith("imported\n" + shown), out)
                self.assertEqual("purged" in out, status == 0)
                self.assertIn(said, err)
                self.assertNotIn("s3cret", err)
                # Help and mistakes ask nobody.
                for more in ("--help", "--other"):
                    self.assertNotIn("asked", self.python("live.py", *words, more)[1])

    def test_a_command_that_left_its_group_does_not_run(self):
        self.nested()
        self.save()
        path = self.folder / "orders.py"
        path.write_text(path.read_text().replace("admin.include(old)", ""))
        code, out, err = self.python("launch.py", "admin", "old", "purge")
        self.assertEqual((code, out), (2, "imported\n"))
        self.assertIn("Unknown command", err)

    def test_a_name_that_something_else_took_is_noticed(self):
        words = ["admin", "old", "purge"]
        for add in (
            'app.cli("admin")(work.purge)',
            'admin.cli("old")(work.purge)',
            """
flat, twin = hug.Group(), hug.Group("admin")
twin.cli(work.purge)
flat.include(twin)
app.include(flat)
""",
        ):
            self.nested()
            self.save()
            self.nested(add=add)
            code, out, err = self.python("launch.py", *words)
            self.assertEqual((code, "purged" in out), (1, False), add)
            # hug-dev notices it sooner, and says it in its own words.
            self.assertRegex(err, "two of these have the same name|hides a nested")

    def test_settings_that_hide_their_content(self):
        (self.folder / "work.py").write_text("def go(*, x: int = 1): return x\n")
        text = """
import hug, work
class Quiet(dict):
    def __repr__(self): return {}
main = hug.Command(work.go, options=Quiet(x=hug.Option(choices={})), result="print").main
"""
        for shown in ("'Quiet()'", "object.__repr__(self)"):
            (self.folder / "orders.py").write_text(text.format(shown, (1, 2)))
            self.save()
            self.assertEqual(self.python("launch.py", "--x=2"), (0, "2\n", ""))
            (self.folder / "orders.py").write_text(text.format(shown, (1,)))
            self.assertEqual(self.python("launch.py", "--x=2")[0], 2)

    def test_a_command_that_starts_another_while_it_is_imported(self):
        self.save()
        (self.folder / "outer.py").write_text(
            "import contextlib, io, hug, launch\n"
            "def work() -> None: print('outer')\n"
            "with contextlib.redirect_stdout(io.StringIO()):\n"
            "    launch.run_saved(launch.PLAN, ['tea'], source='orders:main')\n"
            "command = hug.Command(work)\nlazy = command._built is None\n"
        )
        code, _, err = self.python("-m", "hug", "save", "outer:command", "go.py")
        self.assertEqual(code, 0, err)
        (self.folder / "probe.py").write_text(
            "import go, outer_probe\n"
            "go.run_saved(go.PLAN, [], source='outer:command')\n"
            "import outer; print(outer.lazy)\n"
            "import hug\n"
            "try: hug.Command(lambda x: x)\n"
            "except TypeError: print('checked at once')\n".replace(", outer_probe", "")
        )
        self.assertEqual(
            self.python("probe.py"), (0, "outer\nTrue\nchecked at once\n", "")
        )

    def test_a_changed_schema_is_noticed(self):
        text = (
            "class Base(TypedDict{}):\n    x: {}\n"
            "class Options(Base, total=False):\n    y: int\n"
            "def go(**given: Unpack[Options]): return given\n"
        )
        loose = text.format(", total=False", "int")
        for total, kind in (
            ("", "int"),
            (", total=False", "Required[int]"),
            ("", "Annotated[int, hug.Range(ge=5)]"),
        ):
            self.differ(loose, text.format(total, kind), "--y=2")

    def test_a_default_that_became_wrong_is_refused(self):
        """A saved command reads the live default, so it checks that one."""
        head = "import hug\nfrom typing import *\n"
        last = "main = hug.Command(go, result='print')\n"
        path = self.folder / "orders.py"
        for hint, good, wrong in (
            ("float", "1.0", "float('nan')"),
            ("float", "1.0", "10**400"),
            ("Annotated[int, hug.Range(ge=1)]", "2", "0"),
            ("Literal['a', 'b']", "'a'", "'c'"),
            ("Annotated[str, hug.Option(choices=('a', 'b'))]", "'a'", "'c'"),
            ("Annotated[int, hug.Option(choices=(1, 2))]", "1", "True"),
        ):
            go = f"def go(*, pin: {hint} = {{}}): return repr(pin)\n"
            path.write_text(head + go.format(good) + last)
            (self.folder / "launch.py").unlink(missing_ok=True)
            self.assertEqual(self.save("orders:main")[0], 0)
            self.assertEqual(self.python("launch.py")[0], 0)
            path.write_text(head + go.format(wrong) + last)
            code, out, err = self.python("launch.py")
            self.assertEqual((code, out), (1, ""), err)
            self.assertIn("default", err.splitlines()[-1])
        with self.assertRaisesRegex(ValueError, "one of the choices"):
            options = {"item": hug.Option(choices=("a", "b"))}

            def pick(*, item: str = "c"): ...

            hug.Command(pick, options=options).parse_args([])

    def test_a_command_made_with_the_function_is_compared(self):
        """Settings, another function and a removed command count there."""
        make = "main = quoting.main\n"
        for old, new, words, status in (
            (make, "main = hug.Command(note).main\n", ("tea",), 2),
            ('result="print", version', 'result="silent", version', ("tea",), 0),
            ("units != 13", "units != 13", ("tea",), 0),
        ):
            self.write(APP)
            self.save()
            path = self.folder / "orders.py"
            path.write_text(path.read_text("utf-8").replace(old, new), "utf-8")
            code, out, err = self.python("launch.py", *words)
            self.assertEqual((code, "changed after" in err), (status, old != new), err)
            self.assertEqual(out.endswith("3\n"), old == new)
        self.write(APP)
        self.save("orders:group")
        path.write_text(path.read_text("utf-8").replace('group.cli("note")(note)', ""))
        code, _, err = self.python("launch.py", "note", "--text=a")
        self.assertEqual(code, 2)
        self.assertIn("Unknown command", err)

    def test_supplied_words_reach_a_saved_command(self):
        (self.folder / "work.py").write_text(
            "def go(*, count: int = 1):\n"
            "    import orders\n    return orders.command.supplied()\n"
        )
        (self.folder / "orders.py").write_text(
            "import hug, work\ncommand = hug.Command(work.go, result='print')\n"
        )
        self.save("orders:command")
        for words, shown in ((["--count=5"], "{'count': 5}\n"), ([], "{}\n")):
            self.assertEqual(self.python("launch.py", *words), (0, shown, ""))

    def test_saving_replaces_only_its_own_file(self):
        path = self.folder / "orders.py"
        before = path.read_bytes()
        code, _, err = self.python("-m", "hug", "save", "orders:main", "orders.py")
        self.assertEqual((code, path.read_bytes()), (2, before))
        self.assertIn("was not written by hug save", err)
        (self.folder / "launch.py").touch()
        self.assertEqual(self.save()[0], 2)  # An empty file is somebody's too.
        (self.folder / "launch.py").unlink()
        self.assertEqual(self.save()[0], 0)
        self.assertEqual(self.save()[0], 0)
        code, _, err = self.python("-m", "hug", "save", "orders:main", "no/where.py")
        self.assertEqual((code, err.count("\n")), (2, 1), err)

    def test_saved_text_stays_text(self):
        with (self.folder / "orders.py").open("a", encoding="utf-8") as file:
            file.write(
                'from enum import StrEnum\nclass T(StrEnum): A = \'a"""\\n\'\n'
                "named = hug.Command(note, description=T.A)\n"
                "def big(*, n: int = 10**5000) -> int: return n\n"
                "large = hug.Command(big)\n"
                'globals()[\'x"""\'] = named\n'
                "inner = hug.Group('inner')\n"
                "inner.cli(help={T.A: {'text': T.A}}, description=T.A)(note)\n"
                "outer = hug.Group()\nouter.include(inner)\n"
            )
        self.assertEqual(self.save('orders:x"""')[0], 2)
        for source in ("orders:named", "orders:large", "orders:outer"):
            self.assertEqual(self.save(source)[0], 0)
            self.assertEqual(self.python("launch.py", "--help")[0], 0)

    def test_a_plan_of_another_hug_runs_live(self):
        for source, words in (("orders:main", ()), ("orders:group", ("quote",))):
            self.save(source)
            path = self.folder / "launch.py"
            text = path.read_text("utf-8")
            path.write_text(text.replace("'plan': 1", "'plan': 99"), "utf-8")
            code, out, err = self.python("launch.py", *words, "tea", "--units=2")
            self.assertEqual((code, err), (0, ""))
            self.assertTrue(out.endswith("6\n"))

    def test_a_secret_value_is_not_repeated(self):
        for words in (("tea", "--pin=hunter2"),):
            self.save()
            code, out, err = self.python("launch.py", *words)
            self.assertEqual(code, 2)
            self.assertIn("argument --pin: invalid int value", err)
            self.assertNotIn("hunter2", out + err)

    def test_a_secret_default_stays_out_of_the_file(self):
        self.save()
        self.assertNotIn("4321", (self.folder / "launch.py").read_text("utf-8"))

    def test_what_cannot_be_saved(self):
        for source in ("orders", "orders:", "orders:quote", "orders:none", "none:main"):
            code, _, err = self.save(source)
            self.assertEqual(code, 2, source)
            self.assertTrue(err.startswith("hug: "), err)
        self.assertFalse((self.folder / "launch.py").exists())
        self.write(APP + "\ndef outer():\n    def inner(): ...\n    return inner\n")
        text = (self.folder / "orders.py").read_text("utf-8")
        (self.folder / "orders.py").write_text(text + "local = hug.Command(outer())\n")
        self.assertEqual(self.save("orders:local")[0], 0)
        self.assertEqual(self.python("launch.py")[0], 0)

    @unittest.skipIf(hug._dev, "hug-dev loads more")
    def test_it_starts_without_slow_modules(self):
        """Not for help, and not to run a command of a group either."""
        self.nested(outer="yes")
        self.save()
        source = """
import sys
before = set(sys.modules)
import launch
try: launch.run_saved(launch.PLAN, ["--help"], source="orders:main")
except SystemExit: pass
launch.run_saved(launch.PLAN, ["admin", "old", "purge"], source="orders:main")
slow = {"typing", "inspect", "re", "dataclasses", "json", "datetime", "textwrap", "enum"}
print("slow:", *(slow & (set(sys.modules) - before)))
"""
        (self.folder / "probe.py").write_text(source)
        code, out, err = self.python("probe.py")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.endswith("1 days\nslow:\n"), out)


if __name__ == "__main__":
    unittest.main()

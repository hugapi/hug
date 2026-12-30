"""Installed wheel tests for managed Python and the same registered operation."""

import asyncio
import importlib.util
import inspect
import socket
import sys
import threading
import unittest
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Annotated
from uuid import UUID

import hug


@contextmanager
def fixture_modules(*modules):
    # Restore just the fixture names. Rolling back all of sys.modules can
    # orphan a lazily imported formatter still referenced by its package.
    with ExitStack() as stack:
        for module in modules:
            name = module.__name__
            if name in sys.modules:
                stack.callback(sys.modules.__setitem__, name, sys.modules[name])
            else:
                stack.callback(sys.modules.pop, name, None)
            sys.modules[name] = module
        yield


class Managed(unittest.TestCase):
    def test_converter_cancellation(self):

        for fail in (True, False):
            self.check_converter_cancellation(fail)

    def check_converter_cancellation(self, fail):
        from concurrent.futures import ThreadPoolExecutor

        app = hug.Group()
        entered = threading.Event()
        release = threading.Event()
        events = []

        @hug.type()
        def first(value):
            events.append("first")
            entered.set()
            if not release.wait(8):
                raise TimeoutError
            if fail:
                raise ValueError("private")
            return value

        @hug.type()
        def second(value):
            events.append("second")
            return value

        @app.get("/check", timeout_ms=500)
        def check(a: first, b: second):
            events.append("handler")

        with hug.TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(client.get, "/check?a=x&b=y")
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(result.result(timeout=4).status_code, 504)
            finally:
                release.set()
        self.assertEqual(events, ["first"])

    def test_converter_message_fallback_and_cleanup(self):
        import copy
        import pickle

        from hug._errors import public_corrections

        seen = []
        for unsafe in ("line\nbreak", " ", "x" * 513, "\x1b"):
            app = hug.Group()
            seen.clear()

            class Resource:
                def cleanup(self, exception):
                    seen.append(exception)

            @hug.directive()
            def resource():
                return Resource()

            @hug.type(exception_handlers={ValueError: unsafe})
            def invalid(value):
                raise ValueError(value)

            @hug.type(
                error_text="Choose a size.",
                exception_handlers={
                    ValueError: lambda value: ValueError("private " + value)
                },
            )
            def rewrite(value):
                raise ValueError(value)

            @app.get("/submit")
            def submit(a: invalid, b: rewrite, db: resource):
                self.fail("handler ran")

            with hug.TestClient(app, legacy_http=True) as client:
                response = client.get("/submit?a=q&b=q")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json(),
                    {"errors": {"a": "Invalid value.", "b": "Choose a size."}},
                )
            self.assertEqual(len(seen), 1)
            self.assertIsInstance(seen[0], hug.InputError)
            self.assertEqual((seen[0].field, seen[0].message), ("a", "Invalid value."))
            seen[0].add_note("cleanup")
            seen[0].stage = "conversion"
            for restored in (
                copy.copy(seen[0]),
                copy.deepcopy(seen[0]),
                pickle.loads(pickle.dumps(seen[0])),
            ):
                self.assertEqual(restored.args, seen[0].args)
                self.assertEqual(restored.__notes__, ["cleanup"])
                self.assertEqual(restored.stage, "conversion")
                self.assertEqual(
                    public_corrections(restored),
                    [("a", "Invalid value."), ("b", "Choose a size.")],
                )
            with self.assertRaisesRegex(ValueError, "private q"):
                rewrite("q")

    def test_multiple_codec_corrections(self):
        app = hug.Group()
        events = []

        @hug.type(exception_handlers={LookupError: "Choose a product."})
        def product(value):
            events.append("product")
            raise LookupError(value)

        @hug.type(error_text="Enter a quantity.")
        def quantity(value):
            events.append("quantity")
            return int(value)

        @hug.type()
        def opaque(value):
            events.append("opaque")
            error = ValueError(value)
            error._hug_declared_message = value
            raise error

        @app.cli("order")
        @app.get("/order")
        @hug.local()
        def order(item: product, count: quantity, note: opaque):
            events.append("called")

        expected = {
            "item": "Choose a product.",
            "count": "Enter a quantity.",
            "note": "Invalid value.",
        }
        query = "/order?item=secret&count=secret&note=secret"
        with hug.TestClient(app) as client:
            result = client.get(query)
            self.assertEqual(result.status_code, 400)
            self.assertEqual(
                result.json()["errors"],
                [
                    {"field": key, "code": "input_error", "message": message}
                    for key, message in expected.items()
                ],
            )
        with hug.TestClient(app, legacy_http=True) as client:
            self.assertEqual(client.get(query).json(), {"errors": expected})
        reply = hug.CliRunner(app).invoke(["order", "secret", "secret", "secret"])
        self.assertEqual(reply.exit_code, 2)
        for message in expected.values():
            self.assertIn(message, reply.stderr)
        self.assertNotIn("secret", reply.stderr)
        import json
        import re
        from urllib.parse import urlencode

        from hug import _mcp, _native

        def submit(item: product, count: quantity, note: opaque) -> str:
            raise AssertionError("invalid inputs reached the operation")

        plan, _, _ = _mcp._plan(submit, lambda value: value)
        inputs = dict.fromkeys(expected, "secret")
        correction = json.loads(_native.invoke_json(plan, json.dumps(inputs)))
        self.assertEqual(correction["status"], "correction")
        self.assertEqual(correction["errors"], result.json()["errors"])
        desktop = _native.desktop_form(plan).submit(inputs)
        self.assertEqual(desktop["errors"], expected)
        form = _native.fixture_ui(plan)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', form(None)[1])[1]
        status, html = form(urlencode({"_hug_csrf": token, **inputs}))
        self.assertEqual(status, 400)
        for message in expected.values():
            self.assertIn(message, html)
        self.assertEqual(events, ["product", "quantity", "opaque"] * 6)

    def test_invalid_correction_batch_is_private(self):
        from hug._errors import _Corrections

        app = hug.Group()
        first = hug.InputError("name", "private detail")

        @app.get("/batch")
        def batch(name: str):
            raise _Corrections(first, hug.InputError(name, "private detail"))

        with hug.TestClient(app) as client:
            for field in ("_actor", "unknown", "name", "name.secret"):
                response = client.get("/batch?name=" + field)
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(b"private detail", response.content)

    def test_startup_and_legacy_commands(self):
        mod = ModuleType("legacy_callbacks")
        parent = ModuleType("command_parent")
        with fixture_modules(mod, parent):
            exec(  # noqa: S102 - test module
                """import hug
events=[]
@hug.startup()
def initialize(api):
    events.append(api.name)
@hug.startup()
async def ready():
    events.append("ready")
@hug.get("/count")
def count():
    return len(events)
""",
                vars(mod),
            )
            self.assertEqual(mod.events, [])
            with hug.TestClient(mod) as client:
                for _ in range(2):
                    self.assertEqual(client.get("/count").json(), 2)
            self.assertEqual(mod.events, ["legacy_callbacks", "ready"])
            commands = ModuleType("nested_commands")
            with fixture_modules(commands):
                exec(  # noqa: S102 - test module
                    """import hug
@hug.cli(version="2.3")
def say(name:"The name", n:hug.types.number):
    return name*n
@hug.cli()
def total(values:list=None):
    return sum(map(int, values))
""",
                    vars(commands),
                )
                exec(  # noqa: S102 - test module
                    """import hug,nested_commands
@hug.extend_api(sub_command="child")
def include():
    return (nested_commands,)
""",
                    vars(parent),
                )
                runner = hug.CliRunner(parent)
                self.assertEqual(
                    runner.invoke(["child", "say", "--version"]).stdout.strip(),
                    "child say 2.3",
                )
                self.assertIn(
                    "The name", runner.invoke(["child", "say", "--help"]).stdout
                )
                self.assertEqual(
                    runner.invoke(["child", "say", "Hi", "2"]).stdout.strip(), "HiHi"
                )
                self.assertEqual(hug.test.cli(commands.total, values=["3", "4"]), 7)
                self.assertNotEqual(runner.invoke(["say", "Hi", "2"]).exit_code, 0)

    def test_legacy_fixed_get_and_status(self):
        app = hug.Group()
        seen = []

        @app.get("/html", output=hug.output_format.html)
        def page(**kwargs):
            seen.append(kwargs)
            return "<p>OK</p>"

        @app.get("/check")
        def check(value: int, response):
            seen.append(value)
            if value < 0:
                response.status = "400 Bad Request"
            if value == 0:
                response.status = "200 OK\r\nX: invalid"

        with hug.test.Client(app) as c:
            self.assertEqual(c.get("/html").data, "<p>OK</p>")
            self.assertEqual(c.get("/html", extra="bad").status_code, 400)
            self.assertEqual(c.get("/check", value=1, response="bad").status_code, 400)
            self.assertEqual(c.get("/check", value=1).status_code, 200)
            self.assertEqual(c.get("/check", value=-1).status_code, 400)
            self.assertEqual(c.get("/check", value=0).status_code, 500)
        self.assertEqual(seen, [{}, 1, -1, 0])

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional Pillow")
    def test_png_pixels_only(self):
        from io import BytesIO

        from PIL import Image

        app = hug.Group()

        @app.get("/pixels", output=hug.output_format.png_image)
        def pixels():
            image = Image.new("RGB", (3, 2), "blue")
            image.info["icc_profile"] = b"private"
            return image

        @app.get("/wrong", output=hug.output_format.png_image)
        def wrong():
            return Image.new("CMYK", (1, 1))

        with hug.TestClient(app) as c:
            with Image.open(BytesIO(c.get("/pixels").content)) as image:
                self.assertEqual(image.getpixel((1, 1)), (0, 0, 255))
                self.assertNotIn("icc_profile", image.info)
            self.assertEqual(c.get("/wrong").status_code, 500)

    def test_alias_versions_and_policy(self):
        app = hug.Group()
        calls = []

        def check(**kwargs):
            calls.append("check")
            return "denied"

        @app.get(("/jobs", "/jobs/{job}"), versions=range(1, 3), requires=check)
        def jobs(job: str):
            calls.append(job)
            return job

        with hug.TestClient(app) as c:
            for version in (1, 2):
                for path in ("jobs?job=7", "jobs/7"):
                    self.assertEqual(c.get(f"/v{version}/{path}").status_code, 403)
        self.assertEqual(calls, ["check"] * 4)
        for paths in ((), ("/a", "/a"), ("/a", "b"), ("/a", None)):
            with self.assertRaises(ValueError):
                hug.get(paths)

    def test_pretty_response_and_status_alias(self):
        app = hug.Group()

        @app.post(
            "/item", status_code="201 Created", output=hug.output_format.pretty_json
        )
        def item():
            return {"title": "demo", "_private": "hidden"}

        with hug.TestClient(app) as c:
            response = c.post("/item", json={})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.text, '{\n    "title": "demo"\n}')
        for opts in (
            {"status_code": "201 OK"},
            {"status_code": True},
            {"status_code": 201, "status": 200},
        ):
            with self.assertRaises(ValueError):
                hug.post("/bad", **opts)

    def test_alternative_status_phrases(self):
        for phrase in (
            "413 Content Too Large",
            "414 URI Too Long",
            "416 Range Not Satisfiable",
            "418 I'm a teapot",
            "422 Unprocessable Entity",
            "422 Unprocessable Content",
        ):
            app = hug.Group()

            @app.get("/example", status_code=phrase)
            def example():
                return "error"

            with hug.TestClient(app) as c:
                self.assertEqual(c.get("/example").status_code, int(phrase[:3]))

    def test_pretty_selection_and_error_map(self):
        app = hug.Group()
        fmt = hug.output_format

        @app.get("/data")
        def data():
            return {"title": "café", "_private": "hidden"}

        @app.get("/errors", status=400, output=fmt.pretty_json)
        def errors():
            return {"errors": [{"code": "invalid", "field": "a", "message": "b"}]}

        choices = fmt.Negotiation(
            {"application/json": fmt.pretty_json}, suffixes={"json": "application/json"}
        )
        with hug.TestClient(app, negotiation=choices, legacy_http=True) as client:
            for path in ("/data", "/data.json"):
                self.assertEqual(
                    client.get(path, headers={"Accept": "application/json"}).text,
                    '{\n    "title": "café"\n}',
                )
            self.assertEqual(client.get("/errors").json(), {"errors": {"a": "b"}})

    def test_stream_requires_explicit_context_policy(self):
        mod = ModuleType("context_stream")
        with fixture_modules(mod):
            exec(  # noqa: S102 - isolated application module
                """import hug
from typing import Iterator
@hug.context_factory()
def deny():
    raise PermissionError
@hug.stream("/private")
def private()->Iterator[int]:
    yield 1
""",
                vars(mod),
            )
            with (
                self.assertRaisesRegex(ValueError, "cannot use module context hooks"),
                hug.TestClient(mod),
            ):
                self.fail("Must fail before serving")

    def test_page_and_form_context_denial(self):
        for registration in (
            '@hug.page("/p")\ndef page(): return hug.text("private")',
            '@hug.ui("/p")\ndef form(value:str)->str: return value',
            '@hug.ui("/p",provide={"_actor":actor})\ndef form(value:str,*,_actor)->str: return value',
        ):
            mod = ModuleType("guarded_forms")
            with (
                self.subTest(registration=registration),
                fixture_modules(mod),
            ):
                exec(  # noqa: S102 - isolated registration
                    """import hug
@hug.context_factory()
def deny():
    raise PermissionError
def actor(request):
    raise AssertionError
"""
                    + registration,
                    vars(mod),
                )
                with (
                    self.assertRaisesRegex(
                        ValueError, "cannot use module context hooks"
                    ),
                    hug.TestClient(mod),
                ):
                    self.fail("Module policy must not be skipped")

    def test_contextual_inputs_require_request_metadata(self):
        for route in ("stream", "page", "ui", "protected"):
            declaration = (
                'ui("/sample", provide={"_actor": actor})'
                if route == "protected"
                else f'{route}("/sample")'
            )
            actor = ", *, _actor" if route == "protected" else ""
            for annotation, field in (
                ("Row", r"item\.amount"),
                ("offset", "item"),
                ("list[Row]", r"item\[\]\.amount"),
            ):
                mod = ModuleType("contextual_inputs")
                with (
                    self.subTest(route=route, annotation=annotation),
                    fixture_modules(mod),
                ):
                    exec(  # noqa: S102 - isolated registrations
                        f"""import hug
from dataclasses import dataclass
from typing import Iterator
@hug.type(accept_context=True)
def offset(value,context):return value
@dataclass
class Row:
    amount:offset
def actor(request):raise AssertionError
@hug.{declaration}
def sample(item:{annotation}{actor}):
    raise AssertionError
""",
                        vars(mod),
                    )
                    with (
                        self.assertRaisesRegex(
                            ValueError, rf"^{field}: .*cannot supply request context"
                        ),
                        hug.TestClient(mod),
                    ):
                        self.fail("Reject incompatible input before dispatch")

    def test_converter_class_requires_instantiation(self):
        app = hug.Group()

        @app.get("/items")
        def items(values: hug.types.DelimitedList[int]):
            raise AssertionError

        with (
            self.assertRaisesRegex(TypeError, "values: instantiate the converter"),
            hug.TestClient(app),
        ):
            self.fail("Uninstantiated converter passed planning")

    def test_converter_override(self):
        app = hug.Group()

        class Even(hug.types.InRange):
            def __call__(self, value):
                result = super().__call__(value)
                if result % 2:
                    raise ValueError("Even numbers only")
                return result

        even = Even(0, 10)

        @app.get("/even")
        def echo(value: even):
            return value

        self.assertEqual(hug.types.Chain(even)("4"), 4)
        with hug.TestClient(app) as c:
            self.assertEqual(c.get("/even?value=4").json(), 4)
            self.assertEqual(c.get("/even?value=3").status_code, 400)

    def test_encoded_png_stream(self):
        from io import BytesIO

        app = hug.Group()

        @app.get("/png", output=hug.output_format.png_image)
        def image(size: int):
            stream = BytesIO(
                b"skip" + (b"\x89PNG\r\n\x1a\n" if size else b"bad") + b"x" * size
            )
            stream.seek(4)
            return stream

        with hug.TestClient(app) as c:
            self.assertEqual(c.get("/png?size=1").content, b"\x89PNG\r\n\x1a\nx")
            for size in (0, 16 * 1024 * 1024):
                self.assertEqual(c.get(f"/png?size={size}").status_code, 500)

    def test_http_args(self):
        app = hug.Group()
        seen = []

        @hug.type(extend=hug.types.number)
        def quantity(value):
            seen.append(value)
            return value + 1

        hints = {"n": quantity}

        @hug.local()
        @app.get("/custom", args=hints)
        @app.get("/native", args={"n": int})
        def read(n: str) -> str:
            return f"{type(n).__name__}:{n}"

        hints["n"] = bool
        self.assertIs(inspect.signature(read).parameters["n"].annotation, str)
        with self.assertRaisesRegex(ValueError, "args="):
            read(1)
        self.assertEqual(read.raw(1), "int:1")
        docs = hug.openapi(app)["paths"]
        self.assertEqual(
            docs["/custom"]["get"]["parameters"][0]["schema"]["type"], "string"
        )
        self.assertEqual(
            docs["/native"]["get"]["parameters"][0]["schema"]["type"], "integer"
        )
        self.assertFalse(seen)
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/custom?n=2").json(), "int:3")
            self.assertEqual(client.get("/native?n=2").json(), "int:2")
            bad = client.get("/custom?n=private-input")
            self.assertEqual(bad.status_code, 400)
            self.assertNotIn("private-input", bad.text)
        self.assertEqual(seen, [2])

        api = hug.Group()

        @api.get("/double", args={"n": int, "return": int}, versions=range(1, 3))
        def double(n):
            return n * 2

        self.assertEqual(double("3"), "33")
        self.assertEqual(hug.use.Local(api, version=2).double(3), 6)

    def test_http_args_policy(self):
        from hug._errors import InputError
        from hug.wsgi import Application

        commands = hug.Group()
        routes = hug.Group()
        invoked = []

        @commands.cli("pay")
        @routes.get("/pay", args={"amount": hug.types.in_range(1, 10)})
        def pay(amount: int) -> int:
            invoked.append(amount)
            return amount

        result = hug.CliRunner(commands).invoke(["pay", "99"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("args=", result.stderr)
        with self.assertRaisesRegex(ValueError, "args="):
            hug.call(pay, 99)
        with hug.TestClient(routes) as client:
            self.assertEqual(client.get("/pay?amount=99").status_code, 400)
            self.assertEqual(client.get("/pay?amount=3").json(), 3)
        self.assertEqual(invoked, [3])
        self.assertEqual(pay(99), 99)

        @hug.local()
        @routes.get("/same", args={"n": int})
        @routes.get("/empty", args={})
        def same(n: int) -> int:
            return n

        self.assertEqual(same("3"), 3)
        with hug.TestClient(routes) as client:
            self.assertEqual(client.get("/empty?n=2").json(), 2)

        class Rec(hug.types.Schema):
            n = hug.types.number

        trusted = hug.Group()

        @trusted.post("/s", args={"item": Rec}, raise_on_invalid=True)
        def store(item) -> int:
            return item.n

        with self.assertRaisesRegex(ValueError, "/s: raise_on_invalid"):
            Application(trusted, host="local")
        try:
            raise OSError("unrelated")
        except OSError:
            with self.assertRaises(InputError):
                hug.test.post(trusted, "/s", {"item": {"n": "x"}})

        for key in ("_actor", 42, ""):
            with self.assertRaisesRegex(ValueError, "public parameter"):
                hug.get("/policy", args={key: str})
        with self.assertRaisesRegex(TypeError, "boolean"):
            hug.get("/policy", raise_on_invalid="yes")
        for key, hint, expected in (
            ("missing", int, "unknown"),
            ("actor", str, "directives"),
            ("count", str, "constraint"),
            ("return", str, "projection"),
            ("password", str, "credentials"),
        ):
            app = hug.Group()

            @app.get("/policy", args={key: hint})
            def guarded(
                actor: hug.directives.user,
                count: hug.types.in_range(1, 10),
                password: str,
            ) -> int:
                raise AssertionError

            with self.assertRaisesRegex(ValueError, expected):
                hug.openapi(app)

        app = hug.Group()
        events = []

        def deny():
            events.append("deny")
            return False

        @hug.type()
        def convert(value):
            events.append("convert")
            return value

        @app.get("/protected", args={"value": convert}, requires=deny)
        def protected(value):
            events.append("called")

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/protected?value=a").status_code, 403)
        self.assertEqual(events, ["deny"])

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_http_args_marshmallow(self):
        from marshmallow import Schema, ValidationError, fields, validate

        from hug.exceptions import InvalidTypeData

        calls = []

        class Public(Schema):
            bar = fields.Integer()

        def verify(value):
            calls.append(value)

        spec = {
            "foo": fields.Integer(validate=[validate.Range(min=1), verify]),
            "return": Public(),
        }
        app = hug.Group()

        @app.get("/hello", args=spec)
        def hello(foo: int) -> dict:
            calls.append("run")
            return {"bar": foo, "password": "private"}

        docs = hug.openapi(app)["paths"]["/hello"]["get"]
        self.assertNotIn("password", str(docs))
        self.assertEqual(
            docs["responses"]["200"]["content"]["application/json"]["schema"][
                "properties"
            ]["bar"]["type"],
            "integer",
        )
        self.assertFalse(calls)
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/hello?foo=4").json(), {"bar": 4})
            self.assertEqual(client.get("/hello?foo=0").status_code, 400)
        self.assertEqual(calls, [4, "run", 0])

        exposed = hug.Group()

        @exposed.cli("profile")
        @exposed.get("/profile", args={"return": Public()})
        def profile():
            calls.append("unsafe")
            return {"bar": 1, "internal": "private"}

        result = hug.CliRunner(exposed).invoke(["profile"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("args=", result.stderr)
        self.assertNotIn("private", result.stdout)

        tests = hug.Group()

        @tests.get("/check", args=spec, raise_on_invalid=True)
        def check(foo: int) -> dict:
            calls.append("test")
            return {"bar": "bad" if foo == 1 else foo}

        with (
            self.assertRaisesRegex(ValueError, "hug.test"),
            hug.TestClient(tests, legacy_http=True),
        ):
            self.fail()
        with hug.test.Client(tests) as client:
            with self.assertRaises(ValidationError):
                client.get("/check", foo="a")
            with self.assertRaises(InvalidTypeData):
                client.get("/check", foo=1)
            self.assertEqual(client.get("/check", foo=2).data, {"bar": 2})
        self.assertEqual(calls, [4, "run", 0, 1, "test", 2, "test"])

    def test_mutable_schema(self):
        conversions = []

        @hug.type(extend=hug.types.number)
        def positive(value):
            conversions.append(value)
            if value <= 0:
                raise ValueError("Choose a positive number.")
            return value

        class Base(hug.types.Schema):
            count = positive

        class Item(Base):
            label = hug.types.text

        @hug.local()
        def unpack(item: Item):
            return item.count, item.label

        item = Item({"count": "2"})
        self.assertIs(Item(item), item)
        self.assertEqual((item.count, item._count, item.label), (2, 2, None))
        self.assertEqual(unpack(item), (2, None))
        self.assertEqual(conversions, [2])
        item.label = "tools"
        with self.assertRaises(ValueError):
            item.count = "-1"
        self.assertEqual(item.count, 2)
        with self.assertRaises(AttributeError):
            del item.count
        with self.assertRaises(AttributeError):
            item._count = -1
        for data in (
            {"unknown": "x"},
            {"_count": -1},
            {"force": True},
            {"__dict__": {}},
        ):
            with self.assertRaises(ValueError):
                Item(data)
        self.assertEqual(unpack({"count": "3", "label": "x"}), (3, "x"))
        self.assertIn("item", unpack({"count": "0"})["errors"])
        forced = Item({"count": -1}, force=True)
        self.assertEqual(forced.count, -1)
        self.assertIn("item", unpack(forced)["errors"])
        forced.count = "5"
        self.assertEqual(unpack(forced), (5, None))

        class Report(hug.types.Schema):
            dump = hug.types.text

        @hug.local()
        def report(item: Report) -> Report:
            return item

        self.assertEqual(report({"dump": "data"}).dump, "data")

        class Payment(hug.types.Schema):
            amount = hug.types.decimal

        with self.assertRaises(ValueError):
            Payment({"amount": "NaN"})
        payment = Payment({"amount": "12.50"})
        with self.assertRaises(ValueError):
            payment.amount = "Infinity"
        self.assertEqual(payment.amount, Decimal("12.50"))

    def test_schema_wire_contract(self):
        class Line(hug.types.Schema):
            title = hug.types.text
            units = hug.types.in_range(1, 10)

        class Order(hug.types.Schema):
            item = hug.types.uuid
            line = Line

        class Account(hug.types.Schema):
            name = hug.types.text
            password = hug.types.text

        app = hug.Group()
        effects = []

        @app.post("/orders", inputs={"order": "embedded"})
        def save(order: Order) -> Order:
            effects.append(order.line.units)
            self.assertIs(type(order.item), UUID)
            return order

        @app.post("/bulk", inputs={"orders": ("body", "")}, include=("item",))
        def bulk(orders: list[Order]) -> list[Order]:
            effects.extend(order.line.units for order in orders)
            return orders

        @app.get("/account")
        def account() -> Account:
            return Account({"name": "Ada", "password": "hidden"})

        @app.get("/unvalidated")
        def unvalidated() -> Line:
            return Line({"title": "unchecked", "units": 0}, force=True)

        @app.get("/incomplete")
        def incomplete() -> Line:
            return Line({"title": "partial"})

        doc = hug.openapi(app)["paths"]

        def schema(path):
            return doc[path]["post"]["requestBody"]["content"]["application/json"][
                "schema"
            ]

        shape = schema("/orders")["properties"]["order"]
        self.assertEqual(shape, schema("/bulk")["items"])
        self.assertEqual(schema("/bulk")["maxItems"], 128)
        self.assertEqual(shape["properties"]["item"]["format"], "uuid")
        units = shape["properties"]["line"]["properties"]["units"]
        self.assertEqual((units["minimum"], units["exclusiveMaximum"]), (1, 10))
        self.assertNotIn("password", str(doc["/account"]))
        self.assertFalse(effects)
        good = {"item": str(UUID(int=1)), "line": {"title": "tools", "units": 3}}
        with hug.TestClient(app) as client:
            self.assertEqual(client.post("/orders", json={"order": good}).json(), good)
            self.assertEqual(
                client.post("/bulk", json=[good]).json(), [{"item": good["item"]}]
            )
            for bad in (
                dict(good, force=True),
                dict(good, item="private-input"),
                dict(good, _item="private-input"),
                {"item": good["item"]},
                *[
                    dict(good, line={"title": "a", "units": x})
                    for x in (10, 0, "2", True)
                ],
            ):
                for path, body in (("/orders", {"order": bad}), ("/bulk", [good, bad])):
                    result = client.post(path, json=body)
                    self.assertEqual(result.status_code, 400, result.text)
                    self.assertNotIn("private-input", result.text)
            for units in ("bad", 11):
                invalid = dict(good, line={"title": "a", "units": units})
                problem = client.post("/bulk", json=[good, invalid]).json()["errors"][0]
                self.assertEqual(problem["field"], "orders")
                self.assertIn("orders[1].line.units", problem["message"])
            self.assertEqual(client.post("/bulk", json=[good] * 129).status_code, 400)
            self.assertEqual(client.get("/account").json(), {"name": "Ada"})
            for path in ("/unvalidated", "/incomplete"):
                response = client.get(path)
                self.assertEqual(response.status_code, 500)
                self.assertNotIn("unchecked", response.text)
        self.assertEqual(effects, [3, 3])
        forbidden = hug.Group()

        @forbidden.post("/secret")
        def secret(account: Account) -> str:
            return account.name

        with self.assertRaisesRegex(ValueError, "nonsensitive"):
            hug.openapi(forbidden)

    def test_schema_declarations(self):
        class Line(hug.types.Schema):
            title = hug.types.text

        @hug.type(extend=hug.types.InRange)
        def quantity(value):
            return value

        for hint in (int, quantity, hug.types.InRange):
            with self.subTest(hint=hint), self.assertRaisesRegex(TypeError, "units:"):

                class Broken(hug.types.Schema):
                    units = hint

        for hint in (
            hug.types.Multiple[Line](),
            hug.types.Nullable(Line),
            hug.types.Nullable(hug.types.text),
            hug.types.one_of([1, 2]),
            hug.types.in_range(0, float("inf"), hug.types.float_number),
            hug.types.in_range(Decimal(1), Decimal(5)),
        ):

            class Item(hug.types.Schema):
                value = hint

            app = hug.Group()

            @app.post("/save")
            def save(item: Item) -> int:
                raise AssertionError

            with (
                self.subTest(hint=hint),
                self.assertRaisesRegex(ValueError, r"item\.value:"),
            ):
                hug.openapi(app)

    def test_schema_context(self):
        mod = ModuleType("mutable_context")
        with fixture_modules(mod):
            exec(  # noqa: S102 - isolated application
                """import hug
events=[]
@hug.context_factory()
def start():
    events.append("start")
    return {"offset":len(events)}
@hug.delete_context()
def finish(context):
    events.append("end")
@hug.type(accept_context=True)
def offset(value,context):
    events.append("convert")
    return int(value)+context["offset"]
class Entry(hug.types.Schema):
    units=offset
class Order(hug.types.Schema):
    entry=Entry
@hug.post("/orders")
@hug.local()
def add(orders:list[Order])->int:
    events.append("run")
    return sum(order.entry.units for order in orders)
""",
                vars(mod),
            )
            rows = [{"entry": {"units": "2"}}] * 2
            self.assertEqual(mod.add(rows), 6)
            with hug.TestClient(mod) as client:
                self.assertEqual(
                    client.post("/orders", json={"orders": rows}).json(), 16
                )
                self.assertEqual(
                    client.post(
                        "/orders",
                        json={"orders": [{"entry": {"units": "private-input"}}]},
                    ).status_code,
                    400,
                )
            self.assertEqual(
                mod.events,
                ["start", "convert", "convert", "run", "end"] * 2
                + ["start", "convert", "end"],
            )

            previous = mod.Order(rows[0], context={"offset": 42})
            self.assertIn("orders", mod.add([previous])["errors"])
            with self.assertRaisesRegex(ValueError, "context"):
                previous.entry.units = "1"

    def test_compatibility_types(self):
        types = hug.types
        self.assertEqual(types.Multiple[int]()(["1", "2"]), [1, 2])
        self.assertEqual(types.multi(types.json, types.smart_boolean)("t"), True)
        self.assertEqual(types.json(['["a"', '"b"]']), ["a", "b"])
        for bad in ('{"b":1,"b":2}', "NaN", "[" * 65 + "]" * 65):
            with self.assertRaises(ValueError):
                types.json(bad)
        with self.assertRaisesRegex(ValueError, "key type"):
            types.InlineDictionary[int, int, int]()("1:2")
        with self.assertRaisesRegex(ValueError, "4096"):
            types.comma_separated_list("," * 4096)
        self.assertEqual(types.accept(int)("1"), 1)
        self.assertEqual(types.length(2, 3)(42), "42")
        for rule in (
            types.less_than,
            types.greater_than,
            types.shorter_than,
            types.longer_than,
        ):
            with self.assertRaises(ValueError):
                rule(1)("1")
        app = hug.Group()

        @app.get("/numbers")
        @app.post("/numbers")
        def numbers(value: types.Multiple[int]()):
            return value

        @app.get("/tag")
        @hug.local()
        def tag(value: types.cut_off(3), count: types.greater_than(0)):
            return value * count

        self.assertEqual(tag("long", "2"), "lonlon")
        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/numbers", params={"value": ["1", "2"]}).json(), [1, 2]
            )
            self.assertEqual(
                client.post("/numbers", json={"value": [1, 2]}).json(), [1, 2]
            )
            self.assertEqual(
                client.post("/numbers", json={"value": [1] * 129}).status_code, 400
            )
            self.assertEqual(
                client.get("/tag", params={"value": "long", "count": "2"}).json(),
                "lonlon",
            )
            self.assertEqual(
                client.get("/tag", params={"value": "long", "count": "0"}).status_code,
                400,
            )

    def test_startup_rejects_late_middleware(self):
        mod = ModuleType("late_middleware")
        with fixture_modules(mod):
            exec(  # noqa: S102 - test module
                """import hug
@hug.startup()
def initialize(api):
    api.http.add_middleware(object())
@hug.get("/ok")
def ok():
    return 42
""",
                vars(mod),
            )
            for _ in range(2):
                with (
                    self.assertRaisesRegex(ValueError, "before startup"),
                    hug.TestClient(mod),
                ):
                    self.fail()
                self.assertNotIn("__hug_middleware__", vars(mod))

    def test_context_denial_on_the_native_listener(self):
        import tempfile

        from test_runtime import request, server

        with tempfile.TemporaryDirectory() as root:
            source = Path(root, "secure.py")
            source.write_text("""import hug
from pathlib import Path
@hug.context_factory()
def context():
    raise PermissionError
@hug.get("/sealed")
def sealed():
    Path("ran").touch()
    return "private"
""")
            with server(Path(root), "secure.py", dev=True) as host:
                status, _, body = request(host, path="/sealed")
                self.assertEqual(status, 403)
                self.assertNotIn("private", body)
                self.assertFalse(Path(root, "ran").exists())

    def test_legacy_runtime_help(self):
        import os
        import subprocess
        import tempfile

        from test_runtime import HUG

        with self.assertRaisesRegex(ValueError, "version parameter"):

            @hug.cli(version="1.0")
            def collide(version: bool = False):
                return version

        with tempfile.TemporaryDirectory() as root:
            Path(root, "sample.py").write_text("""import hug
@hug.cli(version="9")
def echo(name:"The name"):
    return name
@hug.cli()
def later():
    return "more"
""")
            for args, expected in (
                (["inspect", "--runtime", "sample.py"], "later"),
                (["run", "sample.py", "echo", "--version"], "9"),
                (["run", "sample.py", "echo", "Joe"], "Joe"),
            ):
                result = subprocess.run(
                    [HUG, *args],
                    cwd=root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    text=True,
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(expected, result.stdout)

    def test_codec_context(self):
        module = ModuleType("converter_context")
        with fixture_modules(module):
            exec(  # noqa: S102 - test module
                """import hug
events=[]
@hug.context_factory()
def start():
    events.append("start")
    return {"n":len(events)}
@hug.delete_context()
def end(context):
    events.append(("end",context["n"]))
@hug.type(extend=hug.types.number,accept_context=True,error_text="Invalid quantity.")
def offset(value,context):
    if value<0:raise ValueError("private")
    return value+context["n"]
@hug.get("/quantity")
@hug.local()
def quantity(value:offset):
    return value
from typing import Annotated
@hug.type(extend=Annotated[offset,"offset"])
def increment(value):
    return value+1
@hug.get("/extended")
@hug.local()
def extended(value:increment):
    return value
@hug.type(extend=list[dict[str,tuple[offset,set[offset]]]])
def records(value):return value
@hug.local()
def compound(value:records):return value
@hug.get("/nested")
@hug.local()
def nested(a:Annotated[offset,"doc"], b:hug.types.Chain(offset), c:hug.types.Nullable(offset), d:hug.types.multi(offset), e:hug.types.DelimitedList[offset]()):
    return [a,b,c,d,e]
""",
                vars(module),
            )
            self.assertEqual(module.offset("4", {"n": 8}), 12)
            self.assertEqual(module.quantity("1"), 2)
            with hug.test.Client(module) as client:
                self.assertEqual(client.get("/quantity", value="1").data, 4)
                failure = client.get("/quantity", value="-1")
                self.assertEqual(failure.status_code, 400)
                self.assertNotIn("private", str(failure.data))
            self.assertEqual(
                module.events,
                ["start", ("end", 1), "start", ("end", 3), "start", ("end", 5)],
            )

            module.events.clear()
            self.assertEqual(
                module.nested("1", "2", "3", "4", "5,6"), [2, 3, 4, 5, [6, 7]]
            )
            with hug.TestClient(module) as c:
                result = c.get(
                    "/nested",
                    params={"a": "1", "b": "2", "c": "3", "d": "4", "e": "5,6"},
                )
                self.assertEqual(result.json(), [4, 5, 6, 7, [8, 9]])
            self.assertEqual(module.events, ["start", ("end", 1), "start", ("end", 3)])

            module.events.clear()
            self.assertEqual(module.extended("4"), 6)
            with hug.TestClient(module) as client:
                self.assertEqual(client.get("/extended?value=4").json(), 8)

            module.events.clear()
            self.assertEqual(module.compound([{"x": ("3", ["4"])}]), [{"x": (4, {5})}])

            class MissingContext(hug.types.DelimitedList[module.offset]):
                def __call__(self, value):
                    return super().__call__(value)

            with self.assertRaisesRegex(TypeError, "forward context="):
                hug.types.Chain(MissingContext())("1,2", context={"n": 1})

            with self.assertRaisesRegex(TypeError, "forward context="):
                hug.types.multi(MissingContext(), str)("1,2", context={"n": 1})

    def test_record_codec_context_and_errors(self):
        mod = ModuleType("contextual_records")
        with fixture_modules(mod):
            exec(  # noqa: S102 - isolated application
                """import hug
from dataclasses import dataclass
from uuid import UUID
events=[]
@hug.context_factory()
def factory():
    events.append("start")
    return {"n":len(events)}
@hug.delete_context()
def release(context):
    events.append("end")
@hug.type(extend=hug.types.number,accept_context=True)
def offset(value,context):
    return value+context["n"]
@dataclass
class Line:
    units:offset
    item:UUID
@hug.post("/price")
def price(main:Line,others:list[Line])->int:
    events.append("handler")
    return main.units+sum(row.units for row in others)
""",
                vars(mod),
            )
            row = {"units": "1", "item": str(UUID(int=1))}
            with hug.TestClient(mod) as c:
                self.assertEqual(
                    c.post("/price", json={"main": row, "others": [row]}).json(), 4
                )
                for field in ("units", "item"):
                    bad = dict(row, **{field: "private-input"})
                    for path, main, others in (
                        ("main", bad, [row]),
                        ("others[1]", row, [row, bad]),
                    ):
                        response = c.post(
                            "/price", json={"main": main, "others": others}
                        )
                        self.assertEqual(response.status_code, 400, response.text)
                        self.assertEqual(
                            response.json()["errors"][0]["field"], path + "." + field
                        )
                        self.assertNotIn("private-input", response.text)
            self.assertEqual(
                mod.events, ["start", "handler", "end"] + ["start", "end"] * 4
            )

    def test_old_command_spelling(self):
        api = hug.API("shop")

        @hug.object(name="shop", api=api)
        class Shop:
            @hug.object.cli
            def price(self, n: int = 2):
                return n * 4

        self.assertEqual(hug.test.cli(Shop.price, n=3), 12)
        self.assertEqual(hug.test.cli("price", api=api), 8)

        @api.group.cli(requires=lambda: False)
        def denied():
            self.fail()

        self.assertIsInstance(hug.test.cli("denied", api=api), PermissionError)
        with self.assertRaises(PermissionError):
            hug.call(denied)

    def test_binding(self):
        def add(a: int, b: int):
            """Add two values."""
            return a + b

        managed = hug.local()(add)
        self.assertEqual(add("1", "2"), "12")
        self.assertEqual(hug.call(add, "1", "2"), 3)
        self.assertEqual(managed("1", "2"), 3)
        self.assertEqual(hug.call(managed, "1", b="2"), 3)
        self.assertIs(managed.raw, add)
        self.assertEqual(inspect.signature(add), inspect.signature(managed))
        self.assertEqual(managed.__doc__, add.__doc__)
        self.assertEqual(
            managed("x", "2"),
            {"errors": {"a": "invalid literal for int() with base 10: 'x'"}},
        )
        self.assertEqual(
            managed("1"), {"errors": {"b": "Required parameter 'b' not supplied"}}
        )
        with self.assertRaises(TypeError):
            managed("1", a=1, b=1)
        with self.assertRaises(ValueError):
            hug.local(raise_on_invalid=True)(add)("a", 1)
        self.assertEqual(hug.local(validate=False)(add)("1", "2"), "12")

    def test_local_variadic_binding(self):
        seen = []

        def number(value):
            seen.append(value)
            return int(value)

        def amounts(base: int, /, *items: number, tax: int = 0, **charges: number):
            return base, items, tax, charges

        values = ("1", "2", "3")
        charges = {"base": "4", "tax": "5", "items": "6"}
        expected = (1, (2, 3), 5, {"base": 4, "items": 6})
        managed = hug.local()(amounts)
        self.assertEqual(hug.call(managed, *values, **charges), expected)
        self.assertEqual(seen, ["2", "3", "4", "6"])
        self.assertEqual(managed("1"), (1, (), 0, {}))
        raw = ("1", ("2", "3"), "5", {"base": "4", "items": "6"})
        self.assertEqual(managed.raw(*values, **charges), raw)
        self.assertEqual(hug.local(validate=False)(amounts)(*values, **charges), raw)
        self.assertEqual(seen, ["2", "3", "4", "6"])

    def test_variadic_errors_and_cleanup(self):
        events = []

        class Resource:
            def cleanup(self, exception):
                events.append(("cleanup", type(exception).__name__))

        @hug.directive()
        def resource():
            return Resource()

        def number(value):
            if value == "bad":
                raise ValueError("Enter a number.")
            return int(value)

        async def add(*items: number, handle: resource, **charges: number):
            events.append("handler")
            return sum(items) + sum(charges.values())

        self.assertEqual(asyncio.run(hug.call(add, "2", tip="3")), 5)
        self.assertEqual(events, ["handler", ("cleanup", "NoneType")])
        events.clear()
        invalid = asyncio.run(hug.call(add, "bad", "1", "bad", fee="bad"))
        self.assertEqual(
            invalid,
            {
                "errors": {
                    "items": {0: "Enter a number.", 2: "Enter a number."},
                    "charges": {"fee": "Enter a number."},
                }
            },
        )
        self.assertEqual(events, [("cleanup", "NoneType")])
        with self.assertRaisesRegex(ValueError, "Enter a number"):
            asyncio.run(hug.local(raise_on_invalid=True)(add)(fee="bad"))
        self.assertEqual(events[-1], ("cleanup", "ValueError"))

    def test_variadic_predicates_and_options(self):
        @hug.local()
        @hug.require(
            lambda items: all(i > 0 for i in items),
            field="items",
            message="Use positive values.",
        )
        def total(*items: int):
            return sum(items)

        self.assertEqual(total(), 0)
        self.assertEqual(total("1", "2"), 3)
        with self.assertRaises(hug.InputError):
            total("-1")
        with self.assertRaisesRegex(ValueError, "variadic"):
            hug.local(map_params={"values": "items"})(total.raw)

    def test_variadic_defaults_and_guarantees(self):
        seen = []

        def check(result, base, items, charges):
            seen.append((base, items, charges))
            return result == base + sum(items) + sum(charges.values())

        @hug.ensure(check)
        @hug.local()
        def total(base: int = 5, /, *items: int, **charges: int) -> int:
            return base + sum(items) + sum(charges.values())

        self.assertEqual(total(), 5)
        self.assertEqual(total(fee="2"), 7)
        self.assertEqual(total("1", "4", fee="2"), 7)
        self.assertEqual(
            seen, [(5, (), {}), (5, (), {"fee": 2}), (1, (4,), {"fee": 2})]
        )

    def test_variadic_bound_precedes_conversion(self):
        seen = []

        def convert(value):
            seen.append(value)
            return value

        @hug.local()
        def echo(*items: convert, **charges: convert):
            return len(items) + len(charges)

        many = ["a"] * 4097
        too_many = "Expected at most 4096 items"
        self.assertEqual(
            echo(*many, **{str(i): v for i, v in enumerate(many)}),
            {"errors": {"items": too_many, "charges": "Expected at most 4096 entries"}},
        )
        self.assertEqual(seen, [])
        self.assertEqual(echo(*many[:-1]), 4096)
        self.assertEqual(len(seen), 4096)

    def test_local_preserves_method_descriptors(self):
        events = []

        def permit():
            events.append("check")

        def convert(value):
            events.append(("convert", value))
            return int(value)

        class Account:
            @hug.local(requires=permit)
            @classmethod
            async def credit(cls, amount: int) -> int:
                """Apply credit."""
                events.append((cls, amount))
                return amount

            @hug.local(requires=permit)
            @staticmethod
            def charge(amount: convert):
                return amount

            @classmethod
            @hug.local()
            def owner(cls, amount: int):
                return cls, amount

            @staticmethod
            @hug.local()
            def rate(amount: int):
                return amount

        class Team(Account):
            pass

        for cls in (Account, Team):
            for obj in (cls, cls()):
                self.assertTrue(inspect.iscoroutinefunction(obj.credit))
                self.assertEqual(obj.credit.__doc__, "Apply credit.")
                self.assertEqual(
                    list(inspect.signature(obj.credit).parameters), ["amount"]
                )
                self.assertEqual(asyncio.run(hug.call(obj.credit, "5")), 5)
                self.assertEqual(events, ["check", (cls, 5)])
                events.clear()
                self.assertEqual(obj.charge("6"), 6)
                self.assertEqual(events, ["check", ("convert", "6")])
                events.clear()
                self.assertEqual(obj.owner("2"), (cls, 2))
                self.assertEqual(obj.rate("3"), 3)
                self.assertEqual(obj.charge.raw("6"), "6")
                self.assertEqual(asyncio.run(obj.credit.raw(cls, "5")), "5")
                self.assertEqual(events, [(cls, "5")])
                events.clear()

        app = hug.Group()
        app.cli("credit")(app.get("/credit")(Team.credit))
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/credit?amount=4").json(), 4)
        self.assertEqual(events, ["check", (Team, 4)])
        events.clear()
        self.assertEqual(hug.CliRunner(app).invoke(["credit", "7"]).exit_code, 0)
        self.assertEqual(events, ["check", (Team, 7)])

    def test_forwarding_annotations_are_not_element_converters(self):
        from collections.abc import Callable
        from typing import ParamSpec, TypedDict, TypeVar, TypeVarTuple, Unpack

        class Options(TypedDict, total=False):
            retries: int

        params = ParamSpec("params")
        values = TypeVarTuple("values")
        element = TypeVar("element")

        def fetch(*args: *tuple[int, str], **kwargs: Unpack[Options]):
            return args, kwargs

        def forward(*args: params.args, **kwargs: params.kwargs):
            return args, kwargs

        def generic(*args: *values, **kwargs: element):
            return args, kwargs

        for fn in (fetch, forward, generic):
            self.assertEqual(
                hug.call(fn, 1, "a", retries=3), ((1, "a"), {"retries": 3})
            )

        def callbacks(*args: Callable[[str], str], **kwargs: int | str):
            return args, kwargs

        def objects(*args: object):
            return args

        self.assertEqual(hug.call(callbacks, str, id="01"), ((str,), {"id": "01"}))
        self.assertEqual(hug.call(objects, self), (self,))

        def optional(*args: int | None):
            return args

        self.assertEqual(hug.call(optional, "1", None), (1, None))

    def test_variadic_directives_and_reserved_names(self):
        seen = []

        def supply(*args: hug.directives.user):
            return args

        self.assertEqual(hug.local(directives=False)(supply)("A"), ("A",))
        self.assertEqual(
            hug.local(skip_directives=True, validate=False)(supply)("B"), ("B",)
        )
        with self.assertRaisesRegex(TypeError, "named parameters"):
            hug.local(requires=lambda: seen.append("checked"))(supply)("C")
        self.assertEqual(seen, [])

        def names(*hug_timer, **hug_api_version):
            return hug_timer, hug_api_version

        self.assertEqual(hug.call(names, 1, label="x"), ((1,), {"label": "x"}))

    def test_partial_observes_original_rules_and_converts_once(self):
        from functools import partial

        events = []

        def number(value):
            events.append(("convert", value))
            return int(value)

        @hug.ensure(lambda result, a, b: result == a + b)
        @hug.require(lambda b: b > 0, field="b", message="Use positive values.")
        def add(a: number, b: number) -> int:
            events.append("handler")
            return a + b

        first = partial(add, "1")
        self.assertEqual(first("2"), "12")
        events.clear()
        with self.assertRaises(hug.InputError):
            hug.call(first, "-1")
        self.assertEqual(events, [("convert", "1"), ("convert", "-1")])
        events.clear()
        managed = hug.local(output=str, requires=lambda: events.append("checked"))(add)
        self.assertEqual(hug.call(partial(managed, "1", b="3"), b="2"), "3")
        self.assertEqual(
            events, ["checked", ("convert", "1"), ("convert", "2"), "handler"]
        )
        events.clear()
        app = hug.Group()
        app.get("/sum", requires=lambda: False)(add)
        with self.assertRaises(PermissionError):
            hug.call(first, "2")
        self.assertEqual(events, ["checked"])

    def test_partial_bound_methods_providers_and_registration(self):
        from functools import partial

        class Account:
            async def reserve(self, amount: int, *, fee: int = 1):
                return amount + fee

        reserve = partial(Account().reserve, "3", fee="2")
        self.assertEqual(asyncio.run(hug.call(reserve)), 5)

        app = hug.Group()

        @app.get("/read", provide={"_db": lambda: 1})
        def read(value: int, *, _db):
            self.fail("provider must be resolved by the route")

        action = partial(read, "1")
        with self.assertRaisesRegex(PermissionError, "providers"):
            hug.call(action, _db=3)
        with self.assertRaisesRegex(TypeError, "before.*partial"):
            hug.local()(action)
        action.__name__ = "other"
        with self.assertRaisesRegex(TypeError, "partial"):
            app.get("/other")(action)

        class Override(partial):
            def __call__(self):
                raise AssertionError

        with self.assertRaisesRegex(TypeError, "plain functools.partial"):
            hug.call(Override(read))

    def test_local_open_hints_preserve_values_inside_concrete_types(self):
        from collections.abc import Awaitable, Callable, Iterable, Sequence
        from typing import LiteralString, Protocol, Self, TypeVar

        class User:
            pass

        class Subscriber(Protocol):
            def notify(self) -> None: ...

        T = TypeVar("T")

        def register(*models: type[User], **meta: Annotated[object, "doc"]):
            return models, meta

        def dispatch(*callbacks: Callable[[str], str] | None, **payload: T | None):
            return callbacks, payload

        def relay(*values: Annotated[int | str, "id"], **sources: Sequence[int]):
            return values, sources

        def nested(models: list[type[User]], *, handler: Subscriber, target: type):
            return models, handler, target

        user = User()
        self.assertEqual(hug.call(register, User, key=User), ((User,), {"key": User}))
        self.assertEqual(
            hug.call(dispatch, str.upper, None, user=user),
            ((str.upper, None), {"user": user}),
        )
        self.assertEqual(hug.call(relay, "01", 3, ids=(2,)), (("01", 3), {"ids": (2,)}))
        self.assertEqual(
            hug.call(nested, [User], handler=user, target=User), ([User], user, User)
        )
        for annotation in (
            Self,
            LiteralString,
            Iterable[str],
            Awaitable[int],
            Subscriber,
            type,
        ):

            def forward(*values: annotation):
                return values

            self.assertEqual(hug.call(forward, User), (User,))

        def limits(*values: Annotated[int, hug.Range(ge=1)] | None):
            return values

        self.assertEqual(hug.call(limits, "1", None), (1, None))
        self.assertIn(1, hug.call(limits, "1", "0")["errors"]["values"])

    @unittest.skipIf(sys.version_info < (3, 12), "type statements require Python 3.12")
    def test_local_type_aliases(self):
        from typing import Any, TypeAliasType

        Id = TypeAliasType("Id", int | str)
        Payload = TypeAliasType("Payload", Any)
        Positive = TypeAliasType("Positive", Annotated[int, hug.Range(ge=1)])

        def send(*ids: Id, count: Positive, **meta: Payload):
            return ids, count, meta

        self.assertEqual(
            hug.call(send, "02", count="1", kind=str), (("02",), 1, {"kind": str})
        )
        self.assertIn("count", hug.call(send, count="0")["errors"])

    def test_hooks(self):
        events = []

        class Resource:
            def cleanup(self, exception):
                events.append(type(exception).__name__)

        @hug.directive()
        def resource(api_version):
            events.append(api_version)
            return Resource()

        @hug.local(
            version=4,
            transform=lambda x: x * 2,
            on_invalid=False,
            output=str,
            output_invalid=lambda x: list(x["errors"]),
            map_params={"n": "value"},
        )
        def result(value: int, db: resource):
            if value < 0:
                raise RuntimeError
            return value

        self.assertEqual(result(n="3"), "6")
        self.assertEqual(result("bad"), ["n"])
        with self.assertRaisesRegex(ValueError, "alias"):
            hug.local(map_params={"db": "value"})(result.raw)
        with self.assertRaises(RuntimeError):
            result("-1")
        self.assertEqual(events, [4, "NoneType", 4, "NoneType", 4, "RuntimeError"])

        @hug.local(requires=lambda: {"denied": True})
        def forbidden():
            self.fail()

        self.assertEqual(forbidden(), {"denied": True})

    def test_async_method(self):
        class Account:
            @hug.local()
            async def add(self, value: int, /, *, extra: int = 1):
                return value + extra

        account = Account()
        self.assertTrue(inspect.iscoroutinefunction(account.add))
        self.assertEqual(asyncio.run(hug.call(account.add, "3", extra="4")), 7)

    def test_local_guarantee_uses_converted_arguments(self):
        seen = []

        def matches(result, first, second, *, extra):
            seen.append((first, second, extra))
            return result == first + second + extra

        @hug.ensure(matches)
        @hug.local(map_params={"value": "second"})
        def add(first: int, /, second: int = 2, *, extra: int = 1) -> int:
            return first + second + extra

        self.assertEqual(add("1", "4", extra="3"), 8)
        self.assertEqual(hug.call(add, "1", value="5"), 7)
        self.assertEqual(add("1"), 4)
        self.assertEqual(seen, [(1, 4, 3), (1, 5, 1), (1, 2, 1)])

    def test_bound_method_contracts_across_interfaces(self):
        events = []

        def positive(amount):
            events.append(("check", amount))
            return amount > 0

        def matches(result, amount):
            events.append(("ensure", result))
            return result == amount

        class Ledger:
            @hug.require(positive, field="amount", message="Must be positive.")
            @hug.ensure(matches)
            def post(self, amount: int = 3) -> int:
                events.append(("post", amount))
                return 8 if amount == 7 else amount

        ledger = Ledger()
        post = ledger.post
        self.assertEqual(post("-1"), "-1")
        self.assertEqual(events.pop(), ("post", "-1"))
        expected = [
            ("check", -1),
            ("check", 7),
            ("post", 7),
            ("ensure", 8),
            ("check", 2),
            ("post", 2),
            ("ensure", 2),
        ]
        with self.assertRaises(hug.InputError):
            hug.call(post, "-1")
        with self.assertRaisesRegex(ValueError, "Result withheld"):
            hug.call(post, "7")
        self.assertEqual(hug.call(post, amount="2"), 2)
        self.assertEqual(events, expected)
        events.clear()

        app = hug.Group()
        app.cli("post")(app.get("/post")(post))
        with hug.TestClient(app) as client:
            denied = client.get("/post?amount=-1")
            self.assertEqual(denied.status_code, 400)
            self.assertEqual(denied.json()["errors"][0]["field"], "amount")
            failed = client.get("/post?amount=7")
            self.assertEqual(failed.status_code, 500)
            self.assertNotIn(b"8", failed.content)
            self.assertEqual(client.get("/post?amount=2").json(), 2)
        self.assertEqual(events, expected)
        events.clear()

        runner = hug.CliRunner(app)
        for value, status in (("-1", 2), ("7", 1), ("2", 0)):
            result = runner.invoke(["post", "--amount", value])
            self.assertEqual(result.exit_code, status)
            self.assertEqual(result.stdout.strip(), "" if status else "2")
        self.assertEqual(events, expected)

    def test_async_bound_class_method_contracts(self):
        calls = []

        class Account:
            @classmethod
            @hug.ensure(lambda result, amount: result == amount)
            @hug.require(
                lambda amount: amount > 0, field="amount", message="Positive only."
            )
            async def credit(cls, amount: int) -> int:
                calls.append((cls, amount))
                return min(amount, 5)

        with self.assertRaises(hug.InputError):
            asyncio.run(hug.call(Account.credit, "-1"))
        with self.assertRaisesRegex(ValueError, "Result withheld"):
            asyncio.run(hug.call(Account.credit, "6"))
        self.assertEqual(asyncio.run(hug.call(Account.credit, "4")), 4)
        self.assertEqual(calls, [(Account, 6), (Account, 4)])

    def test_codecs(self):
        @hug.local()
        def sample(
            d: Decimal,
            when: date,
            path: Path,
            nums: list[int],
            n: Annotated[int, hug.Range(ge=0)],
        ):
            return d, when, path, nums, n

        self.assertEqual(
            sample("1.2", "2000-01-02", "a", ["2"], "0"),
            (Decimal("1.2"), date(2000, 1, 2), Path("a"), [2], 0),
        )
        self.assertIn("n", sample("1.2", "2000-01-02", "a", ["2"], "-1")["errors"])
        t = hug.types
        self.assertEqual(t.InlineDictionary[str, int]()("a:1|b:2"), {"a": 1, "b": 2})
        self.assertEqual(t.DelimitedList[int]()("2,3"), [2, 3])
        self.assertFalse(t.smart_boolean("false"))
        self.assertEqual(t.Chain(t.Mapping({"a": "2"}), t.InRange(0, 3))("a"), 2)
        self.assertIsNone(t.Nullable(int)(None))
        with self.assertRaises(ValueError):
            t.in_range(0, 2)("2")

    def test_stacking(self):
        for inside in (True, False):
            app = hug.Group()
            calls = []

            @hug.type()
            def plus(value):
                calls.append(value)  # noqa: B023 - exercised within this iteration
                return int(value) + 1

            def echo(value: plus):
                return value

            if inside:
                echo = hug.local()(echo)
            echo = app.cli("echo")(app.get("/echo")(echo))
            if not inside:
                echo = hug.local()(echo)
            alias = echo
            self.assertEqual(alias("2"), 3)
            with hug.TestClient(app) as c:
                self.assertEqual(c.get("/echo", params={"value": "2"}).json(), 3)
            command = hug.CliRunner(app).invoke(["echo", "2"])
            self.assertEqual(command.stdout.strip(), "3", command.stderr)
            self.assertEqual(calls, ["2", "2", "2"])

    def test_local_converter_context(self):
        mod = ModuleType("local_converter_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
events=[]
@hug.context_factory()
def setup(api_version):
    return {"version":api_version}
@hug.delete_context()
def finish(context,errors=None,exception=None):
    events.append((context["version"], bool(errors), type(exception).__name__))
def offset(value, *, context):
    events.append(value)
    if value == "bad":
        raise TypeError("bad quantity")
    return int(value) + context["version"]
def ordinary(context):
    return int(context)
@hug.local(version=2)
def add(x:offset, y:ordinary):
    return x+y
@hug.local(version=3,raise_on_invalid=True)
def strict(x:offset):
    return x
""",
                vars(mod),
            )
            self.assertEqual(mod.add("3", "4"), 9)
            self.assertEqual(
                hug.call(mod.add, "bad", "1"), {"errors": {"x": "bad quantity"}}
            )
            with self.assertRaisesRegex(TypeError, "bad quantity"):
                mod.strict("bad")
            self.assertEqual(
                mod.events,
                [
                    "3",
                    (2, False, "NoneType"),
                    "bad",
                    (2, True, "NoneType"),
                    "bad",
                    (3, False, "TypeError"),
                ],
            )

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_managed_schema_context(self):
        from hug.exceptions import InvalidTypeData

        mod = ModuleType("managed_schema_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import asyncio, hug
from marshmallow import Schema, fields, validates_schema, post_dump, ValidationError
events=[]
@hug.context_factory()
def setup(api_version):
    return {"version":api_version}
@hug.delete_context()
def finish(context,errors=None,exception=None):
    events.append(("finish",context["version"],bool(errors),type(exception).__name__))
class Entry(Schema):
    units=fields.Integer(required=True)
    @validates_schema
    def check(self,data,**kwargs):
        events.append(("check",self.context["version"]))
        assert self.fields["units"].parent is self
        assert self.fields["units"].root is self
class Order(Schema):
    item=fields.Nested(Entry,required=True)
    @post_dump
    def show(self,data,**kwargs):
        if data["item"]["units"] < 0:
            raise ValidationError({"units":["Negative"]})
        data["version"]=self.context["version"]
        return data
schema=Order()
nested=schema.fields["item"].schema
@hug.local(version=2, on_invalid=False)
async def first(order:schema)->schema:
    await asyncio.sleep(0)
    return order
@hug.local(version=3, transform=schema, on_invalid=False)
async def second(order:schema):
    await asyncio.sleep(0)
    return order
@hug.local(version=4,raise_on_invalid=True)
def strict(order:schema):
    return order
@hug.post("/submit",versions=5, inputs={"order": "embedded"})
def submit(order:schema)->int:
    return order["item"]["units"]
""",
                vars(mod),
            )
            row = {"item": {"units": 2}}

            async def run():
                return await asyncio.gather(
                    mod.first(row), hug.call(mod.second, '{"item":{"units":"2"}}')
                )

            self.assertEqual(
                asyncio.run(run()), [dict(row, version=2), dict(row, version=3)]
            )
            self.assertEqual(
                mod.events,
                [
                    ("check", 2),
                    ("check", 3),
                    ("finish", 2, False, "NoneType"),
                    ("finish", 3, False, "NoneType"),
                ],
            )
            bad = {"item": {}}
            issue = {"item": {"units": ["Missing data for required field."]}}
            self.assertEqual(asyncio.run(mod.first(bad)), {"errors": {"order": issue}})
            self.assertEqual(mod.events[-1], ("finish", 2, True, "NoneType"))
            with self.assertRaises(InvalidTypeData) as raised:
                mod.strict(bad)
            self.assertEqual(raised.exception.reasons, issue)
            self.assertEqual(mod.events[-1], ("finish", 4, False, "InvalidTypeData"))
            with hug.TestClient(mod) as client:
                self.assertEqual(
                    client.post("/v5/submit", json={"order": row}).json(), 2
                )
                self.assertEqual(
                    mod.events[-2:], [("check", 5), ("finish", 5, False, "NoneType")]
                )
                self.assertEqual(
                    client.post("/v5/submit", json={"order": bad}).status_code, 400
                )
            with self.assertRaises(InvalidTypeData) as invalid:
                asyncio.run(mod.second({"item": {"units": -1}}))
            self.assertEqual(invalid.exception.reasons, {"units": ["Negative"]})
            self.assertEqual(mod.events[-1], ("finish", 3, False, "InvalidTypeData"))
            self.assertFalse(getattr(mod.schema, "context", None))
            self.assertFalse(getattr(mod.nested, "context", None))

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_lazy_schema_context(self):
        from concurrent.futures import ThreadPoolExecutor

        mod = ModuleType("lazy_schema_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug, threading
from marshmallow import Schema, fields, validates_schema, post_dump
barrier = None
@hug.context_factory()
def create(api_version):
    return {"version":api_version}
class Detail(Schema):
    n = fields.Integer(required=True)
    @validates_schema
    def verify(self,data,**kwargs):
        if barrier:
            barrier.wait(5)
        assert self.context == {"version":data["n"]}
    @post_dump
    def show(self,data,**kwargs):
        assert self.context == {"version":data["n"]}
        return data
shared = Detail()
class Order(Schema):
    item = fields.Nested(lambda:shared)
class Pair(Schema):
    pair = fields.Tuple((fields.Nested(lambda:shared),fields.Integer()))
schema = Order()
@hug.local(version=1)
def one(x:schema)->schema: return x
@hug.local(version=2)
def two(x:schema)->schema: return x
@hug.local(version=3)
def three(x:Pair()): return x["pair"]
@hug.local(version=4)
def wrapped(x:Detail())->hug.types.MarshmallowReturnSchema(shared):
    return dict(x, extra="private")
""",
                vars(mod),
            )
            a, b = ({"item": {"n": n}} for n in (1, 2))
            self.assertEqual(mod.one(a), a)
            self.assertFalse(getattr(mod.shared, "context", None))
            self.assertEqual(mod.two(b), b)
            mod.barrier = threading.Barrier(2)
            with ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(mod.one, a), pool.submit(mod.two, b)]
                self.assertEqual([j.result(10) for j in jobs], [a, b])
            mod.barrier = None
            self.assertEqual(mod.three({"pair": [{"n": 3}, "1"]}), ({"n": 3}, 1))
            self.assertEqual(mod.wrapped({"n": 4}), {"n": 4})
            self.assertFalse(getattr(mod.shared, "context", None))
            self.assertFalse(getattr(mod.schema, "context", None))

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_schema_validator_identity(self):
        mod = ModuleType("schema_validator_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug,threading
from marshmallow import Schema,fields
@hug.context_factory()
def create():
    return {}
missing=object()
class Counter:
    def __init__(self):
        self.lock=threading.Lock()
        self.calls=0
    def __call__(self,value):
        with self.lock:
            self.calls+=1
counter=Counter()
class Entry(Schema):
    n=fields.Integer(validate=counter,required=True)
    other=fields.Integer(load_default=missing)
schema=Entry()
schema.lock=threading.Lock()
@hug.post("/read", inputs={"x": "embedded"})
@hug.local()
def read(x:schema)->bool:
    return x["other"] is missing
@hug.local()
def many(rows:list[schema]):
    return all(row["other"] is missing for row in rows)
""",
                vars(mod),
            )
            self.assertIs(mod.read({"n": 1}), True)
            self.assertIs(mod.many([{"n": 1}] * 100), True)
            with hug.TestClient(mod) as client:
                self.assertIs(client.post("/read", json={"x": {"n": 1}}).json(), True)
            self.assertEqual(mod.counter.calls, 102)

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_schema_context_direction(self):
        from hug._marshmallow import UnsupportedSchema

        mod = ModuleType("direction_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
from marshmallow import Schema,fields
events=[]
@hug.context_factory()
def create(api_version):
    return {"version":api_version}
class Version(fields.Field):
    def _serialize(self,*args,**kwargs):
        return self.root.context["version"]
class Inferred(Schema):
    TYPE_MAPPING={**Schema.TYPE_MAPPING,int:Version}
    class Meta:
        fields=("n",)
class Wrapper(fields.Field):
    def __init__(self):
        super().__init__()
        self.inner=Version()
    def _bind_to_schema(self,name,schema):
        super()._bind_to_schema(name,schema)
        self.inner._bind_to_schema(name,self)
        self.owner=schema
    def _serialize(self,*args,**kwargs):
        assert self.owner is self.parent
        return self.inner._serialize(*args,**kwargs)
class Wrapped(Schema):
    n=Wrapper()
class Container(Schema):
    item=fields.Nested(Wrapped())
@hug.local(version=5)
def container()->Container():return {"item":{"n":3}}
# Marshmallow 4 removed implicitly inferred fields.
inferred=Inferred() if hasattr(fields,"Inferred") else None
wrapped=Wrapped()
def route(version,schema):
    @hug.local(version=version,transform=schema,on_invalid=False)
    def get():
        return {"n":1}
    return get
class Tree(Schema):
    n=fields.Integer(required=True)
    child=fields.Nested(lambda:Tree(),dump_only=True)
tree=Tree()
@hug.post("/read", inputs={"x": "embedded"})
@hug.local()
def read(x:tree)->int:
    return x["n"]
@hug.local()
def write()->tree:
    events.append("side effect")
    return {"n":1}
class Recursive(Schema):
    child=fields.Nested(lambda:Recursive())
@hug.local()
def receive(x:Recursive()):
    events.append("side effect")
""",
                vars(mod),
            )
            for schema in (mod.wrapped, mod.inferred):
                if schema is None:
                    continue
                for version in (1, 2):
                    self.assertEqual(mod.route(version, schema)(), {"n": version})
            if mod.inferred is not None:
                self.assertEqual(mod.inferred.fields["n"]._field_cache, {})
            self.assertEqual(mod.container(), {"item": {"n": 5}})
            self.assertEqual(mod.read({"n": 7}), 7)
            with hug.TestClient(mod) as client:
                self.assertEqual(client.post("/read", json={"x": {"n": 7}}).json(), 7)
            with self.assertRaisesRegex(UnsupportedSchema, "nested levels"):
                mod.write()
            with self.assertRaisesRegex(UnsupportedSchema, "nested levels"):
                mod.receive({})
            self.assertEqual(mod.events, [])

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_schema_field_selection(self):
        mod = ModuleType("selected_fields_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
from marshmallow import Schema, fields, validates, post_load, post_dump
@hug.context_factory()
def context():
    return {"v":1}
class Child(Schema):
    n=fields.Integer()
    extra=fields.String()
shared=Child()
class Parent(Schema):
    child=fields.Nested(Child)
class Middle(Schema):
    selected=fields.List(fields.Nested(Parent,only=("child.n",)),dump_only=True)
    omitted=fields.List(fields.Nested(Parent,exclude=("child.extra",)),dump_only=True)
    mapped=fields.Dict(values=fields.Nested(Parent,only=("child.n",)),dump_only=True)
class Dynamic(Schema):
    middle=fields.Nested(Middle,dump_only=True)
    n=fields.Integer(required=True)
    m=fields.Integer()
    selected=fields.Nested(Parent,only=("child.n",),dump_only=True)
    omitted=fields.Nested(Parent,exclude=("child.extra",),dump_only=True)
    values=fields.List(fields.Nested(lambda:shared),dump_only=True)
    plucked=fields.Pluck(Child,"n",dump_only=True)
    def __init__(self):
        super().__init__()
        self.fields.pop("m")
    @post_load
    def check(self,data,**kwargs):
        assert "m" not in self.fields and "m" in self.load_fields
        for key in ("selected","omitted"):
            child=self.fields[key].schema.fields["child"].schema
            assert set(child.fields)=={"n"}
        middle=self.fields["middle"].schema.fields
        for nested in (middle["selected"].inner,middle["omitted"].inner,middle["mapped"].value_field):
            assert set(nested.schema.fields["child"].schema.fields)=={"n"}
        assert set(self.fields["plucked"].schema.fields)=={"n"}
        inner=self.fields["values"].inner
        assert inner.root is self and inner.schema.context==self.context
        return data
@hug.post("/dynamic", inputs={"x": "embedded"})
@hug.local()
def dynamic(x:Dynamic())->int:return x["n"]
class Sample(Schema):
    nested=fields.Nested(lambda:shared,dump_only=True)
    n=fields.Integer(required=True)
    m=fields.Integer()
    identifier=fields.Integer(dump_only=True)
    internal=fields.Integer(load_only=True)
    @validates("m")
    def validate_m(self,value,**kwargs):
        raise AssertionError
    @validates("identifier")
    def validate_id(self,value,**kwargs):
        raise AssertionError
    @post_load
    def loaded(self, data, **kwargs):
        if "identifier" in self.declared_fields and self.only is None:
            assert self.fields["identifier"].parent is self
            assert self.fields["nested"].schema.context["v"]==1
        return data
    @post_dump
    def dumped(self,data,**kwargs):
        assert self.fields["internal"].parent is self
        return data
class Envelope(Schema):
    item=fields.Nested(Sample,only=("n",))
@hug.post("/only", inputs={"x": "embedded"})
@hug.local()
def only(x:Sample(only=("n",)))->int:return x["n"]
@hug.post("/excluded", inputs={"x": "embedded"})
@hug.local()
def excluded(x:Sample(exclude=("m",)))->int:return x["n"]
@hug.post("/nested", inputs={"x": "embedded"})
@hug.local()
def nested(x:Envelope())->int:return x["item"]["n"]
@hug.local()
def dumped()->Sample():return {"n":2,"internal":1}
""",
                vars(mod),
            )
            self.assertEqual(mod.dumped(), {"n": 2})
            self.addCleanup(
                lambda: self.assertFalse(getattr(mod.shared, "context", None))
            )
            with hug.TestClient(mod) as client:
                for name in ("only", "excluded", "nested", "dynamic"):
                    with self.subTest(name=name):
                        value = {"n": 2}
                        if name == "nested":
                            value = {"item": value}
                        self.assertEqual(getattr(mod, name)(value), 2)
                        self.assertEqual(
                            client.post("/" + name, json={"x": value}).json(), 2
                        )

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_deferred_schema_ancestors(self):
        from marshmallow import Schema, fields, post_load

        check = self.assertIsInstance
        columns = Schema.from_dict(
            {f"row{i}": fields.List(fields.List(fields.Integer())) for i in range(20)}
        )

        class Entry(Schema):
            n = fields.Integer()
            metadata = fields.Nested(columns, dump_only=True)

        class Envelope(Schema):
            entry = fields.Nested(Entry)

        class Document(Schema):
            envelope = fields.Nested(Envelope)

            @post_load
            def inspect_columns(self, data, **kwargs):
                entry = self.fields["envelope"].schema.fields["entry"].schema
                schema = entry.fields["metadata"].schema
                for field in schema.fields.values():
                    check(field.inner.inner, fields.Integer)
                return data

        @hug.local(raise_on_invalid=True)
        def read(x: Document()):
            return x["envelope"]["entry"]["n"]

        for i in range(100):
            self.assertEqual(read({"envelope": {"entry": {"n": i}}}), i)

    def test_local_policy(self):
        app = hug.Group()

        @hug.local()
        @app.get(
            "/who", requires=hug.auth.bearer(lambda v: "user" if v == "demo" else None)
        )
        def who(actor: hug.directives.user):
            return actor

        with self.assertRaises(PermissionError):
            who("forged")
        with hug.use.Local(app) as client:
            self.assertEqual(client.get("/who").status_code, 403)
            self.assertEqual(client.get("/who", actor="forged").status_code, 400)
            self.assertEqual(
                client.get("/who", headers={"Authorization": "Bearer demo"}).data,
                "user",
            )

    def test_auth_schemes(self):
        app = hug.Group()

        @app.get("/basic", requires=hug.auth.basic(hug.auth.verify("a", "b")))
        def basic(user: hug.directives.user):
            return user

        @app.get(
            "/key",
            requires=hug.auth.api_key(lambda key: "ok" if key == "demo" else None),
        )
        def key(user: hug.directives.user):
            return user

        with hug.TestClient(app) as c:
            self.assertEqual(
                c.get("/basic", headers={"Authorization": "Basic YTpi"}).json(), "a"
            )
            self.assertEqual(
                c.get("/basic", headers={"Authorization": "Basic %%%"}).status_code, 403
            )
            self.assertEqual(c.get("/key", headers={"X-Api-Key": "demo"}).json(), "ok")
            self.assertEqual(
                c.get("/key", headers={"Authorization": "demo"}).status_code, 400
            )
            self.assertEqual(
                c.get("/key", headers=[("X-Api-Key", "demo")] * 2).status_code, 400
            )

    def test_http_codec(self):
        app = hug.Group()

        @app.get("/id")
        def identifier(value: UUID) -> UUID:
            return value

        @app.get("/money")
        def money(value: Decimal) -> Decimal:
            return value

        @app.post("/total")
        @app.get("/total")
        def total(values: list[int]) -> int:
            return sum(values)

        with hug.TestClient(app) as client:
            value = str(UUID(int=1))
            self.assertEqual(client.get("/id", params={"value": value}).json(), value)
            self.assertEqual(client.get("/money?value=1.20").json(), "1.20")
            self.assertEqual(client.get("/money?value=NaN").status_code, 400)
            self.assertEqual(client.get("/total?values=1&values=2").json(), 3)
            self.assertEqual(client.post("/total", json={"values": [1, 2]}).json(), 3)
            for values in ([True], ["2"], [1.1], [0] * 129):
                self.assertEqual(
                    client.post("/total", json={"values": values}).status_code, 400
                )
            schema = hug.openapi(app)["paths"]["/total"]["post"]["requestBody"][
                "content"
            ]["application/json"]["schema"]
            self.assertEqual(schema["properties"]["values"]["items"]["type"], "integer")

    @unittest.skipUnless(
        importlib.util.find_spec("marshmallow"), "optional Marshmallow"
    )
    def test_schema_plan(self):
        from marshmallow import Schema, fields, post_dump, validate

        from hug._projection import ProjectionError, compile_result

        calls = []

        class Line(Schema):
            name = fields.String(required=True, validate=validate.Length(min=1))
            count = fields.Integer(required=True, validate=validate.Range(min=1))
            internal = fields.String(load_only=True)

        class Batch(Schema):
            items = fields.Nested(Line, many=True, required=True)

            @post_dump
            def extra(self, data, **kwargs):
                calls.append("serialize")
                return dict(data, _private="not public")

        app = hug.Group()

        @app.post("/check", inputs={"batch": ("body", "")})
        def check(batch: Batch()) -> Batch():
            calls.append("handler")
            return batch

        @app.post("/wrapped", inputs={"line": "embedded"})
        def wrapped(
            line: hug.types.MarshmallowInputSchema(Line()),
        ) -> hug.types.MarshmallowReturnSchema(Line()):
            return line

        @app.post("/named", inputs={"batch": "embedded"})
        def named(batch: Batch()) -> Batch():
            return batch

        route = hug.openapi(app)["paths"]["/check"]["post"]
        source = route["requestBody"]["content"]["application/json"]["schema"][
            "properties"
        ]["items"]
        target = route["responses"]["200"]["content"]["application/json"]["schema"][
            "properties"
        ]["items"]
        self.assertEqual(source["items"]["properties"]["count"]["minimum"], 1)
        self.assertEqual(source["items"]["properties"]["name"]["minLength"], 1)
        self.assertEqual(target["maxItems"], 128)
        self.assertNotIn("internal", target["items"]["properties"])
        self.assertEqual(calls, [])
        with hug.TestClient(app) as client:
            row = {"name": "a", "count": 1}
            self.assertEqual(
                client.post(
                    "/wrapped", json={"line": dict(row, internal="private")}
                ).json(),
                row,
            )
            self.assertEqual(
                client.post("/wrapped", json={"line": dict(row, count=0)}).status_code,
                400,
            )
            reply = client.post(
                "/check", json={"items": [dict(row, internal="hidden")]}
            )
            self.assertEqual(reply.json(), {"items": [row]})
            for items in (
                [row] * 129,
                [dict(row, count=0)],
                [dict(row, count=True)],
                [dict(row, count="2")],
                [dict(row, _private="bad")],
                [dict(row, name="")],
            ):
                failure = client.post("/check", json={"items": items})
                self.assertEqual(failure.status_code, 400)
                self.assertNotIn("_private", failure.text)
            self.assertEqual(
                client.post("/named", json={"batch": {"items": [row]}}).json(),
                {"items": [row]},
            )
            self.assertEqual(
                client.post(
                    "/named", json={"batch": {"items": [dict(row, count=-1)]}}
                ).status_code,
                400,
            )
        self.assertEqual(calls, ["handler", "serialize", "serialize"])

        from collections import OrderedDict

        from hug._marshmallow import UnsupportedSchema, plan

        class Ordered(Line):
            dict_class = OrderedDict

        self.assertEqual(compile_result(Ordered())(OrderedDict(row)), row)
        if importlib.util.find_spec("sqlalchemy"):
            from sqlalchemy.orm.collections import InstrumentedList

            self.assertEqual(
                compile_result(Batch())({"items": InstrumentedList([row])}),
                {"items": [row]},
            )
        for field in (fields.Integer, fields.Float):

            class StringNumber(Schema):
                total = field(as_string=True)

            with self.assertRaisesRegex(UnsupportedSchema, "total.*as_string"):
                compile_result(StringNumber())

        class Infinite(Schema):
            total = fields.Float(validate=validate.Range(max=float("inf")))

        with self.assertRaisesRegex(UnsupportedSchema, "total.*finite"):
            plan(Infinite(), output=False)
        with self.assertRaisesRegex(UnsupportedSchema, "partial"):
            plan(Line(partial=True), output=False)

        listing = hug.Group()

        @listing.get("/lines")
        def lines() -> list[Line()]:
            return [row]

        target = hug.openapi(listing)["paths"]["/lines"]["get"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]
        self.assertIn("count", target["items"]["properties"])

        class Accessor:
            @property
            def name(self):
                calls.append("getter")
                return "hidden"

        with self.assertRaises(ProjectionError):
            compile_result(Line())(Accessor())
        self.assertNotIn("getter", calls)

        class Secret(Schema):
            password = fields.String(required=True)

        rejected = hug.Group(docs=False)

        @rejected.post("/secret")
        def secret(data: Secret()):
            calls.append("secret")

        with (
            self.assertRaisesRegex(ValueError, "nonsensitive"),
            hug.TestClient(rejected),
        ):
            self.fail()
        with (
            self.assertWarnsRegex(RuntimeWarning, "nonsensitive"),
            hug.TestClient(rejected, legacy_http=True) as c,
        ):
            self.assertEqual(c.post("/secret", json={}).status_code, 501)
        self.assertNotIn("secret", calls)

    def test_legacy_refusal(self):
        app = hug.Group(docs=False)
        invoked = []

        @app.get("/ok")
        def ok():
            return "ok"

        @app.post("/login")
        def login(password: str):
            invoked.append(password)

        with self.assertRaisesRegex(ValueError, "secret"), hug.TestClient(app):
            self.fail("secret fields should never enter the public plan")
        with (
            self.assertWarnsRegex(RuntimeWarning, "POST /login unavailable"),
            hug.TestClient(app, legacy_http=True) as client,
        ):
            self.assertIn("verifier", client.legacy_issues["POST", "/login"])
            self.assertEqual(client.get("/ok").json(), "ok")
            response = client.post("/login", json={"password": "sensitive"})
            self.assertEqual(response.status_code, 501)
            self.assertNotIn("sensitive", response.text)
            self.assertGreaterEqual(client.post("/log%69n", json={}).status_code, 400)
        self.assertFalse(invoked)

    def test_reserved_route_challenges(self):
        from functools import wraps

        events = []
        app = hug.Group(docs=False)

        def verifier(*credentials):
            events.append("verify")
            return True

        def policy(request):
            events.append("policy")
            return False

        basic = hug.auth.basic(verifier)

        @wraps(basic)
        def wrapped(request):
            events.append("wrapper")
            return False

        @app.post("/basic", requires=basic)
        @hug.local()
        def basic_login(password: str):
            events.append("basic")

        @app.post("/mixed", requires=(policy, basic))
        def mixed(password: str):
            events.append("mixed")

        @app.post("/wrapped", requires=wrapped)
        def custom(password: str):
            events.append("custom")

        @app.get("/key", requires=hug.auth.api_key(verifier))
        def key_login(password: str):
            events.append("key")

        @app.post("/token", requires=hug.auth.token(verifier))
        def token_login(password: str):
            events.append("token")

        with (
            self.assertWarns(RuntimeWarning),
            hug.TestClient(app, legacy_http=True) as client,
        ):
            for path, headers, status in [
                ("/basic", {}, 401),
                ("/basic", {"User-Agent": "demo\ttest"}, 401),
                ("/basic", {"Authorization": "a\tb"}, 401),
                ("/basic", {"Host": "elsewhere"}, 403),
                ("/basic", {"Origin": "http://elsewhere"}, 403),
                ("/basic", {"X A": "invalid"}, 400),
                ("/basic", {"X-A": "invalid\nvalue"}, 400),
                ("/basic?password=private", {"authorization": "Basic !!!"}, 401),
                ("/basic", {"authorization": "Basic YTpi"}, 501),
                ("/basic", [("authorization", "a"), ("Authorization", "b")], 400),
                ("/basic", {"Authorization": "Basic " + "x" * 16384}, 400),
                ("/mixed", {}, 501),
                ("/wrapped", {}, 501),
                ("/token", {}, 401),
                ("/token", {"Authorization": "opaque"}, 501),
            ]:
                with self.subTest(path=path, status=status):
                    response = client.post(path, headers=headers, content=b"private")
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(
                        "www-authenticate" in response.headers, status == 401
                    )
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertNotIn("private", response.text)
            self.assertEqual(client.get("/key").status_code, 401)
            self.assertEqual(
                client.get("/key", headers={"X-Api-Key": "demo"}).status_code, 501
            )
            self.assertEqual(
                client.get("/key", headers={"Authorization": "demo"}).status_code, 400
            )
        self.assertFalse(events)

    def test_reserved_and_live_challenges(self):
        module = ModuleType("reserved_cors")
        with fixture_modules(module):
            exec(  # noqa: S102 - isolated registration fixture
                """import hug
events=[]
api=hug.API(__name__)
api.add_middleware(hug.middleware.CORSMiddleware(api,allow_origins="https://ok.example"))
@hug.request_middleware()
def observe(request,response):
    events.append(request.path)

def verify(*args):
    events.append("verify")
    return True

def register(scheme):
    check = scheme(verify)
    @hug.get("/reserved/" + scheme.__name__,requires=check)
    def reserved(password:str):
        events.append("reserved")
    @hug.get("/live/" + scheme.__name__,requires=check)
    def live():
        events.append("live")
for scheme in (hug.auth.basic,hug.auth.bearer,hug.auth.token,hug.auth.api_key):
    register(scheme)
""",
                vars(module),
            )
            with (
                self.assertWarns(RuntimeWarning),
                hug.TestClient(module, legacy_http=True) as client,
            ):
                for scheme in ("basic", "bearer", "token", "api_key"):
                    headers = {
                        "Origin": "https://ok.example",
                        "User-Agent": "test\tclient",
                    }
                    live = client.get("/live/" + scheme, headers=headers)
                    reserved = client.get("/reserved/" + scheme, headers=headers)
                    self.assertEqual(
                        (live.status_code, reserved.status_code), (401, 401)
                    )
                    self.assertEqual(reserved.json(), live.json())
                    for key in (
                        "www-authenticate",
                        "access-control-allow-origin",
                        "vary",
                    ):
                        self.assertIn(key, live.headers)
                        self.assertEqual(reserved.headers[key], live.headers[key])
                self.assertEqual(
                    module.events,
                    [
                        "/live/" + name
                        for name in ("basic", "bearer", "token", "api_key")
                    ],
                )

    def test_options_without_origin_keeps_its_own_route(self):
        module = ModuleType("custom_options")
        with fixture_modules(module):
            exec(  # noqa: S102 - isolated registration fixture
                """import hug
events=[]
@hug.post("/x")
def reserved(password:str):
    events.append("reserved")
@hug.options("/x")
def options()->str:
    events.append("options")
    return "custom"
""",
                vars(module),
            )
            headers = {"Access-Control-Request-Method": "POST"}
            with (
                self.assertWarns(RuntimeWarning),
                hug.TestClient(module, legacy_http=True) as client,
            ):
                for fields in ({}, headers):
                    response = client.request("OPTIONS", "/x", headers=fields)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), "custom")
                denied = client.request(
                    "OPTIONS",
                    "/x",
                    headers=headers | {"Origin": "https://foreign.example"},
                )
                self.assertEqual(denied.status_code, 403)
                self.assertEqual(module.events, ["options", "options"])

    def test_cors_subclass_without_constructor_defaults_to_no_credentials(self):
        class LegacyCors(hug.middleware.CORSMiddleware):
            def __init__(self):
                self.origins = {"https://ok.example"}
                self.max_age = 30

        module = ModuleType("legacy_cors_subclass")
        with fixture_modules(module):
            hug.API(module.__name__).add_middleware(LegacyCors())
            exec(  # noqa: S102 - isolated registration fixture
                """import hug
@hug.get("/item")
def item()->int:
    return 1
""",
                vars(module),
            )
            with hug.TestClient(module) as client:
                origin = "https://ok.example"
                response = client.get("/item", headers={"Origin": origin})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["access-control-allow-origin"], origin)
            self.assertNotIn("access-control-allow-credentials", response.headers)

    def test_cors_preflight_selection(self):
        module = ModuleType("cors_selection")
        with fixture_modules(module):
            exec(  # noqa: S102 - isolated registration fixture
                """import hug
events=[]
api=hug.API(__name__)
api.http.add_middleware(hug.middleware.CORSMiddleware(api,allow_origins="https://ok.example",allow_credentials=True,max_age=30))
class Other(hug.middleware.CORSMiddleware):
    def process_response(self,request,response):
        events.append("other")
        super().process_response(request,response)
api.http.add_middleware(Other(api,allow_origins="https://other.example"))
@hug.request_middleware()
def observe(request,response):
    events.append(request.method)
@hug.get("/reserved",versions=2,requires=hug.auth.bearer(lambda key: events.append("verify")))
def reserved(password:str):
    events.append("reserved")
@hug.get("/items/{sku}",versions=2)
def item(sku:int)->int:
    events.append(sku)
    return sku
@hug.post("/items/edit",versions=2)
def edit():
    events.append("edit")
""",
                vars(module),
            )
            cors = hug.middleware.CORSMiddleware
            with self.assertRaisesRegex(ValueError, "only one"):
                module.api.add_middleware(
                    cors(
                        module.api,
                        allow_origins=["https://ok.example", "https://new.example"],
                    )
                )
            for origin in ("*", "null", ""):
                with self.assertRaises(ValueError):
                    cors(module.api, allow_origins=origin, allow_credentials=True)
            with self.assertRaises(TypeError):
                cors(
                    module.api, allow_origins="https://ok.example", allow_credentials=1
                )
            headers = {
                "Origin": "https://ok.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            }
            with (
                self.assertWarns(RuntimeWarning),
                hug.TestClient(module, legacy_http=True) as client,
            ):
                for target in ("/v2/reserved", "/reserved?api_version=2"):
                    allowed = client.request("OPTIONS", target, headers=headers)
                    self.assertEqual(allowed.status_code, 200)
                    self.assertEqual(allowed.headers["allow"], "GET, OPTIONS")
                    self.assertEqual(
                        allowed.headers["access-control-allow-credentials"], "true"
                    )
                    self.assertEqual(allowed.headers["access-control-max-age"], "30")
                    self.assertEqual(
                        allowed.headers["access-control-allow-headers"],
                        "authorization, content-type",
                    )
                    for change in (
                        {"Origin": "https://other.example"},
                        {"Origin": "https://foreign.example"},
                        {"Host": "wrong"},
                        {"Access-Control-Request-Headers": "x-extra"},
                    ):
                        denied = client.request(
                            "OPTIONS", target, headers=headers | change
                        )
                        self.assertEqual(denied.status_code, 403)
                        self.assertNotIn("access-control-allow-origin", denied.headers)
                    self.assertEqual(
                        client.request(
                            "OPTIONS", target, headers=headers, content=b"x"
                        ).status_code,
                        403,
                    )
                    self.assertEqual(
                        client.request(
                            "OPTIONS",
                            target,
                            headers=[
                                *headers.items(),
                                ("access-control-request-method", "POST"),
                            ],
                        ).status_code,
                        400,
                    )
                    challenge = client.get(
                        target, headers={"Origin": headers["Origin"]}
                    )
                    self.assertEqual(challenge.status_code, 401)
                    self.assertNotIn("access-control-max-age", challenge.headers)
                    self.assertEqual(
                        challenge.headers["access-control-allow-credentials"], "true"
                    )
                self.assertEqual(module.events, [])
                for target, verb, status in [
                    ("/v2/items/1", "GET", 200),
                    ("/items/1?api_version=2", "GET", 200),
                    ("/v2/items/1", "POST", 403),
                    ("/v2/items/edit", "GET", 403),
                    ("/v2/items/edit", "POST", 200),
                    ("/v2/items/", "GET", 403),
                    ("/v2/items/1/2", "GET", 403),
                ]:
                    result = client.request(
                        "OPTIONS",
                        target,
                        headers=headers | {"Access-Control-Request-Method": verb},
                    )
                    self.assertEqual(result.status_code, status, (target, verb))
                self.assertTrue(set(module.events) <= {"OPTIONS", "other"})
                self.assertEqual(
                    client.get(
                        "/v2/items/1", headers={"Origin": headers["Origin"]}
                    ).json(),
                    1,
                )
                self.assertEqual(module.events.count(1), 1)

    def test_legacy_context_and_challenges(self):
        api = ModuleType("mounted_legacy_api")
        parent = ModuleType("mounted_legacy_parent")
        with fixture_modules(api, parent):
            exec(  # noqa: S102 - test module
                """import hug
events=[]
def verify(*credentials, context):
    user,password=credentials
    events.append(("check",context["id"]))
    if password=="error":
        raise TypeError("internal")
    if password=="b":
        return user
@hug.head("/restricted",requires=hug.auth.basic(verify))
def protected_head():
    return "ok"
@hug.get("/restricted",requires=hug.auth.basic(verify))
def restricted(user:hug.directives.user):
    events.append(("run",user))
    return user
@hug.get("/denied",requires=hug.auth.basic(verify))
def denied():
    raise PermissionError
""",
                vars(api),
            )
            exec(  # noqa: S102 - test module
                """import hug
import mounted_legacy_api as child
@hug.context_factory()
def start():
    return {"id":"ctx"}
@hug.delete_context()
def stop(context,exception):
    child.events.append(("end",exception is None))
@hug.extend_api()
def apis():
    return [child]
""",
                vars(parent),
            )
            top = ModuleType("outer_mount")
            exec(  # noqa: S102 - test module
                """import hug
import mounted_legacy_parent as middle
@hug.extend_api()
def apis():
    return [middle]
""",
                vars(top),
            )
            with hug.test.Client(top) as c:
                self.assertEqual(
                    c.get("/restricted", headers={"Authorization": "Basic YTpi"}).data,
                    "a",
                )
                self.assertIn(("check", "ctx"), api.events)
                api.events.clear()
                with hug.TestClient(top, legacy_http=True) as raw:
                    denied = raw.request("HEAD", "/restricted")
                    self.assertEqual((denied.status_code, denied.content), (401, b""))
                api.events.clear()
            with hug.test.Client(parent) as c:
                self.assertEqual(c.get("/restricted").status_code, 401)
                self.assertEqual(api.events, [("end", False)])
                success = c.get("/restricted", headers={"Authorization": "Basic YTpi"})
                self.assertEqual(success.data, "a")
                self.assertEqual(success.headers_dict["www-authenticate"], "")
                self.assertEqual(
                    api.events[1:], [("check", "ctx"), ("run", "a"), ("end", True)]
                )
                api.events.clear()
                denial = c.get("/denied", headers={"Authorization": "Basic YTpi"})
                self.assertEqual(denial.status_code, 403)
                self.assertNotIn("www-authenticate", denial.headers_dict)
                self.assertEqual(api.events, [("check", "ctx"), ("end", False)])
                api.events.clear()
                failure = c.get(
                    "/restricted", headers={"Authorization": "Basic YTplcnJvcg=="}
                )
                self.assertEqual(failure.status_code, 500)
                self.assertEqual(api.events, [("check", "ctx"), ("end", False)])
                self.assertNotIn("internal", str(failure.data))

    def test_legacy_requirement_before_field_errors(self):
        mod = ModuleType("auth_before_fields")
        with fixture_modules(mod):
            exec(  # noqa: S102 - explicit lifecycle fixture
                """import hug
events=[]
@hug.context_factory()
def begin(api_version):
    events.append(("begin",api_version))
    return {"id":api_version}

@hug.delete_context()
def finish(context, exception=None, errors=None):
    events.append(("close",context["id"],isinstance(exception,PermissionError),sorted(errors or {})))

def verify(key,context):
    events.append(("verify", context["id"]))
    if key == "error":
        raise RuntimeError("private failure")
    return "buyer" if key == "ok" else None

def allow(request,context):
    events.append(("require",context["id"]))
    return request.get_header("X-Blocked") is None

def provide(request):
    events.append("provider")
    return 1

@hug.get(("/order", "/order/{count}"), versions=range(1,3), requires=hug.auth.api_key(verify))
def order(count:int,user:hug.directives.user)->str:
    events.append(("run",count))
    return user

@hug.post("/reserve",versions=1,requires=allow,provide={"_db":provide})
def reserve(count:int,*,_db)->int:
    events.append(("run",count))
    return count + _db
""",
                vars(mod),
            )
            with hug.test.Client(mod) as client:
                self.assertEqual(mod.events, [])
                for path in ("/v2/order", "/v2/order?count=bad", "/v2/order/bad"):
                    with self.subTest(path=path):
                        mod.events.clear()
                        denial = client.get(path)
                        self.assertEqual(denial.status_code, 401)
                        self.assertNotIn("count", str(denial.data))
                        self.assertIn("www-authenticate", denial.headers_dict)
                        self.assertEqual(
                            mod.events, [("begin", 2), ("close", 2, True, [])]
                        )
                        mod.events.clear()
                        invalid = client.get(path, headers={"X-Api-Key": "ok"})
                        self.assertEqual(invalid.status_code, 400)
                        self.assertIn("count", invalid.data["errors"])
                        self.assertEqual(
                            mod.events,
                            [
                                ("begin", 2),
                                ("verify", 2),
                                ("close", 2, False, ["count"]),
                            ],
                        )
                for key, status in (("bad", 401), ("error", 500)):
                    mod.events.clear()
                    denied = client.get("/v1/order", headers={"X-Api-Key": key})
                    self.assertEqual(denied.status_code, status)
                    self.assertNotIn("private", str(denied.data))
                    self.assertEqual(
                        mod.events,
                        [("begin", 1), ("verify", 1), ("close", 1, status == 401, [])],
                    )
                mod.events.clear()
                self.assertEqual(
                    client.get("/v1/order/2", headers={"X-Api-Key": "ok"}).data, "buyer"
                )
                self.assertEqual(
                    mod.events,
                    [("begin", 1), ("verify", 1), ("run", 2), ("close", 1, False, [])],
                )
                mod.events.clear()
                self.assertEqual(
                    client.post(
                        "/v1/reserve", {}, headers={"X-Blocked": "1"}
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    mod.events, [("begin", 1), ("require", 1), ("close", 1, True, [])]
                )
                mod.events.clear()
                self.assertEqual(client.post("/v1/reserve", {}).status_code, 400)
                self.assertEqual(
                    mod.events,
                    [("begin", 1), ("require", 1), ("close", 1, False, ["count"])],
                )
                mod.events.clear()
                self.assertEqual(client.post("/v1/reserve", {"count": 2}).data, 3)
                self.assertEqual(
                    mod.events,
                    [
                        ("begin", 1),
                        ("require", 1),
                        "provider",
                        ("run", 2),
                        ("close", 1, False, []),
                    ],
                )
            mod.events.clear()
            with hug.TestClient(mod) as regular:
                self.assertEqual(regular.get("/v2/order").status_code, 400)
            self.assertFalse(mod.events)

    def test_legacy_invalid_admission(self):
        from concurrent.futures import ThreadPoolExecutor

        app = hug.Group()
        release = threading.Event()
        entered = threading.Semaphore(0)
        finished = threading.Semaphore(0)
        seen = []

        def require(request):
            seen.append(request.path)
            entered.release()
            try:
                if not release.wait(10):
                    raise RuntimeError("test stalled")
            finally:
                finished.release()

        @app.get("/slow", requires=require, timeout_ms=500)
        def slow(n: int):
            raise AssertionError("invalid handler")

        @app.get("/blocked", requires=require)
        def blocked(n: int):
            raise AssertionError("invalid handler")

        with (
            hug.TestClient(app, legacy_http=True) as client,
            ThreadPoolExecutor(max_workers=16) as pool,
        ):
            try:
                task = pool.submit(client.get, "/slow")
                self.assertTrue(entered.acquire(timeout=5))
                timeout = task.result(timeout=5)
                self.assertEqual(timeout.status_code, 504)
                self.assertIn("outcome is unknown", timeout.json()["error"])
                # The timed-out check retains its permit until it unwinds.
                jobs = []
                for _ in range(15):
                    jobs.append(pool.submit(client.get, "/blocked"))
                    self.assertTrue(entered.acquire(timeout=5))
                busy = client.get("/blocked")
                self.assertEqual(busy.status_code, 503)
                self.assertIn("did not start", busy.json()["error"])
                self.assertEqual(seen, ["/slow"] + ["/blocked"] * 15)
            finally:
                release.set()
            for task in jobs:
                self.assertEqual(task.result(timeout=5).status_code, 400)
            for _ in range(16):
                self.assertTrue(finished.acquire(timeout=5))
            self.assertEqual(client.get("/blocked").status_code, 400)
            self.assertEqual(len(seen), 17)

    def test_close_during_http_callback(self):
        from concurrent.futures import ThreadPoolExecutor

        def exercise(timeout_ms):
            routes = hug.Group()
            started = threading.Event()
            release = threading.Event()
            events = []

            @routes.lifespan
            def resource():
                events.append("open")
                yield
                events.append("close")

            @routes.get("/job", timeout_ms=timeout_ms)
            def job() -> int:
                started.set()
                release.wait(10)
                events.append("done")
                return 3

            with (
                ThreadPoolExecutor(max_workers=2) as pool,
                hug.TestClient(routes) as client,
            ):
                call = pool.submit(client.get, "/job")
                try:
                    self.assertTrue(started.wait(4))
                    closing = pool.submit(client.close)
                    with self.assertRaises(TimeoutError):
                        closing.result(timeout=0.1)
                    self.assertEqual(events, ["open"])
                finally:
                    release.set()
                self.assertEqual(call.result(timeout=5).json(), 3)
                closing.result(timeout=5)
            self.assertEqual(events, ["open", "done", "close"])

        for timeout_ms in (None, 8000):
            with self.subTest(timeout=timeout_ms):
                exercise(timeout_ms)

    def test_nested_timed_fixture_keeps_cleanup_owner(self):
        outer = hug.Group()
        inner = hug.Group()
        events = []

        @inner.lifespan
        def lifetime():
            events.append("open")
            yield
            events.append("closed")

        @inner.get("/number", timeout_ms=1000)
        def number() -> int:
            return 7

        @outer.get("/call")
        def call() -> int:
            with self.assertRaisesRegex(OSError, "second fixture"):
                hug.test.get(inner, "/number")
            with self.assertRaisesRegex(OSError, "second fixture"):
                client.close()
            return 3

        with hug.TestClient(inner) as client, hug.test.Client(outer) as fixture:
            self.assertEqual(fixture.get("/call").data, 3)
            self.assertEqual(events, ["open"])
            self.assertEqual(client.get("/number").json(), 7)
        self.assertEqual(events, ["open", "closed"])

    def test_legacy_thread_affinity(self):
        app = hug.Group()
        owner = threading.get_ident()

        @app.get("/thread")
        def thread():
            return threading.get_ident() == owner

        @app.get("/timed", timeout_ms=500)
        def timed():
            return threading.get_ident() == owner

        @app.get("/run")
        def run():
            return asyncio.run(asyncio.sleep(0, result=42))

        async def active(client):
            self.assertFalse(client.get("/thread").data)
            self.assertEqual(client.get("/run").data, 42)

        with hug.test.Client(app) as client:
            asyncio.run(active(client))
            self.assertTrue(client.get("/thread").data)
            self.assertFalse(client.get("/timed").data)
        with hug.TestClient(app, legacy_http=True) as client:
            self.assertFalse(client.get("/thread").json())

    def test_legacy_client(self):
        app = hug.Group()
        events = []

        @app.lifespan
        def lifespan():
            events.append("start")
            yield
            events.append("stop")

        @app.get("/hello")
        def hello(request, name: str):
            return [request.path, name]

        @app.post("/echo")
        def echo(body):
            events.append("body")
            return body

        with hug.test.Client(app) as client:
            r = client.get("hello", query_string="name=HUG")
            self.assertEqual(
                (r.status, r.status_code, r.data), ("200 OK", 200, ["/hello", "HUG"])
            )
            self.assertEqual(
                client.get("hello", name="HUG", request="fake").status_code, 400
            )
            value = {"bytes": {"bytes": "plain"}, "items": [1, None]}
            self.assertEqual(client.post("echo", body=value).data, value)
            for raw in [
                b'{"x":1,"x":2}',
                b"[NaN]",
                b"[" * 2000 + b"]" * 2000,
                b" " * 65537,
            ]:
                self.assertEqual(
                    client.post(
                        "echo", body=raw, headers={"Content-Type": "application/json"}
                    ).status_code,
                    400,
                )
            with self.assertRaisesRegex(ValueError, "hosts"):
                client.get("hello", host="example.org")
        self.assertEqual(events, ["start", "body", "stop"])

    def test_legacy_http(self):
        from datetime import datetime

        app = hug.Group()

        @hug.type()
        def private(value):
            raise ValueError(value)

        @app.get("/date")
        def date_value(n: hug.types.number):
            return {"date": datetime(2000, 1, n)}

        @app.get("/private")
        def reject(value: private):
            raise AssertionError

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/date?n=1").status_code, 500)
            response = client.get("/date?n=x")
            self.assertIsInstance(response.json()["errors"], list)
            self.assertEqual(response.headers["Content-Type"], "application/json")
        with hug.TestClient(
            app,
            legacy_http=True,
            negotiation=hug.output_format.Negotiation(
                {"application/json": hug.output_format.json}
            ),
        ) as client:
            self.assertEqual(
                client.get("/date?n=1").headers["Content-Type"],
                "application/json; charset=utf-8",
            )
        self.assertEqual(
            hug.test.get(app, "/date", n=1).data, {"date": "2000-01-01T00:00:00"}
        )
        self.assertEqual(
            hug.test.get(app, "/private", value="internal").data,
            {"errors": {"value": "Invalid value."}},
        )

    def test_bare_and_numbered_routes(self):
        from hug import _worker
        from hug._registry import bindings

        app = hug.Group()
        calls = []

        @app.get("/item", versions=(False, 0, "2"))
        def item(hug_api_version, api_version) -> int:
            self.assertEqual(api_version, hug_api_version)
            calls.append(api_version)
            return -1 if api_version is None else api_version

        @app.get("/{a}/{b}", versions=False)
        def bare_capture(a: str, b: str):
            calls.append("capture")
            return a + b

        @app.get("/v2/literal", versions=False)
        def literal() -> int:
            return 1

        with self.assertRaisesRegex(ValueError, "asgi"):
            _worker._check_transport(app, bindings(app))
        with hug.TestClient(app) as c:
            self.assertEqual(c.get("/item").json(), -1)
            self.assertEqual(c.get("/v0/item").json(), 0)
            self.assertEqual(c.get("/item?api_version=2").json(), 2)
            self.assertEqual(c.get("/item", headers={"X-API-Version": "0"}).json(), 0)
            self.assertEqual(c.get("/item?api_version=3").status_code, 404)
            self.assertEqual(c.get("/v3/item").status_code, 404)
            self.assertEqual(c.get("/v3/item?api_version=2").status_code, 400)
            self.assertEqual(c.get("/v2/item?api_version=0").status_code, 400)
            self.assertEqual(
                c.get("/v2/literal", headers={"X-API-Version": "2"}).status_code, 404
            )
            self.assertEqual(c.get("/v2/item?hug_api_version=3").status_code, 400)
        self.assertEqual(calls, [None, 0, 2, 0])
        document = hug.openapi(app)
        self.assertTrue(document["paths"]["/item"]["get"]["x-hug-unversioned-only"])
        self.assertFalse(document["paths"]["/v2/item"]["get"].get("parameters"))
        with hug.use.Local(app, version=2) as service:
            self.assertEqual(service.item(), 2)
            with self.assertRaisesRegex(ValueError, "selected version"):
                service.operation(document, "get_v2_literal")
        self.assertEqual(calls, [None, 0, 2, 0, 2])
        with self.assertRaisesRegex(ValueError, "wildcard"):
            app.get("/other", versions=(None, 2))
        for values in (True, (False, False), (2, "02")):
            with self.assertRaises(ValueError):
                app.get("/other", versions=values)

    def test_unversioned_only(self):
        app = hug.Group()
        calls = []

        @app.get("/plain", versions=False)
        def plain():
            calls.append("plain")
            return "ok"

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/plain").json(), "ok")
            self.assertEqual(client.get("/plain?api_version=1").status_code, 404)
            self.assertEqual(
                client.get("/plain", headers={"X-API-Version": "2"}).status_code, 404
            )
            self.assertEqual(
                client.get(
                    "/plain?api_version=1", headers={"X-API-Version": "2"}
                ).status_code,
                400,
            )
        self.assertEqual(calls, ["plain"])

        @hug.local(version=3)
        def selected(hug_api_version):
            return hug_api_version

        self.assertEqual(selected(), 3)
        self.assertEqual(selected(4), 4)
        self.assertEqual(selected.__wrapped__(5), 5)

        @hug.local(version=3, skip_directives=True)
        def ordinary(hug_api_version):
            return hug_api_version

        self.assertIn("errors", ordinary())

    def test_version_and_description(self):
        app = hug.Group()

        @app.get("/add", versions=range(1, 3), deprecated=True)
        def add(n: int, version: hug.directives.api_version) -> int:
            return n + version

        with hug.TestClient(app, default_version=1) as c:
            self.assertEqual(c.get("/add?n=1").json(), 2)
            self.assertEqual(c.get("/add?n=1&api_version=2").json(), 3)
            self.assertEqual(
                c.get("/add?n=1", headers={"x-api-version": "2"}).json(), 3
            )
            self.assertEqual(c.get("/v1/add?n=1&api_version=2").status_code, 400)
        description = hug.openapi(app)
        self.assertEqual(
            hug.version_diff(app, 1, 2), {"added": [], "removed": [], "changed": []}
        )
        self.assertTrue(description["paths"]["/v1/add"]["get"]["deprecated"])
        typed = hug.use.Local(app).operation(description, "get_v2_add")
        self.assertEqual(typed(n=2).data, 4)
        with self.assertRaises(TypeError):
            typed(n="2")

    def test_imported_policy(self):
        from hug import _worker

        mod = ModuleType("test_protected_mount")
        calls = []

        def secret(n: int) -> int:
            calls.append(n)
            return n

        mod.secret = secret
        with fixture_modules(mod):
            exec(  # noqa: S102 - explicit fixture
                """import hug
@hug.request_middleware()
def deny(request):raise PermissionError
routes=hug.Group()
routes.get("/secret")(secret)
hug.mount(routes)
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                self.assertEqual(client.get("/secret?n=3").status_code, 403)
            with self.assertRaisesRegex(ValueError, "declaring module"):
                hug.use.Local(mod.routes).secret(3)
            with self.assertRaisesRegex(ValueError, "declaring module"):
                _worker._select(mod.routes, "dev", None)
            self.assertFalse(calls)

    def test_parent_policy(self):
        child = hug.Group()

        @child.get("/private")
        def secret(*, _actor):
            return _actor

        parent = hug.Group(provide={"_actor": lambda request: "verified"})
        parent.include(child)
        with self.assertRaises(PermissionError):
            hug.call(secret, _actor="forged")
        with hug.TestClient(parent) as client:
            self.assertEqual(client.get("/private").json(), "verified")

    def test_version_stream_and_page_query(self):
        import re
        from urllib.parse import urlencode

        module = ModuleType("versioned_views")
        with fixture_modules(module):
            exec(  # noqa: S102 - isolated app
                """from typing import Iterator
import hug
calls = []
@hug.get("/{x}/{y}", versions=1)
def broad(x:str, y:str):
    raise AssertionError("capture invoked")
@hug.stream("/s/events")
def events(api_version:int=0) -> Iterator[int]:
    yield api_version
def save(n:int):
    calls.append(n)
    return n
@hug.page("/s/page")
def page(api_version:int=0):
    return hug.column(hug.heading(f"version {api_version}"),hug.form(save))
""",
                vars(module),
            )
            with hug.TestClient(module) as client:
                self.assertEqual(
                    client.get("/s/events?api_version=7").text.strip(), "7"
                )
                page = client.get("/s/page?api_version=7")
                self.assertIn("version 7", page.text)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', page.text)[1]

                def send(version):
                    return client.post(
                        f"/s/page?api_version={version}",
                        headers={
                            "Cookie": page.headers["set-cookie"].split(";")[0],
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Origin": "http://127.0.0.1:0",
                        },
                        content=urlencode(
                            {"_hug_csrf": token, "_hug_form": "save", "n": "3"}
                        ),
                    )

                self.assertEqual(send(8).status_code, 409)
                self.assertEqual(module.calls, [])
                self.assertEqual(send(7).status_code, 303)
                self.assertEqual(module.calls, [3])

    def test_version_head_input_precedence(self):
        for reverse in (True, False):
            self.check_head_input(reverse)

    def check_head_input(self, reverse):
        app = hug.Group()
        seen = []

        @app.get("/{item}", versions=1)
        def broad(item: str):
            return item

        def show():
            return "get"

        def head(api_version: int):
            seen.append(api_version)
            return "head"

        actions = [(app.get, show), (app.head, head)]
        for register, handler in reversed(actions) if reverse else actions:
            register("/info")(handler)
        with hug.TestClient(app) as client:
            self.assertEqual(client.head("/info?api_version=8").status_code, 200)
            self.assertEqual(
                client.get("/info", headers={"X-API-Version": "2026-01-01"}).json(),
                "get",
            )
        self.assertEqual(seen, [8])

    def test_version_input_locations(self):
        app = hug.Group()

        @app.get("/{first}/{second}", versions=1)
        @app.post("/{first}/{second}", versions=1)
        def capture(first: str, second: str):
            self.fail("unexpected capture")

        @app.post(
            "/declared", versions=2, args={"api_version": int, "hug_api_version": str}
        )
        def declared(api_version, hug_api_version):
            return [api_version, hug_api_version]

        @app.post("/s/body")
        def body(api_version: int):
            return api_version

        @app.get("/s/{api_version}")
        def detail(api_version: int):
            return api_version

        @app.get("/health")
        def health():
            return "up"

        @app.get("/header", inputs={"value": ("header", "x-api-version")})
        @app.get("/z/header", inputs={"value": ("header", "x-api-version")})
        def custom(value: str):
            return value

        @app.get("/z/report", inputs={"value": ("query", "api_version")})
        def report(value: str):
            return value

        @app.get("/v3/s/status")
        def status(api_version: int = 0):
            return api_version

        with hug.TestClient(app) as client:
            self.assertEqual(
                client.post(
                    "/v2/declared", json={"api_version": 7, "hug_api_version": "data"}
                ).json(),
                [7, "data"],
            )
            self.assertEqual(
                client.post("/s/body?api_version=1", json={"api_version": 5}).json(), 5
            )
            self.assertEqual(client.get("/s/4?api_version=1").json(), 4)
            self.assertEqual(client.get("/v3/s/status?api_version=7").json(), 7)
            headers = {"X-API-Version": "2026-01-01"}
            self.assertEqual(client.get("/health", headers=headers).json(), "up")
            for path in ("/header", "/z/header"):
                self.assertEqual(client.get(path, headers=headers).json(), "2026-01-01")
            self.assertEqual(
                client.get("/z/report?api_version=custom").json(), "custom"
            )

    def test_decoded_version_owner(self):
        app = hug.Group()

        @app.get("/{user}/settings")
        def preferences(user: str):
            return "preferences"

        @app.get("/teams/{name}", versions=1)
        def team(name: str):
            return name

        @app.get("/health")
        def health():
            return "up"

        @app.get("/report")
        def report(api_version: int = 0):
            return api_version

        with hug.TestClient(app, default_version=1) as client:
            for path in ("/teams/setting%73", "/v1/teams/setting%73"):
                self.assertEqual(client.get(path).json(), "settings")
            self.assertEqual(client.get("/health?api_version=1").json(), "up")
            self.assertEqual(client.get("/report?api_version=7").json(), 7)

    def test_reserved_mount_version(self):
        root = hug.Group()
        child = hug.Group(prefix="/v1")
        calls = []

        @root.get("/{a}/{b}", versions=1)
        def root_item(a: str, b: str):
            calls.append(1)
            return b

        @child.get("/{item}", versions=2)
        def nested(item: str):
            calls.append(2)
            return item

        root.include(child)
        with hug.TestClient(root, default_version=1) as client:
            self.assertEqual(client.get("/v2/x").status_code, 404)
            self.assertEqual(client.get("/v1/v2/x").json(), "x")
            self.assertEqual(client.get("/v1/a/x").json(), "x")
        self.assertEqual(calls, [2, 1])

    def test_missing_default_keeps_ordinary_route(self):
        app = hug.Group()

        @app.get("/shared")
        def original():
            return 1

        @app.get("/shared", versions=2)
        def changed():
            return 2

        with hug.TestClient(app, default_version=1) as client:
            self.assertEqual(client.get("/shared").json(), 1)
            self.assertEqual(client.get("/shared?api_version=1").status_code, 404)
            self.assertEqual(client.get("/shared?api_version=2").json(), 2)

    def test_version_capture_priority(self):
        from enum import IntEnum

        class Release(IntEnum):
            ONE = 1

        root = hug.Group()
        shop = hug.Group(prefix="/shop")
        calls = []

        @root.get("/{a}/{b}/{c}", versions=Release.ONE)
        def broad(a: str, b: str, c: str) -> str:
            calls.append("root")
            return c

        @shop.get("/{item}", versions=Release.ONE)
        def product(item: str) -> str:
            calls.append("product")
            return item

        @shop.get("/fixed", versions=1)
        def literal() -> str:
            calls.append("literal")
            return "fixed"

        root.include(shop)
        with hug.TestClient(root, default_version=Release.ONE) as client:
            self.assertEqual(client.get("/shop/v1/x").json(), "x")
            self.assertEqual(client.get("/shop/v1/fixed").json(), "fixed")
            self.assertEqual(client.get("/shop/v1/x?api_version=2").status_code, 400)
            self.assertEqual(client.get("/shop/v3/x").status_code, 404)
        service = hug.use.Local(root, version=Release.ONE)
        self.assertEqual(service.literal(), "fixed")
        self.assertEqual(service.product("x"), "x")
        self.assertEqual(calls, ["product", "literal", "literal", "product"])

    def test_version_rewrite_preserves_owner(self):
        root = hug.Group()
        calls = []

        @root.get("/{kind}/{item}", versions=1)
        def broad(kind: str, item: str):
            calls.append("broad")
            return item

        @root.get("/users/{item}")
        def original(item: str):
            calls.append("original")
            return item

        @root.get("/v1/teams/{item}")
        def other(item: str):
            calls.append("other")
            return item

        with hug.TestClient(root, default_version=1) as client:
            self.assertEqual(client.get("/users/3").json(), "3")
            self.assertEqual(client.get("/users/4?api_version=1").json(), "4")
            self.assertEqual(client.get("/teams/3?api_version=1").status_code, 404)
            self.assertEqual(client.get("/v1/teams/6").json(), "6")
            self.assertEqual(client.get("/items/4").json(), "4")
        with hug.TestClient(root, default_version=2) as client:
            self.assertEqual(client.get("/users/5").json(), "5")
            self.assertEqual(client.get("/items/6").status_code, 404)
        self.assertEqual(calls, ["original", "original", "other", "broad", "original"])

    def test_version_diff_colliding_mounts(self):
        root = hug.Group()
        first = hug.Group(prefix="/a")
        second = hug.Group(prefix="/a/b")

        @first.get("/b/c", versions=range(1, 3))
        def left():
            return 1

        @second.get("/c", versions=range(1, 3))
        def right():
            return 2

        root.include(first)
        root.include(second)
        with self.assertRaisesRegex(ValueError, "Ambiguous version diff"):
            hug.version_diff(root, 1, 2)
        with hug.TestClient(root, default_version=1) as client:
            self.assertEqual(client.get("/a/b/c").status_code, 400)
            self.assertEqual(client.get("/a/v1/b/c").json(), 1)
            self.assertEqual(client.get("/a/b/v1/c").json(), 2)

    def test_version_ownership(self):
        app = hug.Group()
        calls = []

        @app.get("/{label}", versions=(1, 2))
        def capture(label: str, version: hug.directives.api_version):
            calls.append((label, version))
            return version

        @app.get("/health")
        def health():
            return "up"

        @app.post("/orders")
        def save():
            return "saved"

        @app.get("/shared")
        def original():
            return "original"

        @app.get("/shared", versions=2)
        def revised():
            return "revised"

        @app.get("/report")
        def report(api_version: int = 0):
            return api_version

        @app.get("/v3/status")
        def unrelated():
            calls.append("wrong route")
            return "literal"

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/shared").json(), "original")
            self.assertEqual(
                client.get("/shared", headers={"X-API-Version": "1"}).json(), "original"
            )
            self.assertEqual(client.get("/health?api_version=2").json(), "up")
            self.assertEqual(client.get("/report?api_version=1").json(), 1)
            self.assertEqual(client.get("/report?api_version=7").json(), 7)
            self.assertEqual(
                client.get(
                    "/health?api_version=2", headers={"X-API-Version": "1"}
                ).status_code,
                400,
            )
            self.assertEqual(client.get("/shared?api_version=2").json(), "revised")
        with hug.TestClient(app, default_version=1) as client:
            self.assertEqual(client.get("/shared").json(), "original")
        with hug.TestClient(app, default_version=2) as client:
            self.assertEqual(client.get("/shared").json(), "revised")
            self.assertEqual(client.get("/health").json(), "up")
            self.assertEqual(client.get("/he%61lth").status_code, 400)
            self.assertIn("paths", client.get("/openapi.json").json())
            self.assertEqual(client.post("/orders", json={}).json(), "saved")
            self.assertEqual(client.get("/orders").json(), 2)
            self.assertEqual(client.get("/status?api_version=3").status_code, 404)
            self.assertEqual(client.get("/v2/status?api_version=1").status_code, 400)
            self.assertEqual(client.get("/v3/status").json(), "literal")
        self.assertEqual(calls, [("orders", 2), "wrong route"])

    def test_version_suffix_and_bounds(self):
        app = hug.Group(prefix="/api")

        @app.get("/item", versions=("1", 2))
        def item(version: hug.directives.api_version):
            return {"version": version}

        fmt = hug.output_format
        choices = fmt.Negotiation(
            {"application/json": fmt.pretty_json}, suffixes={"json": "application/json"}
        )
        with hug.TestClient(app, default_version=1, negotiation=choices) as client:
            self.assertEqual(client.get("/api/item.json").json(), {"version": 1})
            self.assertEqual(
                client.get("/api/item.json?api_version=2").json(), {"version": 2}
            )
            self.assertEqual(
                client.get("/api/v2/item.json?api_version=1").status_code, 400
            )
        for value in (True, -1, 10**9, 3.5):
            with self.assertRaisesRegex(ValueError, "version"):
                hug.TestClient(app, default_version=value)
            with self.assertRaisesRegex(ValueError, "version"):
                hug.use.Local(app, version=value)
        with self.assertRaisesRegex(ValueError, "100 versions"):
            app.get("/huge", versions=range(10**100))

    def test_version_mount(self):
        app = hug.Group(prefix="/api")

        @app.get("/health")
        def health():
            return True

        @app.get("/item", versions=range(1, 3))
        def item(version: hug.directives.api_version):
            return version

        with hug.TestClient(app, default_version=2) as c:
            self.assertTrue(c.get("/api/health").json())
            self.assertEqual(c.get("/api/item").json(), 2)
            self.assertEqual(c.get("/api/v1/item").json(), 1)
            self.assertEqual(c.get("/api/v1/item?api_version=2").status_code, 400)

    def test_session_form_preflight_and_logs(self):
        mod = ModuleType("shop_session")
        with fixture_modules(mod):
            exec(  # noqa: S102 - explicit module fixture
                """import hug
class Store(dict):
    def set(self,key,value): self[key]=value
    def exists(self,key):return key in self
store=Store()
api=hug.API(__name__)
api.add_middleware(hug.middleware.SessionMiddleware(store))
api.add_middleware(hug.middleware.LogMiddleware())
api.add_middleware(hug.middleware.CORSMiddleware(api,allow_origins="https://app.example"))
@hug.post("/count")
def count(n:int,session:hug.directives.session):
    session["n"]=session.get("n",0)+n
    return session["n"]
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                headers = {
                    "Origin": "https://app.example",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Content-Type",
                }
                preflight = client.request("OPTIONS", "/count", headers=headers)
                self.assertEqual(preflight.status_code, 204)
                self.assertEqual(
                    preflight.headers["access-control-allow-origin"], headers["Origin"]
                )
                self.assertFalse(mod.store)
                with self.assertLogs("hug") as logs:
                    form = {
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Authorization": "secret-fixture",
                    }
                    first = client.post("/count", content=b"n=3", headers=form)
                    self.assertEqual(first.json(), 3)
                    cookie = first.headers["Set-Cookie"]
                    self.assertIn("HttpOnly", cookie)
                    self.assertIn("Secure", cookie)
                    again = client.post(
                        "/count",
                        json={"n": 2},
                        headers={"Cookie": cookie.split(";")[0]},
                    )
                    self.assertEqual(again.json(), 5)
                    self.assertEqual(
                        client.post(
                            "/count", content=b"n=1&n=1", headers=form
                        ).status_code,
                        400,
                    )
                self.assertNotIn("secret-fixture", str(logs.output))
                self.assertNotIn(cookie.split(";")[0], str(logs.output))

    def test_stacked_check_once(self):
        app = hug.Group()
        events = []

        def check():
            events.append(1)

        @hug.local(requires=check)
        @app.get("/stack", requires=check)
        def stack(n: int) -> int:
            return n

        self.assertEqual(stack("1"), 1)
        self.assertEqual(hug.use.Local(app).get("stack", n=1).data, 1)
        self.assertEqual(events, [1, 1])

    @unittest.skipUnless(
        importlib.util.find_spec("sqlalchemy")
        and importlib.util.find_spec("marshmallow"),
        "optional SQLAlchemy and Marshmallow",
    )
    def test_model_ports(self):
        import runpy

        app = runpy.run_path(
            str(Path(__file__).parents[1] / "examples/managed/ports.py")
        )["routes"]
        with hug.TestClient(app) as client:
            for _ in range(2):
                self.assertEqual(client.get("/hello").json(), "hello world :)")
            request = "/dateadd?value=2020-01-01T10:00:00&addend="
            self.assertEqual(
                client.get(request + "1").json(), {"result": "2020-01-02T10:00:00"}
            )
            self.assertEqual(client.get(request + "0").status_code, 400)

    def test_scoped_formats(self):
        mod = ModuleType("format_demo")
        with fixture_modules(mod):
            exec(  # noqa: S102 - explicit module fixture
                """import hug
@hug.default_input_format("text/number")
def decode(body):
    return {"value":int(body.read())}
@hug.default_output_format("text/plain")
def label(public):return "Total "+str(public)
@hug.post("/next")
def increment(value:int)->int:return value+1
@hug.get("/explicit",output=hug.output_format.json)
def explicit()->int:return 2
""",
                vars(mod),
            )
            with hug.TestClient(mod) as c:
                headers = {"Content-Type": "text/number"}
                self.assertEqual(
                    c.post("/next", headers=headers, content="41").text, "Total 42"
                )
                self.assertEqual(
                    c.post("/next", headers=headers, content="bad").status_code, 400
                )
                self.assertEqual(c.get("/explicit").json(), 2)
            with self.assertRaises(ValueError):
                hug.default_input_format("application/json")
            with self.assertRaises(ValueError):
                hug.default_output_format(apply_globally=True)

    def test_file(self):
        app = hug.Group()

        @app.post("/upload")
        def upload(body: hug.input_format.upload):
            return len(body["data"])

        h = {"content-type": "multipart/form-data; boundary=test"}
        data = b'--test\r\nContent-Disposition: form-data; name="data"; filename="a"\r\n\r\nabc\r\n--test--\r\n'
        with hug.TestClient(app) as c:
            self.assertEqual(c.post("/upload", content=data, headers=h).json(), 3)
            self.assertEqual(
                c.post("/upload", content=data[:-10], headers=h).status_code, 400
            )

    def test_versioned_error_handlers(self):
        mod = ModuleType("versioned_failure_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
events=[]
@hug.exception(exceptions=[LookupError,ValueError], status="409 Conflict")
def common(exception=None):
    events.append("common")
    return "common"
@hug.exception(versions=range(1,3),status=400)
def broad(error):
    events.append("broad")
    return "broad"
@hug.exception(LookupError,versions=[1,2],exclude=[IndexError],status="410 Gone")
def specific(error):
    events.append("specific")
    return "specific"
@hug.get("/fail", versions=range(1,4))
async def fail(case:int):
    if case==1: raise IndexError("private")
    if case==2: raise PermissionError("private")
    if case==3: raise hug.Busy()
    if case==4: raise hug.InputError("case","Try again")
    raise KeyError("private")
@hug.get("/denied",versions=1,requires=lambda: False)
def denied():
    events.append("unreachable")
@hug.get("/plain")
def plain():
    raise ValueError("private")
""",
                vars(mod),
            )
            with hug.TestClient(mod, default_version=2) as client:
                for path, status, body in (
                    ("/v1/fail?case=0", 410, "specific"),
                    ("/fail?case=1", 400, "broad"),
                    ("/fail?api_version=3&case=0", 409, "common"),
                    ("/plain", 409, "common"),
                ):
                    result = client.get(path)
                    self.assertEqual(result.status_code, status)
                    self.assertEqual(result.json(), body)
                for path, status in (
                    ("/v1/fail?case=2", 403),
                    ("/v1/fail?case=3", 503),
                    ("/v1/fail?case=4", 400),
                    ("/v1/fail?case=bad", 400),
                    ("/v1/denied", 403),
                    ("/v1/fail?case=0&api_version=2", 400),
                ):
                    result = client.get(path)
                    self.assertEqual(result.status_code, status)
                    self.assertNotIn(b"private", result.content)
            self.assertEqual(mod.events, ["specific", "broad", "common", "common"])

    def test_versioned_not_found(self):
        mod = ModuleType("versioned_not_found_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
events=[]
@hug.get("/existing",versions=(1,2))
def existing():return hug.Response(status=404)
@hug.not_found()
def missing():
    events.append("common")
    return "common"
@hug.not_found(versions=range(3))
def specific(request,api_version):
    events.append(api_version)
    return [request.path, api_version]
@hug.sink("/other")
def other(request):return request.path
""",
                vars(mod),
            )
            with hug.TestClient(mod, default_version=1) as client:
                for path, headers, expected in (
                    ("/none", {}, ["/none", 1]),
                    ("/v2/none", {}, ["/v2/none", 2]),
                    ("/none?api_version=0", {}, ["/none", 0]),
                    ("/none", {"X-API-Version": "2"}, ["/none", 2]),
                    ("/v3/none", {}, "common"),
                ):
                    response = client.get(path, headers=headers)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json(), expected)
                self.assertEqual(client.get("/other/a").json(), "/other/a")
                self.assertEqual(client.get("/v1/existing").status_code, 404)
                for path in (
                    "/v2/none?api_version=1",
                    "/none?api_version=-1",
                    "/none?api_version=1&api_version=2",
                ):
                    self.assertEqual(client.get(path).status_code, 400)
                self.assertEqual(
                    client.get("/none", headers={"Host": "other"}).status_code, 403
                )
            self.assertEqual(mod.events, [1, 2, 0, 2, "common"])

    def test_handler_registration(self):
        for versions in (True, range(101), ["1", 1], [-1], []):
            with self.subTest(versions=versions), self.assertRaises(ValueError):
                hug.not_found(versions=versions)
            with self.assertRaises(ValueError):
                hug.exception(LookupError, versions=versions)
        for options in (
            {"exclude": BaseException},
            {"exceptions": []},
            {"exceptions": [ValueError, 1]},
            {"status": 200},
            {"status": "404 Wrong"},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                hug.exception(**options)
        with self.assertRaises(TypeError):
            hug.exception(ValueError, exceptions=KeyError)
        for invalid in (
            lambda request, exception: None,
            lambda response, exception=None: None,
            lambda a, b: None,
            lambda name="guest": None,
            lambda api_version=None: None,
            lambda name: None,
            lambda error=None: None,
            lambda *exception: None,
            lambda exception, name="guest": None,
            str,
        ):
            with self.assertRaisesRegex(TypeError, "exception"):
                hug.exception(ValueError)(invalid)
        mod = ModuleType("duplicate_handlers_fixture")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
@hug.exception(ValueError,versions=1)
def conflict(error): return "bad"
@hug.not_found(versions=1)
def missing(): return "missing"
""",
                vars(mod),
            )
            for name in (
                "exception(ValueError, versions=(2,1))",
                "not_found(versions=(2,1))",
            ):
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    exec("hug." + name + "(missing)", vars(mod))  # noqa: S102 - fixed fixture
            exec(  # noqa: S102 - fixed fixture
                "hug.exception(ValueError, versions=2)(conflict)\nhug.not_found(versions=2)(missing)",
                vars(mod),
            )

    def test_fallback(self):
        mod = ModuleType("example_fallback")
        with fixture_modules(mod):
            exec(  # noqa: S102 - fixed fixture
                """import hug
@hug.get("/existing")
def existing():return hug.Response(status=404)
@hug.request_middleware()
def before(request):
    request.env = {"method":request.method}
    request.context["started"]=request.path
def check(request):
    assert request.env["method"]==request.method=="GET"
    assert request.context["started"]==request.path
@hug.not_found()
def missing(request):
    check(request)
    return {"missing":True}
@hug.sink("/other")
def other(request):
    check(request)
    return request.path
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                self.assertEqual(client.get("/other/a").json(), "/other/a")
                self.assertEqual(client.get("/none").json(), {"missing": True})
                self.assertNotEqual(
                    client.get("/existing").content, b'{"missing": true}'
                )

    def test_socket_admission(self):
        with socket.socket(type=socket.SOCK_DGRAM) as server:
            server.bind(("127.0.0.1", 0))
            server.settimeout(3)
            peer = hug.use.Socket(server.getsockname(), "udp", pool=1)
            with self.assertRaises(ValueError):
                peer.settimeout(float("inf"))
            peer.settimeout(3)
            results = []
            worker = threading.Thread(
                target=lambda: results.append(peer.request("first").data.read())
            )
            worker.start()
            body, address = server.recvfrom(512)
            self.assertEqual(body, b"first")
            with self.assertRaisesRegex(TimeoutError, "No message sent"):
                peer.request("second", timeout=0.01)
            server.sendto(b"reply", address)
            worker.join(4)
            self.assertEqual(results, [b"reply"])
            server.setblocking(False)
            with self.assertRaises(BlockingIOError):
                server.recvfrom(512)

    def test_socket(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(5)

            def echo():
                with listener.accept()[0] as conn:
                    conn.sendall(conn.recv(100))

            thread = threading.Thread(target=echo)
            thread.start()
            result = hug.use.Socket(listener.getsockname()).request("hello")
            thread.join(5)
            self.assertEqual(result.data.read(), b"hello")

    @unittest.skipUnless(
        __import__("importlib.util").util.find_spec("uvicorn"), "Install uvicorn"
    )
    @unittest.skipUnless(importlib.util.find_spec("uvicorn"), "optional Uvicorn")
    def test_loopback(self):
        import time
        from collections.abc import AsyncIterator, Iterator
        from http.client import HTTPConnection

        import uvicorn

        from hug.asgi import Application

        api = hug.API("test_idle_group")
        app = api.group
        opened = []
        release = threading.Event()

        @app.lifespan
        def resources():
            opened.append("start")
            yield
            opened.append("stop")

        @app.get("/echo")
        def echo(n: int) -> int:
            return n

        closed = threading.Event()

        @app.stream("/idle")
        async def idle() -> AsyncIterator[int]:
            try:
                yield 1
                await asyncio.sleep(10)
            finally:
                closed.set()

        @app.stream("/feed")
        def feed() -> Iterator[int]:
            yield 1
            if not release.wait(5):
                raise RuntimeError
            yield 2

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            host, port = listener.getsockname()
            endpoint = f"{host}:{port}"
            server = uvicorn.Server(
                uvicorn.Config(
                    Application(api, host=endpoint, prefix="/api", legacy_http=True),
                    root_path="/api",
                    lifespan="on",
                    ws="none",
                    log_level="error",
                )
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            thread.start()
            try:
                deadline = time.monotonic() + 5
                while (
                    not server.started
                    and thread.is_alive()
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.02)
                self.assertTrue(server.started)
                for client in (hug.use.Local(app), hug.use.HTTP("http://" + endpoint)):
                    self.assertEqual(client.get("echo", n=4).data, 4)
                    self.assertEqual(client.get("echo", n="bad").status_code, 400)
                connection = HTTPConnection(host, port, timeout=3)
                self.addCleanup(connection.close)
                connection.request("GET", "/echo?n=bad")
                failure = connection.getresponse()
                self.assertEqual(failure.status, 400)
                self.assertEqual(
                    failure.getheader("content-type"), "application/json; charset=utf-8"
                )
                import json

                self.assertIn("n", json.loads(failure.read())["errors"])
                connection.request("GET", "/feed")
                r = connection.getresponse()
                self.assertEqual(r.status, 200)
                self.assertEqual(r.readline(), b"1\n")
                self.assertEqual(
                    hug.use.HTTP("http://" + endpoint, timeout=2)
                    .get("/echo", n=8)
                    .data,
                    8,
                )
                second = HTTPConnection(host, port, timeout=3)
                self.addCleanup(second.close)
                second.request("GET", "/idle")
                idle_response = second.getresponse()
                self.assertEqual(idle_response.readline(), b"1\n")
                self.assertEqual(
                    hug.use.HTTP("http://" + endpoint, timeout=2)
                    .get("/idle")
                    .status_code,
                    503,
                )
                idle_response.close()
                second.close()
                self.assertTrue(closed.wait(2))
                release.set()
                self.assertEqual(r.read(), b"2\n")
            finally:
                release.set()
                server.should_exit = True
                thread.join(8)
            self.assertFalse(thread.is_alive())
            self.assertEqual(opened[0], "start")
            self.assertEqual(opened[-1], "stop")

    def test_output_is_public(self):
        @dataclass
        class Row:
            count: int
            other: str
            _hidden: str

        app = hug.Group()

        @app.get("/row", include=["count"], output=lambda data: str(sorted(data)))
        def row() -> Row:
            return Row(2, "omit", "private")

        with hug.TestClient(app) as c:
            self.assertEqual(c.get("/row").text, "['count']")

    def test_wsgi_loopback(self):
        from contextlib import closing
        from http.client import HTTPConnection
        from wsgiref.simple_server import make_server

        from hug.wsgi import Application

        app = hug.Group()
        calls = []

        @app.post("/sum")
        def add(a: int, b: int) -> int:
            calls.append((a, b))
            return a + b

        @app.get(
            "/private",
            requires=hug.auth.bearer(lambda key: "buyer" if key == "fixture" else None),
        )
        def private(user: hug.directives.user) -> str:
            return user

        with make_server("127.0.0.1", 0, None) as server:
            host = f"127.0.0.1:{server.server_port}"
            server.set_app(Application(app, host=host))
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
            )
            thread.start()

            def request(path, body=None, **headers):
                with closing(HTTPConnection(host, timeout=5)) as client:
                    if body is not None:
                        headers["Content-Type"] = "application/json"
                    client.request(
                        "POST" if body is not None else "GET", path, body, headers
                    )
                    response = client.getresponse()
                    return response.status, response.read()

            try:
                valid = b'{"a":3,"b":5}'
                self.assertEqual(request("/sum", valid), (200, b"8"))
                self.assertEqual(request("/sum", b'{"a":3}')[0], 400)
                self.assertEqual(request("/sum", valid, Host="localhost")[0], 403)
                self.assertEqual(request("/sum", b" " * 65537)[0], 413)
                self.assertEqual(request("/private")[0], 401)
                self.assertEqual(
                    request("/private", Authorization="Bearer fixture"),
                    (200, b'"buyer"'),
                )
                self.assertEqual(calls, [(3, 5)])
            finally:
                server.shutdown()
                thread.join(5)
            self.assertFalse(thread.is_alive())

    def test_middleware_signatures(self):
        import ast

        from hug._surfaces import scan, select

        source = """import hug
@hug.reqresp_middleware()
def around(request: str):
    yield request
"""
        plan = scan(Path("hooks.py"), tree=ast.parse(source))
        self.assertFalse(plan.incomplete)
        for surface in ("run", "ui", "web", "tui", "serve"):
            self.assertEqual(select(plan, surface).entries, [])

        archived = ModuleType("archived_hooks")
        with fixture_modules(archived):
            exec(  # noqa: S102 - Hug 2 middleware fixture
                """import hug
@hug.request_middleware()
def before(*args):
    request,response=args
    request.env["SERVER_NAME"]="Bacon"
    request.context={"replacement":True}
    return request

@hug.response_middleware()
def after(*args):
    request,response,resource=args
    response.set_header("Bacon","Yumm")
    return response

@hug.reqresp_middleware()
def around(request):
    request.env["MEET"]="Ham"
    response,resource=yield request
    response.set_header("Ham","Buu!!")
    yield response

@hug.get("/protected",requires=hug.auth.basic(lambda name,password: None))
def protected():raise AssertionError

@hug.get()
def hello(request):
    return [request.env["SERVER_NAME"], request.env["MEET"]]
""",
                vars(archived),
            )
            with hug.TestClient(archived, legacy_http=True) as client:
                reply = client.get("/hello")
                self.assertEqual(reply.json(), ["Bacon", "Ham"])
                self.assertEqual(reply.headers["Bacon"], "Yumm")
                self.assertEqual(reply.headers["Ham"], "Buu!!")

            result = hug.test.get(hug.API(archived.__name__), "hello")
            self.assertEqual(result.data, ["Bacon", "Ham"])
            self.assertEqual(result.headers_dict["Bacon"], "Yumm")
            self.assertEqual(result.headers_dict.get("HAM"), "Buu!!")
            self.assertIn("HaM", result.headers_dict)
            self.assertNotIn("Absent", result.headers_dict)
            with self.assertRaises(KeyError):
                result.headers_dict["Absent"]
            denied = hug.test.get(archived, "/protected")
            self.assertEqual(denied.status_code, 401)
            self.assertIn("WWW-Authenticate", denied.headers_dict)
            self.assertIn("Yumm", repr(result.headers_dict))
            self.assertNotIn(1, result.headers_dict)
            self.assertNotEqual(result.headers_dict, {1: 2})
            snapshot = result.headers_dict.copy()
            self.assertEqual(snapshot, {k.upper(): v for k, v in snapshot.items()})
            snapshot["hAM"] = "changed"
            self.assertIn("hAM", list(snapshot))
            self.assertEqual(snapshot.pop("Ham"), "changed")
            self.assertNotIn("ham", snapshot)
            self.assertEqual(result.headers_dict["Ham"], "Buu!!")

        mod = ModuleType("middleware_signatures")
        with fixture_modules(mod):
            api = hug.API(mod.__name__)
            seen = []

            @hug.request_middleware(api=api)
            def start(request, response=None):
                seen.append(request.path)
                request.env = {"checked": True}
                request.context = {"state": 1}
                response.set_header("X-Id", "first")

            @hug.middleware_class(api=mod)
            class Logger:
                def process_request(self, request):
                    request.context["opened"] = True

                def process_response(
                    self, request, response, resource=None, req_succeeded=None
                ):
                    seen.append(
                        (
                            request.context["opened"],
                            response.status,
                            resource.path if resource else None,
                            req_succeeded,
                        )
                    )
                    response.set_header("x-id", "second")

            @hug.response_middleware(api=mod.__name__)
            def finish(request, response, resource):
                self.assertEqual(response.get_header("X-ID"), "first")
                if resource:
                    self.assertEqual(resource.method, "GET")
                    self.assertFalse(callable(resource))

            exec(  # noqa: S102 - fixed fixture
                """import hug
def checked(request):return request.env["checked"]
@hug.get("/v/{n}",requires=checked)
def read(n:int):
    if n<0:raise ValueError
    return n
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                for value, status in (("3", 200), ("x", 400), ("-1", 500)):
                    reply = client.get("/v/" + value)
                    self.assertEqual(reply.status_code, status)
                    self.assertEqual(reply.headers.get_all("X-Id"), ["second"])
                    self.assertEqual(seen[-2], "/v/" + value)
                    self.assertEqual(seen[-1][2:], ("/v/{n}", status < 500))
                self.assertEqual(client.get("/missing").status_code, 404)
                self.assertEqual(seen[-1], (True, "404 Not Found", None, True))

    def test_middleware_registration_and_cleanup(self):
        mod = ModuleType("middleware_cleanup")
        with fixture_modules(mod):
            api = hug.API(mod.__name__)
            events = []

            async def wrong(request):
                pass

            for invalid in (wrong, lambda: None, lambda x, y, z: None):
                with self.assertRaises(TypeError):
                    hug.request_middleware(api)(invalid)
            with self.assertRaisesRegex(TypeError, "generator"):
                hug.reqresp_middleware(api)(wrong)
            with self.assertRaisesRegex(TypeError, "process_resource"):
                api.add_middleware(
                    type("Unsupported", (), {"process_resource": lambda self: None})()
                )
            with self.assertRaisesRegex(TypeError, "loaded module"):
                hug.request_middleware(api="absent_module_fixture")
            self.assertNotIn("__hug_middleware__", vars(mod))

            @hug.reqresp_middleware(api)
            def around(request):
                try:
                    events.append("open")
                    yield
                    events.append("return")
                finally:
                    events.append("close")

            @hug.request_middleware(api)
            def before(request, response):
                if request.path == "/denied":
                    raise PermissionError
                if request.path == "/invalid":
                    response.set_header("Content-Length", "12")
                if request.path == "/split":
                    response.set_header("X-Demo", "a\rb")

            @hug.response_middleware(api)
            def after(request, response):
                if request.path == "/broken":
                    raise RuntimeError("response hook")

            exec(  # noqa: S102 - fixed fixture
                """import hug
calls=[]
@hug.get("/{key}")
def echo(key:str):
    calls.append(key)
    return key
""",
                vars(mod),
            )
            with hug.TestClient(mod) as client:
                self.assertEqual(client.get("/denied").status_code, 403)
                for path in ("/invalid", "/split"):
                    with self.assertRaises(ValueError):
                        client.get(path)
                with self.assertRaisesRegex(RuntimeError, "response hook"):
                    client.get("/broken")
                self.assertEqual(client.get("/ok").json(), "ok")
            self.assertEqual(mod.calls, ["broken", "ok"])
            self.assertEqual(
                events, ["open", "close"] * 4 + ["open", "return", "close"]
            )

    def test_negotiation_middleware_and_wsgi(self):
        from io import BytesIO

        from hug.wsgi import Application

        mod = ModuleType("demo_hooks")
        with fixture_modules(mod):
            exec(  # noqa: S102 - explicit test application
                """import hug
events=[]
from contextlib import contextmanager
transactions=[]
@contextmanager
def transaction(request):
    try:
        yield None
    except Exception:
        transactions.append("rollback")
        raise
    else:transactions.append("commit")
def allow(request):
    return request.get_header("x-blocked") is None and request.context["checked"]
@hug.request_middleware()
def before(request):
    events.append(request.path)
    request.context["checked"]=True
@hug.response_middleware()
def after(request,response):
    response.headers["x-demo"]="yes"
@hug.exception(LookupError,status=409)
def conflict(error):
    return {"conflict":True}
@hug.get("/item")
def item():
    return "ok"
@hug.get("/old",provide={"_db":transaction})
def old(*,_db)->int:
    hug.redirect.to("/item")
@hug.get("/conflict",provide={"_db":transaction},requires=allow)
def missing(*,_db)->int:
    raise LookupError("private")
""",
                vars(mod),
            )
            fmt = hug.output_format
            choices = fmt.Negotiation(
                {"application/json": fmt.json, "text/plain": fmt.text},
                suffixes={"txt": "text/plain"},
            )
            with hug.TestClient(mod, negotiation=choices) as client:
                self.assertEqual(client.get("/item.txt").text, "ok")
                self.assertEqual(
                    client.get(
                        "/item", headers={"accept": "application/json;q=0,text/plain"}
                    ).headers["x-demo"],
                    "yes",
                )
                self.assertEqual(
                    client.get("/item", headers={"accept": "image/png"}).status_code,
                    406,
                )
                self.assertEqual(client.get("/old").headers["location"], "/item")
                failed = client.get("/conflict")
                self.assertEqual(failed.status_code, 409)
                self.assertEqual(failed.json(), {"conflict": True})
                self.assertEqual(
                    client.get("/conflict", headers={"x-blocked": "yes"}).status_code,
                    403,
                )
                self.assertEqual(mod.transactions, ["commit", "rollback"])
                self.assertEqual(len(mod.events), 5)
                from hug import _worker

                with self.assertRaisesRegex(ValueError, "hug.asgi"):
                    _worker._select(mod, "dev", None)
            wsgi = Application(mod, host="local")
            replies = []
            environ = {
                "HTTP_HOST": "local",
                "wsgi.url_scheme": "http",
                "wsgi.input": BytesIO(),
                "REQUEST_METHOD": "GET",
                "PATH_INFO": "/item",
            }
            self.assertEqual(
                wsgi(environ, lambda *args: replies.append(args)), [b'"ok"']
            )
            self.assertEqual(replies[0][0], "200 OK")

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "Unix execution socket")
    def test_execution_destination(self):
        import os
        import selectors
        import subprocess
        import sysconfig
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            script = folder / "quote.py"
            script.write_text("def quote(n:int)->int:\n    return n*2\n")
            endpoint = folder / "service"
            binary = Path(sysconfig.get_path("scripts")) / "hug"
            with subprocess.Popen(
                [binary, "serve", "quote", "--socket", endpoint],
                cwd=root,
                env={**os.environ, "HUG_PYTHON": sys.executable},
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as child:
                try:
                    # bind creates the path before chmod and listen complete.
                    with selectors.DefaultSelector() as ready:
                        ready.register(child.stdout, selectors.EVENT_READ)
                        self.assertTrue(ready.select(8), "No socket startup message")
                    line = child.stdout.readline()
                    if not line:
                        child.wait(timeout=5)
                        self.fail(child.stderr.read().decode(errors="replace"))
                    self.assertIn(b"Serving quote on ", line)
                    remote = hug.use.Execution("quote", on=endpoint, remote_only=True)
                    app = hug.Group()

                    @app.get("/quote")
                    def quote(n: int) -> int:
                        return n * 2

                    for service in (remote, hug.use.Local(app)):
                        self.assertEqual(service.get("quote", n=3).data, 6)
                        self.assertEqual(service.get("quote", n="bad").status_code, 400)
                finally:
                    child.terminate()
                    child.wait(5)

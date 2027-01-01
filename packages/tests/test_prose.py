"""Run with installed split wheels and again with the full toolkit."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict
from unittest.mock import Mock

import hug

Price = Annotated[float, "Coût en €."]
Label = Annotated[str, "Étiquette."]


@dataclass
class Parcel:
    label: Label
    tags: Annotated[list[str], "Packing notes."] | None = None
    _owner: Annotated[str, "hidden metadata"] = "hidden default"


@dataclass
class Order:
    parcel: Parcel


def ship(order: Order) -> Annotated[list[Order], "Packages sent."]:
    raise AssertionError("Never call for inspection")


class Prose(unittest.TestCase):
    def test_records(self):
        fields = hug.describe(ship)["inputs"]
        self.assertEqual([f["help"] for f in fields], ["Étiquette.", "Packing notes."])
        self.assertTrue(fields[1]["many"] and fields[1]["nullable"])
        self.assertEqual(hug.describe(ship)["return_description"], "Packages sent.")

    def test_alias_with_list_factory(self):
        @dataclass
        class Package:
            tags: list[Label] = field(default_factory=list)

        def count(package: Package) -> int:
            return len(package.tags)

        plan = hug.prepare(count)
        self.assertEqual(plan.description["inputs"][0]["item_help"], "Étiquette.")
        self.assertEqual(plan.call({}), 0)
        self.assertEqual(plan.call({"package.tags": ["fragile"]}), 1)

    def test_nested_result_conflicts(self):
        @dataclass
        class Receipt:
            price: Annotated[int, "First", "Second"]

        def receipts() -> list[Receipt]:
            raise AssertionError("Never invoke for inspection")

        with self.assertRaisesRegex(TypeError, "declare help only once"):
            hug.prepare(receipts)
        with self.assertRaisesRegex(TypeError, "declare help only once"):
            hug.present(receipts, [Receipt(1)], to="json")
        if hug._dev is not None:
            from hug._projection import compile_result

            with self.assertRaisesRegex(TypeError, "declare help only once"):
                compile_result(list[Receipt])

        @dataclass
        class Public:
            value: int
            _private: Annotated[int, "First", "Second"] = 1

        def safe() -> Public:
            return Public(2)

        self.assertEqual(hug.present(safe, hug.prepare(safe).call({})), {"value": 2})

    def test_postponed_result_fields(self):
        @dataclass
        class Receipt:
            price: 'Annotated[int, "First", "Second"]'

        class Summary(TypedDict):
            price: 'Annotated[int, "First", "Second"]'

        def receipts() -> list[Receipt]: ...

        def summary() -> Summary: ...

        for fn in (receipts, summary):
            with self.assertRaisesRegex(TypeError, "declare help only once"):
                hug.prepare(fn)

        @dataclass
        class Public:
            value: "Label"
            _private: "Unavailable" = None  # noqa: F821 - private type is unavailable

        def safe() -> Public:
            return Public("ok")

        self.assertEqual(hug.prepare(safe).call({}).value, "ok")

    def test_precedence_and_conflicts(self):
        def quote(
            weight: Annotated[float, "Packed mass."],
            units: int,
            mode: Literal["kg", "lb"],
        ) -> Price:
            """Calculate.

            Args:
                weight: old
                units: Parcel count.
            Returns:
                old price
            """

        weight, units, mode = hug.describe(quote)["inputs"]
        self.assertEqual(weight["help"], "Packed mass.")
        self.assertEqual(units["help"], "Parcel count.")
        self.assertNotIn("help", mode)
        self.assertEqual(hug.describe(quote)["result"]["help"], "Coût en €.")

        def bad(n: Annotated[int, "first", "second"]): ...

        def ambiguous() -> Annotated[Price, "second"]: ...

        def bad_record(order: Annotated[Order, "first", "second"]): ...

        def blank(n: Annotated[int, "", "Second"]): ...

        def upload(key: Annotated[bytes, hug.File(max_bytes=3), "First", "Second"]): ...

        for fn in (bad, ambiguous, bad_record, blank, upload):
            with self.assertRaisesRegex(TypeError, "declare help only once"):
                hug.describe(fn)

        def valid(key: Annotated[bytes, hug.File(max_bytes=3), "Private file."]): ...

        (file_input,) = hug.describe(valid)["inputs"]
        self.assertNotIn("help", file_input)
        self.assertEqual(file_input["max_bytes"], 3)

        def private(pin: Annotated[int, "hidden"] = 1234):
            """One sentence.\fhidden text"""

        data = json.dumps(hug.describe(private))
        self.assertNotIn("hidden", data)
        self.assertNotIn("1234", data)

    @unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
    def test_override_and_validation(self):
        def count(
            *,
            units: Annotated[
                int, "Shared.", hug.Range(gt=0), hug.Option(help="Command only.")
            ],
        ) -> int:
            return units

        text = hug.Command(count).format_help("count")
        self.assertIn("Command only.", text)
        self.assertNotIn("Shared.", text)
        self.assertEqual(hug.describe(count)["inputs"][0]["help"], "Shared.")
        with self.assertRaises(hug.InputError):
            hug.prepare(count).call({"units": 0})
        self.assertEqual(count(units=0), 0)

    @unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
    def test_help_shows_only_selected_descriptions(self):
        def quote(weight: Annotated[float, "Packed mass."], units: int) -> Price:
            """Calculate.

            Args:
                weight: old weight
                units: Parcel count.
            Returns:
                old price
            """
            raise AssertionError("Never invoke for help")

        outputs = [hug.Command(quote).format_help("quote")]
        if hug._dev is not None:
            app = hug.CLI()
            app.cli()(quote)
            outputs.append(hug.CliRunner(app).invoke(["quote", "--help"]).stdout)
        for text in outputs:
            self.assertNotIn("old", text)
            for value in ("Calculate.", "Packed mass.", "Parcel count.", "Coût en €."):
                self.assertEqual(text.count(value), 1, text)

    @unittest.skipIf(hug._dev is None, "needs registered commands")
    def test_conflicts_before_bounded_cli_conversion(self):
        app = hug.CLI()

        @app.cli
        def rate(values: list[Annotated[int, hug.Range(gt=0), "First", "Second"]]):
            raise AssertionError("Never invoke for help")

        @app.cli
        def one(
            value: Annotated[
                int, hug.Range(gt=0), "First", "Second", hug.Option(parser=int)
            ],
        ):
            raise AssertionError("Never invoke for help")

        @app.cli
        def valid(values: list[Annotated[int, hug.Range(gt=0), "Score."]]):
            raise AssertionError("Never invoke on invalid input")

        runner = hug.CliRunner(app)
        for name in ("rate", "one"):
            reply = runner.invoke([name, "--help"])
            self.assertEqual(reply.exit_code, 2, reply)
            self.assertIn("declare help only once", reply.stderr)
            self.assertNotIn("First", reply.stderr)
        reply = runner.invoke(["valid", "--values", "0"])
        self.assertEqual(reply.exit_code, 2, reply)
        self.assertIn("Invalid value", reply.stderr)

    @unittest.skipIf(hug._dev is None, "needs native module commands")
    def test_native_module_argument_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "file.py").write_text(
                '''from typing import Annotated

def quote(weight: Annotated[float, "Mass."], units: int) -> int:
    """Calculate.

    Args:
        weight: old weight
        units: Parcel count.
    Returns:
        Total.
    """
    raise AssertionError("Never invoke for help")
'''
            )
            text = subprocess.check_output(
                [
                    str(Path(sys.executable).with_name("hug")),
                    "run",
                    "file.py",
                    "quote",
                    "--help",
                ],
                cwd=folder,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
            )
        self.assertNotIn("old weight", text)
        for value in ("Mass.", "Parcel count.", "Total."):
            self.assertEqual(text.count(value), 1, text)

    @unittest.skipUnless(find_spec("_hug_http"), "needs hug-http")
    def test_query_omission_guidance_survives_help(self):
        @dataclass
        class Filters:
            tags: Annotated[list[str], "Tags."] = field(default_factory=list)

        app = hug.Group()

        @app.get("/find")
        def find(
            filters: Filters, q: Annotated[str | None, "Search term."] = None
        ) -> int:
            raise AssertionError("Never invoke for inspection")

        params = app.openapi()["paths"]["/find"]["get"]["parameters"]
        texts = {p["name"]: p["schema"]["description"] for p in params}
        self.assertEqual(
            texts["q"], "Search term. Omit this parameter to use the default (null)."
        )
        self.assertEqual(
            texts["filters.tags"], "Tags. Omit this parameter to use the default ([])."
        )

    @unittest.skipUnless(find_spec("_hug_http"), "needs hug-http")
    def test_documented_converted_field(self):
        @dataclass
        class Money:
            cents: int

        @dataclass
        class Invoice:
            price: Annotated[Money, "Price €."]

        def bill() -> Annotated[Invoice, "Final bill."]:
            return Invoice(Money(35))

        app = hug.Group()

        @app.format(Money, to="json")
        def amount(value: Money) -> int:
            return value.cents

        app.get("/bill")(bill)
        response = app.openapi()["paths"]["/bill"]["get"]["responses"]["200"]
        self.assertEqual(response["description"], "Final bill.")
        schema = response["content"]["application/json"]["schema"]
        field = schema["properties"]["price"]
        self.assertEqual(field["type"], "integer")
        self.assertEqual(field["description"], "Price €.")
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/bill").json(), {"price": 35})

    @unittest.skipUnless(find_spec("_hug_http"), "needs hug-http")
    def test_list_item_alias(self):
        def print_labels(labels: list[Label]) -> int:
            raise AssertionError("Never invoke for inspection")

        field = hug.describe(print_labels)["inputs"][0]
        self.assertEqual(field["item_help"], "Étiquette.")
        if hug._dev is not None:
            import inspect

            from hug import _worker

            plan = _worker._handler(
                print_labels, inspect.signature(print_labels), "ui", None, None
            )
            self.assertEqual(plan[3][0][:2], ("labels", "strings"))
        group = hug.Group()
        group.get("/labels")(print_labels)
        op = group.openapi()["paths"]["/labels"]["get"]
        schema = op["parameters"][0]["schema"]
        self.assertEqual(schema["items"]["type"], "string")
        self.assertEqual(schema["items"]["description"], "Étiquette.")
        self.assertNotIn("description", schema)

    @unittest.skipUnless(find_spec("_hug_http"), "needs hug-http")
    def test_nested_schemas(self):
        group = hug.Group()
        group.post("/ship")(ship)
        op = group.openapi()["paths"]["/ship"]["post"]
        self.assertNotIn("hidden", json.dumps(op))
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["description"], "Packages sent.")
        parcel = schema["items"]["properties"]["parcel"]
        self.assertEqual(parcel["properties"]["label"]["description"], "Étiquette.")

    @unittest.skipUnless(
        all(find_spec(m) for m in ("_hug_cli", "_hug_http", "_hug_mcp", "_hug_tui"))
        and (hug._dev is None or find_spec("mcp")),
        "needs all interfaces",
    )
    def test_shipping_edit(self):
        from hug._tui_form import Form

        path = Path(__file__).resolve().parents[2] / "examples/shipping/file.py"
        source = path.read_text()
        for weight, price in (
            ("Packed weight in kilograms.", "Shipping cost in US dollars."),
            ("Poids en kg.", "Prix en $."),
        ):
            edited = source.replace("Packed weight in kilograms.", weight).replace(
                "Shipping cost in US dollars.", price
            )
            # Only execute this trusted fixture for live adapters.
            namespace = {"__name__": "shipping"}
            exec(compile(edited, str(path), "exec"), namespace)  # noqa: S102
            quote = namespace["calculate_shipping"]
            prepared = hug.prepare(quote)
            self.assertEqual(prepared.call({"weight": 10.0}), 12.5)
            with self.assertRaises(hug.InputError):
                prepared.call({"weight": "bad"})
            screen = Mock()
            Form(quote).render(screen)
            group = hug.Group()
            group.get("/quote")(quote)
            op = group.openapi()["paths"]["/quote"]["get"]
            self.assertEqual(op["parameters"][0]["schema"]["description"], weight)
            self.assertNotIn("description", op["parameters"][1]["schema"])
            self.assertEqual(op["responses"]["200"]["description"], price)
            app = hug.MCP("shipping")
            app.tool()(quote)

            async def listing(app=app):
                async with hug.MCPClient(app) as client:
                    return await client.list_tools()

            (tool,) = asyncio.run(listing())
            self.assertEqual(
                tool.inputSchema["properties"]["weight"]["description"], weight
            )
            self.assertEqual(
                tool.outputSchema["properties"]["result"]["description"], price
            )
            outputs = [
                str(prepared.description),
                hug.Command(quote, result="print").format_help("quote"),
                str(screen.paragraph.call_args_list),
            ]
            if hug._dev is not None:
                import inspect

                from hug import _app_session, _worker

                plan = _worker._handler(
                    quote, inspect.signature(quote), "ui", None, None
                )
                form = _app_session.Session().form("quote", plan, {})
                self.assertEqual(form["fields"][0]["hint"], weight)
                self.assertEqual(form["result_hint"], price)
                with tempfile.TemporaryDirectory() as folder:
                    root = Path(folder)
                    (root / "file.py").write_text(
                        "raise RuntimeError('never import')\n" + edited
                    )

                    def run(*args, root=root):
                        return subprocess.check_output(
                            [str(Path(sys.executable).with_name("hug")), *args],
                            cwd=root,
                            text=True,
                        )

                    outputs.append(
                        run("inspect", "calculate_shipping", "--json", "--presentation")
                    )
                    run("docs", ".", "--build", "site")
                    outputs.append(
                        (
                            root / "site/reference/file/calculate_shipping/index.html"
                        ).read_text()
                    )
            for output in outputs:
                self.assertIn(weight, output)
                self.assertIn(price, output)

    @unittest.skipUnless(find_spec("_hug_http"), "needs hug-http")
    def test_description_preserves_text_negotiation(self):
        @dataclass
        class Money:
            cents: int

        app = hug.Group()

        @app.format(Money, to="text")
        def display(value: Money) -> str:
            return f"{value.cents} cents"

        @app.get("/bill")
        def bill() -> Annotated[Money, "Price."]:
            return Money(35)

        @app.get("/total")
        def total() -> Annotated[Any, "Current total."]:
            return Money(35)

        @app.get("/nested")
        def nested() -> Annotated[Any, "Several amounts."]:
            return [Money(35)]

        paths = app.openapi()["paths"]
        plain = {"Accept": "text/plain"}
        with hug.TestClient(app) as client:
            for path, text in (("/bill", "Price."), ("/total", "Current total.")):
                success = paths[path]["get"]["responses"]["200"]
                self.assertIn("text/plain", success["content"])
                self.assertEqual(success["description"], text)
                reply = client.get(path, headers=plain)
                self.assertEqual(reply.content, b"35 cents")
            self.assertEqual(client.get("/nested", headers=plain).status_code, 406)
            self.assertEqual(client.get("/nested").json(), [{"cents": 35}])

    @unittest.skipIf(hug._dev is None, "needs registered HTTP selection")
    def test_documented_defaults_and_selected_items(self):
        @dataclass
        class Batch:
            tags: Annotated[list[Label], "Labels."] = field(default_factory=list)

        @dataclass
        class Stock:
            count: int
            editor: str

        app = hug.Group()

        @app.post("/stock", include=["count"])
        def stock(data: Batch) -> list[Annotated[Stock, "Stock."]]:
            return [Stock(len(data.tags), "internal")]

        op = app.openapi()["paths"]["/stock"]["post"]
        body = op["requestBody"]["content"]["application/json"]["schema"]
        tags = body["properties"]["tags"]
        self.assertEqual(tags["description"], "Labels.")
        self.assertEqual(tags["items"]["description"], "Étiquette.")
        self.assertNotIn("editor", json.dumps(op))
        with hug.TestClient(app) as client:
            self.assertEqual(client.post("/stock", json={}).json(), [{"count": 0}])

    @unittest.skipIf(hug._dev is None, "needs response envelopes")
    def test_redirect_description_has_no_body(self):
        app = hug.Group()

        @app.get("/old", status=307)
        def moved() -> hug.Response[None]:
            """Moved.

            Returns:
                New URL.
            """
            return hug.redirect("/new")

        @app.get("/maybe", responses={307: hug.Response[Annotated[None, "Moved."]]})
        def maybe(move: bool = False) -> hug.Response[tuple[()]]:
            return hug.redirect("/new") if move else hug.Response(())

        paths = app.openapi()["paths"]
        alternate = paths["/maybe"]["get"]["responses"]["307"]
        self.assertEqual(alternate["description"], "Moved.")
        self.assertNotIn("content", alternate)
        success = paths["/old"]["get"]["responses"]["307"]
        self.assertEqual(success["description"], "New URL.")
        self.assertNotIn("content", success)
        with hug.TestClient(app) as client:
            for path in ("/old", "/maybe?move=true"):
                reply = client.get(path)
                self.assertEqual(reply.status_code, 307)
                self.assertEqual(reply.content, b"")

    @unittest.skipIf(hug._dev is None, "needs response envelopes")
    def test_primary_body_help_precedes_docstrings(self):
        app = hug.Group()

        @app.get("/old", status=307)
        def moved() -> hug.Response[Annotated[None, "Moved."]]:
            return hug.redirect("/new")

        @app.get("/new")
        def current() -> hug.Response[Annotated[int, "Current."]]:
            """Value.

            Returns:
                Stale.
            """
            return hug.Response(1)

        paths = app.openapi()["paths"]
        redirect = paths["/old"]["get"]["responses"]["307"]
        self.assertEqual(redirect["description"], "Moved.")
        self.assertNotIn("content", redirect)
        response = paths["/new"]["get"]["responses"]["200"]
        self.assertEqual(response["description"], "Current.")
        schema = response["content"]["application/json"]["schema"]
        self.assertEqual(schema["description"], "Current.")
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/old").content, b"")
            self.assertEqual(client.get("/new").json(), 1)

    @unittest.skipIf(hug._dev is None, "needs repeated row plans")
    def test_repeated_row_descriptions_keep_their_paths(self):
        @dataclass
        class Step:
            label: Label

        StepAlias = Annotated[Step, "One step."]

        @dataclass
        class Batch:
            steps: Annotated[list[StepAlias], "Batch steps."] = field(
                default_factory=list
            )

        app = hug.Group()

        @app.post("/steps")
        def save(steps: list[StepAlias], batch: Batch, label: str) -> int:
            return len(steps) + len(batch.steps)

        body = app.openapi()["paths"]["/steps"]["post"]["requestBody"]
        fields = body["content"]["application/json"]["schema"]["properties"]
        self.assertNotIn("description", fields["label"])
        nested = fields["batch"]["properties"]
        self.assertEqual(nested["steps"]["description"], "Batch steps.")
        self.assertNotIn("description", fields["steps"])
        for parent in (fields, nested):
            items = parent["steps"]["items"]
            self.assertEqual(items["description"], "One step.")
            self.assertEqual(items["properties"]["label"]["description"], "Étiquette.")
            self.assertEqual(parent["steps"]["maxItems"], 32)
        with hug.TestClient(app) as client:
            data = {"steps": [{"label": "A"}], "batch": {}, "label": "B"}
            self.assertEqual(client.post("/steps", json=data).json(), 1)

    @unittest.skipIf(hug._dev is None, "needs full worker")
    def test_redaction_does_not_skip_conflict_checks(self):
        import inspect

        from hug import _worker

        def bad(pin: Annotated[int, "First", "Second"]) -> int:
            raise AssertionError("Never invoke for inspection")

        for prepare in (
            hug.prepare,
            lambda fn: _worker._handler(
                fn, inspect.signature(fn), "command", None, None
            ),
        ):
            with self.assertRaisesRegex(TypeError, "pin: declare help only once"):
                prepare(bad)

        app = hug.Group()

        @app.post("/redacted")
        def submit(key: Annotated[int, "First", "Second"]) -> int:
            raise AssertionError("Never invoke for inspection")

        with self.assertRaisesRegex(TypeError, "key: declare help only once"):
            app.openapi()

    @unittest.skipIf(hug._dev is None, "needs alternate HTTP statuses")
    def test_alternate_response_keeps_selection(self):
        @dataclass
        class Stock:
            count: int
            editor: Annotated[str, "Excluded."]

        app = hug.Group()

        @app.put("/stock", include=["count"], status=201, responses={200: Stock})
        def store() -> hug.Response[Annotated[Stock, "Stock."]]:
            return hug.Response(Stock(3, "internal"), status=200)

        document = json.dumps(app.openapi())
        self.assertNotIn("editor", document)
        self.assertNotIn("Excluded.", document)
        with hug.TestClient(app) as client:
            self.assertEqual(client.put("/stock", json={}).json(), {"count": 3})

    @unittest.skipIf(hug._dev is None, "needs registered HTTP selection")
    def test_result_documentation_respects_selection(self):
        @dataclass
        class Receipt:
            price: Price
            internal: Annotated[str, "excluded metadata"]

        def receipt() -> Annotated[Receipt, "Public receipt."]:
            return Receipt(12.5, "excluded value")

        group = hug.Group()
        group.get("/receipt", include=["price"])(receipt)
        op = group.openapi()["paths"]["/receipt"]["get"]
        self.assertNotIn("excluded", json.dumps(op))
        with hug.TestClient(group) as client:
            self.assertEqual(client.get("/receipt").json(), {"price": 12.5})


if __name__ == "__main__":
    unittest.main()

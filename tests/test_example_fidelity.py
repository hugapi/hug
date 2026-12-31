"""Public assertions against an installed wheel in a disposable project."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_fixture_sessions import ALL
from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1] / "examples/fidelity"


class Fidelity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "sample.py"
        self.log = self.root / "events"

    def invoke(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            text=True,
            capture_output=True,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=150,
            check=False,
        )
        self.assertEqual(result.returncode, code, result)
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        return result.stdout

    def suite(
        self,
        name="calculate",
        adapters="python,cli,http",
        *,
        plan=False,
        failures=False,
        code=0,
    ):
        return json.loads(
            self.invoke(
                "test",
                f"sample.py:{name}",
                "--interfaces",
                "--examples",
                adapters,
                *(["--include-failures"] if failures else []),
                "--plan" if plan else "--json",
                code=code,
            )
        )

    def test_opt_in_exact_count_and_public_error(self):
        self.file.write_text(f"""from pathlib import Path
import hug
log=Path({str(self.log)!r})
with log.open("a") as f: print("import", file=f)

@hug.example(a=10,b=2).returns(5)
@hug.example(a=10,b=0).raises(hug.InputError, field="b", message="CANARY")
@hug.example(a=0,b=0).raises(ValueError)
def calculate(a:int,b:int):
    with log.open("a") as f: print(b,file=f)
    if not b: raise hug.InputError("b","CANARY")
    return a // b
""")
        ordinary = self.suite(plan=True)
        self.assertEqual((ordinary["calls"], ordinary["excluded"]), (3, 2))
        plan = self.suite(plan=True, failures=True)
        self.assertNotEqual(ordinary["revision"], plan["revision"])
        self.assertEqual((plan["calls"], plan["excluded"]), (6, 1))
        self.assertFalse(self.log.exists())
        self.assertEqual(self.suite()["counts"], {"passed": 3})
        self.assertEqual(self.log.read_text().splitlines(), ["import", "2"] * 3)
        self.log.unlink()
        self.assertEqual(self.suite(failures=True)["counts"], {"passed": 6})
        self.assertEqual(
            self.log.read_text().splitlines(), ["import", "2"] * 3 + ["import", "0"] * 3
        )
        source = self.file.read_text()
        for wrong in [
            'hug.InputError("a","CANARY")',
            'hug.InputError("b","wrong")',
            'RuntimeError("CANARY")',
            'ValueError("CANARY")',
            "hug.Busy()",
        ]:
            self.file.write_text(
                source.replace('raise hug.InputError("b","CANARY")', "raise " + wrong)
            )
            self.assertEqual(
                self.suite(failures=True, code=1)["counts"], {"passed": 3, "failed": 3}
            )

    def test_enum_binding_note_and_identity(self):
        source = (ROOT / "scalars.py").read_text()
        self.file.write_text(source)
        plan = self.suite("equal", plan=True)
        self.assertEqual(plan["notes"][0]["parameter"], 1)
        self.assertNotIn("fast", json.dumps(plan))
        self.assertIn(
            "HUG-EXAMPLE-004", self.invoke("check", "--examples", "--json", "sample.py")
        )
        self.assertEqual(self.suite("equal")["notes"], plan["notes"])
        self.assertNotIn("notes", self.suite("identical"))
        self.file.write_text(source.replace("speed=Speed.FAST", 'speed="fast"'))
        report = self.suite("identical", code=1)
        self.assertEqual(
            [(r["adapter"], r["status"]) for r in report["checks"]],
            [("python", "failed"), ("cli", "passed"), ("http", "passed")],
        )

    def test_typed_return_and_exact_wire(self):
        source = (ROOT / "arithmetic.py").read_text()
        self.file.write_text(source)
        for case in ("Tenths", "Zero"):
            self.assertIn(
                "PASS", self.invoke("test", "sample.py:calculate", "--example", case)
            )
        self.assertEqual(self.suite(failures=True)["counts"], {"passed": 12})
        self.file.write_text(source.replace("return a + b", "return str(a + b)"))
        self.assertEqual(self.suite(code=1)["counts"], {"failed": 9})
        self.file.write_text(
            source.replace('returns(Decimal("0.3"))', 'returns(Decimal("0.30"))')
        )
        self.assertEqual(self.suite(code=1)["counts"], {"failed": 3, "passed": 6})

    @unittest.skipUnless(ALL, "requires installed app and MCP extras")
    def test_seven_interfaces(self):
        for script, name, calls in [
            ("arithmetic", "calculate", 28),
            ("scalars", "describe", 14),
        ]:
            self.file.write_text((ROOT / f"{script}.py").read_text())
            self.assertEqual(
                self.suite(name, "all", failures=True)["counts"], {"passed": calls}
            )

    def test_bare_input_error_and_decimal_domain_range(self):
        self.file.write_text("""import hug
from decimal import Decimal
@hug.example(x=Decimal("-0.01")).raises(hug.InputError)
@hug.example(x=Decimal("0.00")).returns(Decimal("0.00"))
@hug.example(x=Decimal("99999999999999999999.99")).returns(Decimal("99999999999999999999.99"))
@hug.example(x=Decimal("100000000000000000000.00")).raises(hug.InputError, field="x")
def calculate(x: Decimal) -> Decimal:
    if not Decimal(0) <= x <= Decimal("99999999999999999999.99"):
        raise hug.InputError("x","Choose an amount within the limit.")
    return x
""")
        self.assertEqual(self.suite(failures=True)["counts"], {"passed": 12})
        self.file.write_text(
            self.file.read_text().replace(
                'raise hug.InputError("x"', 'raise hug.InputError("missing"'
            )
        )
        self.assertEqual(
            self.suite(failures=True, code=1)["counts"], {"passed": 6, "failed": 6}
        )

    def test_precondition_cannot_impersonate_handler(self):
        self.file.write_text(f"""import hug
from pathlib import Path
Path({str(self.log)!r}).touch()
@hug.example(x=0).raises(hug.InputError)
@hug.require(lambda x: False, field="x", message="CANARY")
def calculate(x: int):
    return x
""")
        self.suite(failures=True, code=2)
        self.assertFalse(self.log.exists())

    def test_decimal_listener_schema_and_invalid_values(self):
        from test_runtime import api_request, server

        self.file.write_text((ROOT / "arithmetic.py").read_text())
        with server(self.root, "calculate", api=True) as host:
            op = json.loads(api_request(host, "/openapi.json")[1])["paths"][
                "/calculate"
            ]["post"]
            fields = op["requestBody"]["content"]["application/json"]["schema"][
                "properties"
            ]
            self.assertEqual(fields["operation"]["enum"], ["add", "divide"])
            self.assertEqual(fields["a"]["type"], "string")
            self.assertEqual(fields["b"]["default"], "0.00")
            self.assertEqual(
                op["responses"]["200"]["content"]["application/json"]["schema"],
                {"type": "string", "format": "decimal"},
            )

            def send(amount):
                return api_request(
                    host,
                    "/calculate",
                    json.dumps({"operation": "add", "a": amount, "b": "0.02"}),
                )

            self.assertEqual(
                send("12345678901234567890.01"), (200, b'"12345678901234567890.03"')
            )
            for value in ("NaN", "Infinity", "-Infinity", "bad", "", None, 0.1, False):
                status, body = send(value)
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(body)["errors"][0]["field"], "a")
            status, body = api_request(
                host, "/calculate", '{"operation":"divide","a":"10","b":"0"}'
            )
            self.assertEqual(status, 400)
            self.assertEqual(
                json.loads(body)["errors"],
                [
                    {
                        "code": "input_error",
                        "field": "b",
                        "message": "Choose a nonzero divisor.",
                        "source": "body",
                    }
                ],
            )

    def test_optional_decimal_precision_and_member_results(self):
        self.file.write_text("""import hug
from decimal import Decimal
@hug.example(x=Decimal("1.0")).returns("1.0")
@hug.example(x=Decimal("1.00")).returns("1.00")
@hug.example(x=None).returns("None")
def calculate(x: Decimal | None) -> str:
    return str(x)
""")
        self.assertEqual(self.suite()["counts"], {"passed": 9})
        source = (ROOT / "scalars.py").read_text()
        self.file.write_text(source)
        self.assertEqual(self.suite("echo")["counts"], {"passed": 3})
        self.file.write_text(source.replace("return color\n", "return color.value\n"))
        self.assertEqual(self.suite("echo", code=1)["counts"], {"failed": 3})

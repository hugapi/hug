import asyncio
import importlib.util
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import hug
from test_runtime import HUG, api_request, server

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/managed_effects"
WHO = {"actor": "Ada", "destination": "journal", "revision": "v1"}


class Checkout(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(EXAMPLE, self.root, dirs_exist_ok=True)
        # Restore only the two fixture imports. Rolling back dependency imports
        # can leave SDK models referencing a different Pydantic class.
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        for name in ("app", "gateway"):
            if name in sys.modules:
                self.addCleanup(sys.modules.__setitem__, name, sys.modules.pop(name))
            else:
                self.addCleanup(sys.modules.pop, name, None)
        import app

        self.app = app

    def test_checkout(self):
        self.assertIn("demo-1", self.app.checkout(100))
        outbox = []
        with hug.handle(
            {
                self.app.charge_card: lambda n: "fake",
                self.app.send_email: lambda r: not outbox.append(r),
            }
        ):
            self.assertIn("fake", self.app.checkout(100))
            self.assertEqual(outbox, ["fake"])
            with (
                hug.handle({self.app.charge_card: lambda n: True}),
                self.assertRaises(hug.EffectError),
            ):
                self.app.checkout(100)
            with self.assertRaises(hug.EffectError):
                self.app.checkout(True)

    def test_preview_cannot_drift_from_grant(self):
        proposal = hug.preview(self.app.charge_card, inputs={"cents": 100}, **WHO)
        with self.assertRaises(TypeError):
            proposal.inputs["cents"] = 50
        with self.assertRaises(AttributeError):
            proposal.destination = "different"
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_denial_and_reuse(self):
        ticket = hug.preview(
            self.app.charge_card, inputs={"cents": 100}, **WHO
        ).approve()
        with hug.effect_policy(**WHO, authorize=lambda i: ticket) as events:
            with self.assertRaises(hug.EffectError):
                self.app.checkout(101)
            self.assertFalse((self.root / "demo.sqlite3").exists())
            self.assertEqual(self.app.charge_card(100), "demo-1")
            with self.assertRaises(hug.EffectError):
                self.app.charge_card(100)
        self.assertEqual(
            [e["status"] for e in events],
            ["intent", "denied", "intent", "completed", "intent", "denied"],
        )

    def test_partial_and_raw(self):
        raw = []

        def broken(receipt):
            raw.append(receipt)
            raise OSError("private")

        with (
            hug.handle({self.app.send_email: broken}),
            hug.effect_policy(**WHO, authorize=lambda i: i.approve()) as events,
            self.assertRaises(OSError),
        ):
            self.app.checkout(100)
        self.assertEqual(raw, ["demo-1"])
        self.assertEqual(
            [e["status"] for e in events],
            ["intent", "completed", "intent", "uncertain"],
        )

    def test_users(self):
        async def customer(name):
            with hug.handle(
                {
                    self.app.charge_card: lambda n: name,
                    self.app.send_email: lambda r: True,
                }
            ):
                await asyncio.sleep(0)
                return await asyncio.to_thread(self.app.checkout, 123)

        async def run():
            return await asyncio.gather(customer("Ada"), customer("Ben"))

        self.assertEqual(
            asyncio.run(run()),
            ["Receipt Ada for 123 cents", "Receipt Ben for 123 cents"],
        )

    @unittest.skipUnless(
        importlib.util.find_spec("mcp") and importlib.util.find_spec("uvicorn"),
        "optional MCP SDK and uvicorn",
    )
    def test_clients(self):
        import uvicorn

        from hug.asgi import Application

        routes = hug.Group()
        for name in ("charge", "deliver"):
            routes.post("/" + name)(getattr(self.app.gateway, name))
        stub = self.root / "gateway.pyi"
        with hug.use.Local(routes, interface=stub) as local:
            self.assertIn("demo-1", self.app._via(local, 42))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            endpoint = "{}:{}".format(*listener.getsockname())
            server = uvicorn.Server(
                uvicorn.Config(
                    Application(routes, host=endpoint),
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
                deadline = time.monotonic() + 8
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(server.started)
                client = hug.use.HTTP("http://" + endpoint, interface=stub)
                self.assertIn("demo-3", self.app._via(client, 42))
            finally:
                server.should_exit = True
                thread.join(5)
        client = hug.use.MCP("demo", config=self.root / "services.toml")
        self.assertIn("demo-5", self.app._via(client, 42))

    def test_transport_failure(self):
        calls = []

        def lost(amount):
            calls.append(amount)
            raise hug.use.OutcomeUnknown("private")

        with (
            hug.handle({self.app.charge_card: lost}),
            self.assertRaises(hug.use.OutcomeUnknown),
        ):
            self.app.checkout(199)
        self.assertEqual(calls, [199])
        log = (self.root / "audit.jsonl").read_text()
        self.assertNotIn("private", log)
        self.assertIn("uncertain", log)

    def test_async_cancel(self):
        @hug.effect()
        async def notify(n: int) -> bool: ...

        @hug.effects(notify)
        async def main():
            return await notify(1)

        async def run():
            started = asyncio.Event()

            async def pause(n):
                started.set()
                await asyncio.Future()

            with (
                hug.handle({notify: pause}),
                hug.effect_policy(**WHO, authorize=lambda i: i.approve()) as events,
            ):
                task = asyncio.create_task(main())
                await started.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertEqual(events[-1]["status"], "uncertain")
            with self.assertRaisesRegex(hug.EffectError, "Unhandled"):
                await main()

        asyncio.run(run())

    def test_bounds_and_approval(self):
        @hug.effect(kind="delete", approval=True, default=lambda n: n)
        def remove(n: int) -> int: ...

        @hug.effects()
        def denied():
            return remove(1)

        with self.assertRaisesRegex(hug.EffectError, "Undeclared"):
            denied()
        with self.assertRaisesRegex(hug.EffectError, "approval"):
            remove(1)
        ticket = hug.preview(remove, inputs={"n": 1}, **WHO).approve()
        for field in WHO:
            with (
                hug.effect_policy(
                    **{**WHO, field: "changed"}, authorize=lambda i: ticket
                ),
                self.assertRaises(hug.EffectError),
            ):
                remove(1)
        with (
            patch("hug._effects.time.monotonic", return_value=10**12),
            hug.effect_policy(**WHO, authorize=lambda i: ticket),
            self.assertRaises(hug.EffectError),
        ):
            remove(1)
        with self.assertRaises(ValueError):
            hug.table(self.app.checkout, columns=["receipt"])

    def test_cli(self):
        def cli(*args, ok=True):
            p = subprocess.run(
                [HUG, *args],
                cwd=self.root,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(p.returncode == 0, ok, (args, p.stdout, p.stderr))
            return p

        info = json.loads(cli("inspect", "checkout", "--effects", "--json").stdout)
        cli("run", "checkout", "501", ok=False)
        self.assertEqual(len(info["declared"]), 2)
        self.assertEqual(len(info["inferred"]), 2)
        self.assertIsNone(info["observed"])
        self.assertIn("preview-123", cli("run", "checkout", "123", "--dry-run").stdout)
        db = self.root / "demo.sqlite3"
        self.assertFalse(db.exists())
        self.assertTrue((self.root / "audit.jsonl").exists())
        cli("run", "checkout", "123", "--record", "demo.json")
        db.unlink()
        fixture = self.root / "demo.json"
        data = json.loads(fixture.read_text())

        def replay(amount, ok=False):
            return cli("test", "checkout", amount, "--replay", "demo.json", ok=ok)

        self.assertIn("demo-1", replay("123", True).stdout)
        replay("124")
        a, b = data["events"]
        for items in (
            [b, a],
            [a],
            [a, b, b],
            [dict(a, result=False), b],
            [dict(a, outcome="uncertain"), b],
            [dict(a, contract={}), b],
        ):
            fixture.write_text(json.dumps(dict(data, events=items)))
            replay("123")
        fixture.write_bytes(b" " * 262145)
        replay("123")
        self.assertFalse(db.exists())

    def test_caught_invalid_calls_cannot_replay_as_success(self):
        (self.root / "caught.py").write_text("""import hug
@hug.effect(default=lambda n:n,public=True)
def pay(n:int)->int: ...
@hug.effects(pay)
def caught(n:int)->int:
    if n < 0:
        try:
            pay(True)
        except hug.EffectError:
            pass
    return pay(abs(n))
""")

        def invoke(command, n, flag, fixture):
            return subprocess.run(
                [HUG, command, "caught", str(n), flag, fixture],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        good = invoke("run", 10, "--record", "good.json")
        self.assertEqual(good.returncode, 0, good.stderr)
        for command, flag, fixture in (
            ("run", "--record", "bad.json"),
            ("test", "--replay", "good.json"),
        ):
            denied = invoke(command, -10, flag, fixture)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn('"status":"denied"', denied.stderr)
        self.assertNotEqual(invoke("test", 10, "--replay", "bad.json").returncode, 0)

    def test_static_helpers_and_redaction(self):
        (self.root / "flow.py").write_text("""from helpers import helper
def order(token:str)->str:
    return helper(token)
""")
        (self.root / "helpers.py").write_text("""from pathlib import Path
import hug
Path("imported").touch()
@hug.effect(public=True,default=lambda token:token)
def secret(token:str)->str: ...
def helper(token:str)->str:
    if not token:
        return helper("x")
    return secret(token)
""")

        def run(*args):
            return subprocess.run(
                [HUG, *args],
                cwd=self.root,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )

        info = json.loads(run("inspect", "order", "--effects", "--json").stdout)
        self.assertEqual(info["inferred"][0]["operation"], "helpers.secret")
        self.assertTrue(info["unknown"])
        self.assertFalse((self.root / "imported").exists())
        self.assertNotEqual(
            run("run", "order", "demo-private", "--dry-run").returncode, 0
        )
        p = run("run", "order", "demo-private", "--record", "secret.json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("demo-private", (self.root / "secret.json").read_text())
        self.assertNotEqual(
            run("test", "order", "demo-private", "--replay", "secret.json").returncode,
            0,
        )

    def test_http(self):
        (self.root / "service.py").write_text("""from contextlib import contextmanager
from pathlib import Path
import app
import hug

@contextmanager
def actor(request):
    try:
        yield request.authorization
    finally:
        Path("closed").touch()

@hug.post("/buy", provide={"_actor":actor})
@hug.effects(app.charge_card, app.send_email)
def buy(cents:int, *, _actor)->str:
    def decide(intent):
        if _actor == "demo Ada" and cents <= 200:
            return intent.approve()
        raise PermissionError("private")
    with hug.effect_policy(actor=_actor, destination="demo", revision="1", authorize=decide):
        return app.checkout(cents)
""")
        with server(self.root, "service.py", api=True) as host:
            code, body = api_request(host, "/openapi.json")
            self.assertEqual(code, 200)
            op = json.loads(body)["paths"]["/buy"]["post"]
            self.assertEqual(len(op["x-hug-effects"]), 2)
            self.assertNotIn("_actor", str(op))
            self.assertEqual(
                api_request(host, "/buy", '{"cents":201}', Authorization="demo Ada")[0],
                403,
            )
            self.assertTrue((self.root / "closed").exists())
            self.assertFalse((self.root / "demo.sqlite3").exists())
            self.assertEqual(
                api_request(host, "/buy", '{"cents":125}', Authorization="demo Ada")[0],
                200,
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def run():
            server = StdioServerParameters(
                command=str(HUG), args=["mcp", "app.py"], cwd=self.root
            )
            async with (
                asyncio.timeout(20),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(tool.name, "checkout")
                self.assertTrue(tool.inputSchema["x-hug-effects"][0]["approval"])
                self.assertTrue(
                    (await client.call_tool("checkout", {"cents": 501})).isError
                )
                self.assertEqual(len(tool.inputSchema["x-hug-effects"]), 2)
                self.assertFalse((self.root / "demo.sqlite3").exists())
                result = await client.call_tool("checkout", {"cents": 70})
                self.assertIn("Receipt demo-1", result.structuredContent["result"])

        asyncio.run(run())

    def test_short_names_and_collisions(self):
        @hug.effect()
        def reserve_demo(units: int = 5) -> int: ...

        with hug.handle(reserve_demo=lambda units: units):
            self.assertEqual(reserve_demo(), 5)

        def factory():
            @hug.effect()
            def reserve_demo(units: int) -> int: ...

            return reserve_demo

        other = factory()
        with (
            self.assertRaisesRegex(hug.EffectError, "ambiguous"),
            hug.handle(reserve_demo=lambda units: 1),
        ):
            pass
        with hug.handle({reserve_demo: lambda n: 1, other: lambda n: 2}):
            self.assertEqual((reserve_demo(1), other(1)), (1, 2))

    def test_crash(self):
        (self.root / "crash.py").write_text("""import os
import hug
import app

def stop(receipt):
    os._exit(17)

def stop_after_charge(cents:int)->str:
    with hug.handle({app.send_email:stop}):
        return app.checkout(cents)
""")
        p = subprocess.run(
            [HUG, "run", "stop_after_charge", "123"],
            cwd=self.root,
            timeout=10,
            check=False,
        )
        self.assertEqual(p.returncode, 17)
        statuses = [
            json.loads(line)["status"]
            for line in (self.root / "audit.jsonl").read_text().splitlines()
        ]
        self.assertEqual(statuses, ["started", "intent", "completed", "intent"])

    def test_private_handlers(self):
        (self.root / "tools.py").write_text("""import hug
def settle(n:int)->int:
    return n
@hug.effect(default=settle)
def pay(n:int)->int: ...
@hug.effects(pay)
def purchase(n:int)->int:
    with hug.handle({pay: substitute}):
        with hug.handle(pay=alternate):
            return pay(n)
def substitute(n:int)->int:
    return n
def alternate(n:int)->int:
    return n
def decide(n:int)->int:
    return n
def _policy():
    return hug.effect_policy(actor="test",destination="demo",revision="1",authorize=decide)
""")
        from hug._surfaces import review

        for surface in ("ui", "web", "tui", "mcp", "serve", "run"):
            self.assertEqual(
                [e.source for e in review(self.root / "tools.py", surface).entries],
                ["purchase"],
            )

    def test_handlers_in_local_and_annotated_maps_stay_private(self):
        source = self.root / "maps.py"
        source.write_text("""import hug
from pathlib import Path
@hug.effect(kind="financial", approval=True)
def pay(n:int)->int: ...
def gateway(n:int)->int:
    Path("charged").touch()
    return n
def local(n:int)->int:
    return n
def assigned(n:int)->int:
    return n
HANDLERS: dict = {pay: gateway}
@hug.effects(pay)
def purchase(n:int)->int:
    handlers = {pay: local}
    other = {}
    other[pay] = assigned
    with hug.handle(HANDLERS), hug.handle(handlers), hug.handle(other):
        return pay(n)
""")
        from hug._surfaces import review

        for surface in ("ui", "web", "tui", "mcp", "serve", "run"):
            self.assertEqual(
                [e.source for e in review(source, surface).entries], ["purchase"]
            )
        with server(self.root, "maps.py", api=True) as host:
            self.assertEqual(api_request(host, "/gateway", '{"n":5}')[0], 404)
            self.assertFalse((self.root / "charged").exists())

    def test_audit_refusal_invalidates_rehearsal(self):
        (self.root / "refusal.py").write_text("""import hug
@hug.effect(default=lambda n:n,simulate=lambda n:n,public=True)
def pay(n:int)->int: ...
def _audit(event):
    if event["status"] == stage:
        raise OSError("private-audit-error")
@hug.effects(pay,audit=_audit)
def refusal(status:str)->int:
    global stage
    stage = status
    try:
        return pay(1)
    except hug.EffectError:
        return -1
stage = ""
""")

        def cli(*args):
            return subprocess.run(
                [HUG, *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        self.assertEqual(
            cli("run", "refusal", "ok", "--record", "good.json").returncode, 0
        )
        for status in ("intent", "completed"):
            for command, args in (
                ("run", ["--dry-run"]),
                ("run", ["--record", status + ".json"]),
                ("test", ["--replay", "good.json"]),
            ):
                result = cli(command, "refusal", status, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("private-audit-error", result.stderr)
            self.assertTrue(
                json.loads((self.root / (status + ".json")).read_text())["failed"]
            )

    def test_cli_option_and_child_guard(self):
        (self.root / "guard.py").write_text("""from pathlib import Path
import sys, subprocess, hug
def plain(note:str,dry_run:bool=False)->str:
    return note
def deploy(dry_run:bool=False,record:bool=False)->bool:
    if not dry_run:
        Path("deployed").touch()
    return dry_run

def _live()->bool:
    Path("deployed").touch()
    return True

@hug.effect(default=_live)
def commit()->bool: ...

@hug.effects(commit)
def child()->bool:
    return subprocess.run([sys.executable,"-c","import guard; guard.commit()"]).returncode != 0
""")

        def dry(target):
            return subprocess.run(
                [HUG, "run", target, "--dry-run"],
                cwd=self.root,
                capture_output=True,
                check=False,
                timeout=10,
            )

        for literal in ("--record", "--on"):
            plain = subprocess.run(
                [HUG, "run", "plain", "--dry-run", "--", literal],
                cwd=self.root,
                capture_output=True,
                timeout=10,
                text=True,
                check=True,
            )
            self.assertEqual(plain.stdout.strip(), literal)
        refused = subprocess.run(
            [HUG, "run", "child", "--dry-run", "--on", "example"],
            cwd=self.root,
            capture_output=True,
            timeout=10,
            text=True,
            check=False,
        )
        self.assertIn("require a local function", refused.stderr)
        self.assertEqual(dry("deploy").returncode, 0)
        subprocess.run(
            [HUG, "run", "deploy", "--dry-run", "--record"],
            cwd=self.root,
            timeout=10,
            capture_output=True,
            check=True,
        )
        passed = subprocess.run(
            [HUG, "run", "--local", "deploy", "--dry-run"],
            cwd=self.root,
            check=False,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(passed.returncode, 0, passed.stderr)
        result = dry("child")
        self.assertIn(b"cannot cross processes", result.stderr)
        self.assertFalse((self.root / "deployed").exists())

    def test_worker_and_deferred_bounds(self):
        from concurrent.futures import ThreadPoolExecutor

        @hug.effects()
        def pool():
            with ThreadPoolExecutor() as executor:
                return executor.submit(
                    hug.effect_worker(self.app.send_email), "no"
                ).result()

        with self.assertRaisesRegex(hug.EffectError, "Undeclared"):
            pool()

        async def late():
            self.app.send_email("no")

        with self.assertRaisesRegex(hug.EffectError, "eager"):
            hug.effects()(lambda: late())()
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_revision_and_nested_policy(self):
        state = ["1"]

        def decide(intent):
            state[0] = "2"
            return intent.approve()

        with hug.effect_policy(
            **{**WHO, "revision": lambda: state[0]}, authorize=decide
        ):
            with (
                self.assertRaises(hug.EffectError),
                hug.effect_policy(**WHO, authorize=lambda i: i.approve()),
            ):
                pass
            with self.assertRaisesRegex(hug.EffectError, "Revision changed"):
                self.app.checkout(120)
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_audit_failure(self):
        def broken(item):
            if item["status"] in ("uncertain", "completed", "failed"):
                raise OSError("private")

        def lost(cents):
            raise hug.use.OutcomeUnknown("lost")

        with hug.effect_policy(
            **WHO, authorize=lambda i: i.approve(), audit=broken
        ) as events:
            with self.assertRaisesRegex(hug.EffectError, "completed but audit failed"):
                self.app.checkout(125)
            self.assertEqual(events[-1]["status"], "completed")
            with (
                hug.handle({self.app.charge_card: lost}),
                self.assertRaises(hug.use.OutcomeUnknown),
            ):
                self.app.checkout(125)
            self.assertEqual(events[-1]["status"], "uncertain")

    def test_read_and_background(self):
        routes = hug.Group()
        operation = self.app.send_email

        @routes.get("/unsafe")
        def unsafe() -> bool:
            return operation("no")

        closed = threading.Event()

        async def later():
            try:
                operation("no")
            finally:
                closed.set()

        @routes.post("/background")
        @hug.effects()
        def launch() -> hug.Response[int]:
            return hug.Response(1, background=later)

        with hug.TestClient(routes) as client:
            self.assertEqual(client.get("/unsafe").status_code, 500)
            self.assertEqual(client.post("/background", json={}).status_code, 200)
            self.assertTrue(closed.wait(3))
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_read_boundaries(self):
        from collections.abc import Iterator

        routes = hug.Group()
        seen = []

        def probe(source):
            seen.append(source)
            try:
                self.app.send_email(source)
            except hug.EffectError:
                return True
            return False

        def provide(request):
            return probe("provider")

        def check(**kwargs):
            if not probe("requires"):
                return "refused"
            return None

        @routes.get("/provided", provide={"_safe": provide})
        def provided(*, _safe) -> bool:
            return _safe

        @routes.get("/checked", requires=check)
        def checked() -> bool:
            return True

        @routes.stream("/stream")
        def stream() -> Iterator[bool]:
            yield probe("stream")

        with hug.TestClient(routes) as client:
            for url in ("/provided", "/checked", "/stream"):
                self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(seen, ["provider", "requires", "stream"])
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_nested_defaults_and_lazy_results(self):
        @hug.effects(
            self.app.charge_card,
            self.app.send_email,
            policy=lambda: hug.effect_policy(**WHO, authorize=lambda i: i.approve()),
        )
        def outer():
            return self.app.checkout(900)

        with self.assertRaisesRegex(hug.EffectError, "Conflicting"):
            outer()
        with self.assertRaisesRegex(hug.EffectError, "eager"):
            hug.effects()(lambda: map(self.app.send_email, ["no"]))()

        @hug.effects()
        async def escape():
            return (self.app.send_email(v) for v in ["no"])

        with self.assertRaisesRegex(hug.EffectError, "eager"):
            asyncio.run(escape())
        self.assertFalse((self.root / "demo.sqlite3").exists())

    def test_protected_form_identity_is_read_only(self):
        (self.root / "protected.py").write_text("""import app
import hug
from pathlib import Path

def who(request):
    try:
        app.send_email("no")
    except hug.EffectError:
        Path("refused").touch()
    return "Ada"

@hug.ui("/form",provide={"_actor":who})
def submit(cents:int,*,_actor)->str:
    return app.checkout(cents)
""")
        with server(self.root, "protected.py", dev=True) as host:
            self.assertEqual(api_request(host, "/form", Authorization="demo")[0], 200)
            self.assertTrue((self.root / "refused").exists())
            self.assertFalse((self.root / "demo.sqlite3").exists())

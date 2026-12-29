import asyncio
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import hug

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/managed_effects"
WHO = dict(actor="Ada", destination="journal", revision="v1")


class Checkout(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(EXAMPLE, self.root, dirs_exist_ok=True)
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        for name in ("app", "gateway"):
            sys.modules.pop(name, None)
        import app

        self.app = app

    def test_checkout(self):
        self.assertIn("demo-1", self.app.checkout(100))
        outbox = []
        with hug.handle(
            charge_card=lambda n: "fake", send_email=lambda r: not outbox.append(r)
        ):
            self.assertIn("fake", self.app.checkout(100))
            self.assertEqual(outbox, ["fake"])
            with hug.handle({self.app.charge_card: lambda n: True}):
                with self.assertRaises(hug.EffectError):
                    self.app.checkout(100)
            with self.assertRaises(hug.EffectError):
                self.app.checkout(True)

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
        ):
            with self.assertRaises(OSError):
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
            endpoint = "%s:%s" % listener.getsockname()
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

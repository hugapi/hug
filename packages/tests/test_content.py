"""Present content without calling readers, following links or showing their arguments."""

import asyncio
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from importlib.util import find_spec

import hug


@hug.ensure(lambda result: result == "Orders")
def read():
    return hug.heading("Orders")


@dataclass
class Account:
    name: str
    _token: str


@dataclass
class Internal(Account):
    cost: int


@hug.local
@hug.ensure(lambda result: result == {"name": "Ada"})
def account() -> Account:
    return Internal("Ada", "private", 73)


class Content(unittest.TestCase):
    def test_text(self):
        def target():
            self.fail("a link must not run a handler")

        self.assertEqual(str(read()), "Orders")
        self.assertEqual(str(hug.text("Two")), "Two")
        self.assertEqual(str(hug.image("/map.png", alt="Map")), "Map")
        self.assertEqual(str(hug.image("/border.png", alt="")), "")
        self.assertEqual(str(hug.link("Map", "/map")), "Map (/map)")
        self.assertEqual(str(hug.link("Map", target, code="private")), "Map")
        with self.assertRaises(ValueError):
            hug.heading(" ")

    @unittest.skipUnless(find_spec("_hug_cli"), "needs hug-cli")
    def test_command(self):
        output = io.StringIO()
        with redirect_stdout(output):
            hug.Command(read, result="print").main([])
        self.assertEqual(output.getvalue(), "Orders\n")
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(hug.Command(account, result="print").main([]), 0)
        self.assertEqual(output.getvalue(), "{'name': 'Ada'}\n")

    @unittest.skipUnless(find_spec("_hug_tui"), "needs hug-tui")
    def test_form(self):
        from hug._tui_form import Form

        self.assertEqual(Form(read).answer(), "Orders")
        self.assertIn("Ada", Form(account).answer())

    @unittest.skipUnless(find_spec("_hug_mcp") or find_spec("mcp"), "needs MCP")
    def test_tool(self):
        app = hug.MCP("shop")
        app.tool()(read)
        app.tool()(account)

        async def run():
            async with hug.MCPClient(app) as client:
                reply = await client.call_tool("account", {})
                self.assertIn("Ada", str(reply.content))
                self.assertNotIn("private", str(reply.content))
                return await client.call_tool("read", {})

        result = asyncio.run(run())
        (part,) = result.content
        self.assertEqual(
            part["text"] if isinstance(part, dict) else part.text, "Orders"
        )

    @unittest.skipUnless(find_spec("_hug_http") or find_spec("_hug_dev"), "needs HTTP")
    def test_http(self):
        app = hug.Group()
        calls = []

        app.get("/account")(account)

        @app.get("/dictionary")
        @hug.ensure(lambda result: result == {"ok": 1})
        def dictionary():
            return {"ok": 1, "_secret": "private"}

        @app.get("/declared-heading")
        @hug.ensure(lambda result: result == "Orders")
        def declared_heading() -> type(hug.heading("Orders")):
            return hug.heading("Orders")

        @app.get("/withheld")
        @hug.ensure(lambda result: result == hug.heading("Orders"))
        def withheld():
            return hug.heading("Orders")

        @app.get("/content")
        @hug.ensure(lambda result: result == "Café <b>")
        def content():
            calls.append("content")
            return hug.heading("Café <b>")

        @app.get("/denied", requires=lambda: False)
        def denied():
            calls.append("denied")
            return hug.text("Private")

        @app.get("/nested")
        def nested():
            return {"label": hug.text("Orders")}

        @app.get("/ordinary")
        def ordinary():
            return "Orders"

        @app.get("/typed")
        def typed() -> str:
            return "Orders"

        @app.get("/image")
        def image():
            return hug.image("/private", alt="Map")

        @app.get("/empty")
        def empty():
            return hug.image("/border", alt="")

        paths = app.openapi()["paths"]
        self.assertEqual(calls, [])

        def media(path):
            return paths[path]["get"]["responses"]["200"]["content"]

        self.assertEqual(media("/content")["text/plain"]["schema"], {"type": "string"})
        self.assertEqual(set(media("/typed")), {"application/json"})
        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/account").json(), {"name": "Ada"})
            self.assertEqual(client.get("/dictionary").json(), {"ok": 1})
            with redirect_stderr(io.StringIO()):
                self.assertEqual(client.get("/declared-heading").status_code, 500)
                self.assertEqual(client.get("/withheld").status_code, 500)
            refused = client.get("/denied")
            self.assertEqual(refused.status_code, 403)
            self.assertNotIn(b"Private", refused.content)
            for path, body in (
                ("/content", "Café <b>"),
                ("/image", "Map"),
                ("/empty", ""),
            ):
                answer = client.get(path)
                self.assertEqual(answer.status_code, 200)
                self.assertEqual(
                    answer.headers["content-type"], "text/plain; charset=utf-8"
                )
                self.assertEqual(answer.content, body.encode())
            for path in ("/ordinary", "/typed", "/nested"):
                answer = client.get(path)
                self.assertEqual(answer.headers["content-type"], "application/json")
                if path == "/nested":
                    self.assertEqual(answer.json()["label"]["value"], "Orders")
                else:
                    self.assertEqual(answer.json(), "Orders")
        self.assertEqual(calls, ["content"])

    @unittest.skipUnless(find_spec("_hug_dev"), "needs hug-dev")
    def test_explicit_output_wins(self):
        app = hug.Group()

        @app.get("/formatted", output=lambda value: "Custom " + value["value"])
        def formatted():
            return hug.heading("Books")

        @app.get("/explicit")
        def explicit():
            return hug.Response("Books", media_type="text/html")

        @app.get("/declared", media_type="application/json")
        def declared():
            return hug.heading("Books")

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/formatted").content, b"Custom Books")
            self.assertEqual(
                client.get("/explicit").headers["content-type"], "text/html"
            )
            self.assertEqual(client.get("/declared").json()["value"], "Books")
        paths = app.openapi()["paths"]
        for route in ("/formatted", "/declared"):
            self.assertNotIn(
                "text/plain", paths[route]["get"]["responses"]["200"]["content"]
            )

    @unittest.skipUnless(find_spec("_hug_dev"), "needs hug-dev")
    def test_page_never_runs_a_reader(self):
        def orders():
            self.fail("a fallback must not execute a table reader")

        page = hug.column(read(), hug.table(orders, columns=["name"]), hug.text("End"))
        self.assertEqual(str(page), "Orders\nTable: name\nEnd")


if __name__ == "__main__":
    unittest.main()

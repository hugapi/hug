"""Compare real adapters with import-free review of the same source."""

import asyncio
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_preview import offline, preview
from test_runtime import HUG, api_request, server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/composition"
ARTICLE = (EXAMPLES / "articles.py").read_text()
REGISTRATIONS = """@hug.cli()
@hug.post("/comments")
@hug.ui()
@hug.web()
@hug.tui()
@hug.mcp()
"""


class Interfaces(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.app.write_text(ARTICLE)

    def cli(self, *args, static=False, ok=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            check=False,
            env=offline() if static else None,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode == 0, ok, result)
        return result.stdout if ok else result.stderr

    def test_review_before_import(self):
        self.app.write_text("raise RuntimeError('never import')\n" + ARTICLE)
        data = json.loads(self.cli("inspect", "app.py:comments", "--json", static=True))
        self.assertEqual(data["signature"], "(article: Article) -> str")
        self.assertTrue(data["composition"]["local"])
        self.assertIn("article_id: int", data["composition"]["hug_signature"])
        self.assertEqual([f["name"] for f in data["fields"]], ["article_id"])
        report = self.cli("check", "--strict", "app.py", static=True)
        self.assertIn("comments.article <- load_article", report)
        checked = json.loads(self.cli("check", "app.py", "--json", static=True))
        (review,) = checked["compositions"]
        self.assertEqual(review["signature"], data["signature"])
        self.assertEqual(review["composition"], data["composition"])
        self.assertIn(
            "--article-id",
            self.cli("completion", "--", "run", "app.py:comments", "--a", static=True),
        )
        self.cli("docs", ".", "--build", "site", static=True)
        page = (self.root / "site/reference/app/comments/index.html").read_text()
        self.assertIn("Hug signature", page)
        self.assertIn("article_id", page)
        with preview(self.root, "web", "--preview", "app.py:comments") as get:
            html = get()[1]
            for detail in (
                "article_id",
                "article: Article",
                "local: true",
                "load_article",
                "Hug: comments",
            ):
                self.assertIn(detail, html)
        for surface in ("run", "serve", "ui", "web", "tui", "mcp"):
            self.assertIn("article_id", self.cli(surface, "app.py", "--preview"))

    def test_unresolved_review(self):
        self.app.write_text(ARTICLE.replace("article=load_article", "article=unknown"))
        review = json.loads(self.cli("check", "app.py", "--json", static=True))
        self.assertIn(
            "unresolved", review["compositions"][0]["composition"]["unresolved"]
        )
        self.assertIn(
            "HUG-COMPOSE-001",
            self.cli("check", "--strict", "app.py", ok=False, static=True),
        )

    def test_discovery_and_wire(self):
        for decorators in ("", REGISTRATIONS):
            self.app.write_text(
                ARTICLE.replace("@hug.managed()", decorators + "@hug.managed()")
            )
            discovery = json.loads(self.cli("inspect", ".", "--discovery", "--json"))
            for surface in discovery["modules"][0]["interfaces"].values():
                self.assertEqual(
                    [e["name"].strip("/") for e in surface["entries"]], ["comments"]
                )
            for args in (("app.py", "comments"), (".", "app", "comments")):
                self.assertEqual(
                    self.cli("run", *args, "--article-id", "42").strip(),
                    "Comments for article 42",
                )
            with server(self.root, "app.py", api=True) as host:
                schema = json.loads(api_request(host, "/openapi.json")[1])
                post = schema["paths"]["/comments"]["post"]
                inputs = post["requestBody"]["content"]["application/json"]["schema"]
                self.assertEqual(list(inputs["properties"]), ["article_id"])
                self.assertEqual(
                    api_request(host, "/comments", '{"article":{}}')[0], 400
                )
                self.assertEqual(
                    api_request(host, "/comments", '{"article_id":42}'),
                    (200, b'"Comments for article 42"'),
                )

    def test_nested_and_drift(self):
        self.app.write_text((EXAMPLES / "journey.py").read_text())
        args = (
            "run",
            "app.py",
            "journey",
            "--from-code",
            "1",
            "--to-code",
            "2",
            "--to-country",
            "CA",
        )
        self.assertEqual(self.cli(*args).strip(), "Portland, US to Vancouver, CA")
        self.app.write_text(self.app.read_text() + "\njourney.__hug_inject__ = {}\n")
        self.assertIn("inject", self.cli(*args, ok=False))

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise(target, name):
            params = StdioServerParameters(
                command=str(HUG), args=["mcp", target], cwd=self.root
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(tool.name, name)
                self.assertEqual(list(tool.inputSchema["properties"]), ["article_id"])
                self.assertTrue((await client.call_tool(name, {"article": {}})).isError)
                reply = await client.call_tool(name, {"article_id": 42})
                self.assertEqual(
                    reply.structuredContent, {"result": "Comments for article 42"}
                )

        asyncio.run(exercise("app.py", "comments"))
        self.app.write_text(
            ARTICLE.replace("@hug.managed()", REGISTRATIONS + "@hug.managed()")
        )
        asyncio.run(exercise(".", "app_comments"))

    def test_remote_inventory(self):
        self.app.write_text((EXAMPLES / "inventory.py").read_text())
        shutil.copy(EXAMPLES / "catalog.pyi", self.root)
        backend = self.root / "backend.py"
        backend.write_text("""import hug
from pathlib import Path

@hug.post("/get_product")
def get_product(product: int) -> int:
    with Path("calls").open("a") as log:
        print(product, file=log)
    return 12
""")
        with server(self.root, "backend.py", api=True) as host:
            (self.root / "services.toml").write_text(
                f'[services.inventory]\ntransport="http"\nurl="http://{host}"\ninterface="catalog.pyi"\n'
            )
            self.cli("inspect", "app.py:availability", "--json", static=True)
            self.cli("mcp", "app.py", "--preview")
            self.cli("run", "app.py", "availability", "--help")
            self.assertFalse((self.root / "calls").exists())
            self.assertEqual(
                self.cli("run", "app.py", "availability", "--product", "42").strip(),
                "12 available",
            )
            self.assertEqual((self.root / "calls").read_text(), "42\n")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_resize(self):
        from io import BytesIO

        from PIL import Image

        import hug
        from hug import _worker

        data = BytesIO()
        Image.new("RGB", (2, 3), "red").save(data, "PNG")
        self.app.write_text((EXAMPLES / "resize.py").read_text())
        module = _worker._load(self.app)
        self.assertIn(
            "10 × 10", hug.call(module.resize, png=data.getvalue(), size="10")
        )

    def test_adjacent_types_and_clients(self):
        import hug
        from hug import _worker

        self.app.write_text("""import hug

def load(number) -> str:
    return str(number)

@hug.post("/read")
@hug.inject(item=load)
def read(item: str) -> str:
    return item
""")
        self.app.with_suffix(".pyi").write_text("def load(number: int) -> str: ...\n")
        data = json.loads(self.cli("inspect", "app.py:read", "--json", static=True))
        self.assertEqual(data["fields"][0]["type_source"], "adjacent")
        self.assertIn("number: int", data["composition"]["hug_signature"])
        module = _worker._load(self.app)
        with hug.use.Local(module) as client:
            self.assertEqual(client.read(number=42), "42")
            with self.assertRaises(TypeError):
                client.read(item="spoof")

    def test_changed_loader_annotation_is_refused(self):
        self.app.write_text(
            ARTICLE + '\nload_article.__annotations__["article_id"] = str\n'
        )
        self.assertIn(
            "composition changed",
            self.cli("run", "app.py", "comments", "--article-id", "oops", ok=False),
        )

    def test_effect_review(self):
        self.app.write_text("""import hug
@hug.effect(kind="read")
def fetch(code: int) -> str: ...
def load(code: int) -> str:
    return fetch(code)
@hug.effects(fetch)
@hug.inject(item=load)
def show(item: str) -> str:
    return item
""")
        report = json.loads(self.cli("inspect", "show", "--effects", "--json"))
        self.assertEqual(report["declared"][0]["operation"], "app.fetch")
        self.assertEqual(report["inferred"][0]["operation"], "app.fetch")
        self.assertIn("app.load", report["inferred"][0]["via"])

    @unittest.skipUnless(importlib.util.find_spec("mypy"), "requires mypy")
    def test_editor_contract(self):
        shutil.copy(EXAMPLES / "catalog.pyi", self.root)
        shutil.copy(EXAMPLES / "inventory.py", self.root)
        self.app.write_text(ARTICLE.replace("@hug.managed()", ""))
        client = self.root / "client.py"
        client.write_text(
            "from app import Article, comments\nimport catalog\nmessage: str = comments(Article(42))\ncount: int = catalog.get_product(42)\n"
        )

        def check():
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "mypy",
                    "--no-incremental",
                    "client.py",
                    "inventory.py",
                ],
                cwd=self.root,
                check=False,
                text=True,
                capture_output=True,
                timeout=60,
            )

        good = check()
        self.assertEqual(good.returncode, 0, good.stdout)
        client.write_text(
            client.read_text() + 'comments(article_id=42)\ncatalog.get_product("42")\n'
        )
        bad = check()
        self.assertIn("article_id", bad.stdout)
        self.assertIn("incompatible type", bad.stdout)

    def test_group_command_with_private_default(self):
        for decorators in (
            "@api.cli()\n@hug.inject(s=load)",
            "@hug.inject(s=load)\n@api.cli()",
        ):
            self.app.write_text(f"""import hug
from pathlib import Path
def identify(request): return "trusted"
api = hug.Group("api", provide={{"_actor":identify}})
def load(x:int,*,_actor=None)->str:
    Path("loaded").touch()
    return str(_actor)
{decorators}
def show(s:str)->str: return s
hug.mount(api)
""")
            self.cli("run", "app.py", "api", "show", "--x", "3", ok=False)
            self.assertFalse((self.root / "loaded").exists())

    def test_authorized_page_form(self):
        import re

        from test_runtime import request

        self.app.write_text("""import hug
from pathlib import Path
def identify(request):
    if request.authorization!="test a": raise PermissionError
    return "trusted"
def load(message:str,*,_actor)->str:
    return _actor+" "+message
@hug.inject(item=load)
def save(item:str):
    Path("saved").write_text(item)
@hug.page("/",provide={"_actor":identify})
def home(*,_actor):
    return hug.column(hug.form(save))
""")
        with server(self.root, "app.py", dev=True) as host:
            status, cookie, page = request(host, Authorization="test a")
            self.assertEqual(status, 200)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, _ = request(
                host,
                {"_hug_form": "save", "_hug_csrf": token, "message": "hello"},
                Cookie=cookie.split(";")[0],
                Authorization="test a",
            )
            self.assertEqual(status, 303)
            self.assertEqual((self.root / "saved").read_text(), "trusted hello")

    def test_mixed_steps_keep_sync_work_off_loop(self):
        self.app.write_text("""import asyncio
import hug
def load(x:int)->str:
    return asyncio.run(asyncio.sleep(0,result=str(x)))
@hug.inject(s=load)
async def upper(s:str)->str: return s.upper()
@hug.post("/show")
@hug.inject(item=upper)
def show(item:str)->str:
    return asyncio.run(asyncio.sleep(0,result=item))
""")
        with server(self.root, "app.py", api=True) as host:
            status, body = api_request(host, "/show", '{"x":3}')[:2]
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), "3")

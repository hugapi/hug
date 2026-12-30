"""Mounted and standalone contracts, metadata, and response composition."""

import importlib.util
import sys
import tempfile
import unittest
from dataclasses import dataclass
from http.client import HTTPConnection
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import hug
from hug.asgi import Application
from test_runtime import server

INVENTORY = Path(__file__).resolve().parents[1] / "examples/inventory"
STARLETTE = importlib.util.find_spec("starlette") and (
    importlib.util.find_spec("httpx") or importlib.util.find_spec("httpx2")
)


@dataclass
class Stock:
    sku: int
    count: int
    _owner: str


class HTTPContracts(unittest.TestCase):
    @unittest.skipUnless(STARLETTE, "requires Starlette and its test client")
    def test_starlette_lifespan_errors_reach_context_manager(self):
        import subprocess

        code = """
from starlette.testclient import TestClient
import hug
from hug.asgi import Application
for phase in ("startup","shutdown"):
    app=hug.Group()
    @app.get("/ready")
    def ready()->bool:
        return True
    @app.lifespan
    def resource():
        if phase=="startup":
            raise RuntimeError("private")
        yield
        raise RuntimeError("private")
    entered=False
    try:
        with TestClient(Application(app,host="testserver")):
            entered=True
    except RuntimeError as exc:
        assert "private" not in str(exc)
        assert entered == (phase=="shutdown")
    else:
        raise AssertionError(phase)
"""
        subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=10)

    def test_automatic_heads_respect_versions_opt_out_and_explicit_routes(self):
        app = hug.Group(auto_head=True)
        calls = []

        @app.get("/item/{sku}", versions=2, operation_id="read")
        def read(sku: int) -> int:
            calls.append(sku)
            return sku

        @app.get("/expensive", auto_head=False)
        def expensive():
            raise AssertionError

        @app.get("/custom")
        def custom():
            raise AssertionError

        @app.head("/custom", status=204)
        def explicit() -> None:
            calls.append("explicit")

        doc = hug.openapi(app)
        head = doc["paths"]["/v2/item/{sku}"]["head"]
        self.assertNotEqual(head["operationId"], "read")
        self.assertNotIn("content", head["responses"]["200"])
        self.assertNotIn("head", doc["paths"]["/expensive"])
        self.assertEqual(calls, [])
        with hug.TestClient(app, default_version=2) as client:
            response = client.head("/item/7")
            self.assertEqual((response.status_code, response.content), (200, b""))
            self.assertEqual(client.head("/expensive").status_code, 405)
            self.assertEqual(client.head("/custom").status_code, 204)
        self.assertEqual(calls, [7, "explicit"])

    def test_unpublished_explicit_head_shadows_automatic_head(self):
        module = ModuleType("head_app")
        exec(  # noqa: S102 - isolated registration fixture
            """import hug
app = hug.Group(auto_head=True)
@app.get("/item")
def read() -> int:
    return 1
hug.mount(app)
@hug.head("/item", status=204)
def inspect_item() -> None:
    pass
""",
            vars(module),
        )
        with hug.TestClient(module) as client:
            self.assertEqual(client.head("/item").status_code, 204)
            doc = client.get("/openapi.json").json()
            self.assertEqual(list(doc["paths"]["/item"]), ["get"])

    def test_request_checks_see_head_and_declared_header_lists(self):
        seen = []

        def permit(request):
            seen.append((request.method, request.get_header("X-Color")))
            return request.method == "GET"

        app = hug.Group(requires=permit, auto_head=True)

        @app.get("/items", inputs={"colors": ("header", "X-Color")})
        def items(colors: list[str]) -> list[str]:
            return colors

        headers = [("X-Color", "red"), ("x-color", "blue")]
        with hug.TestClient(app) as client:
            self.assertEqual(
                client.get("/items", headers=headers).json(), ["red", "blue"]
            )
            self.assertEqual(client.head("/items", headers=headers).status_code, 403)
            self.assertEqual(
                client.get(
                    "/items", headers=headers + [("X-One", "a"), ("X-One", "b")]
                ).status_code,
                400,
            )
        self.assertEqual(seen, [("GET", "red, blue"), ("HEAD", "red, blue")])

    def test_middleware_combines_only_declared_header_lists(self):
        module = ModuleType("header_list_app")
        with patch.dict(sys.modules, {module.__name__: module}):
            exec(  # noqa: S102 - isolated registration fixture
                """import hug
values = []
@hug.request_middleware()
def record(request):
    values.append(request.get_header("X-Color"))
@hug.get("/items/{sku}", inputs={"colors": ("header", "X-Color")})
def read(sku:int, colors:list[str]) -> list[str]:
    return colors
""",
                vars(module),
            )
            with hug.TestClient(module) as client:
                headers = [("X-Color", "red"), ("X-Color", "blue")]
                self.assertEqual(
                    client.get("/items/7", headers=headers).json(), ["red", "blue"]
                )
                self.assertEqual(client.get("/other", headers=headers).status_code, 400)
                duplicates = [("Authorization", "a"), ("Authorization", "b")]
                self.assertEqual(
                    client.get("/items/7", headers=headers + duplicates).status_code,
                    400,
                )
                self.assertEqual(module.values, ["red, blue"])

    def test_metadata_is_explicit_and_narrowed_models_remain_narrow(self):
        event = {
            "post": {
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/Stock"}
                        }
                    }
                },
                "responses": {"200": {"description": "Delivered"}},
            }
        }
        app = hug.Group(
            schemas={"Stock": Stock},
            webhooks={"updated": event},
            openapi_extra={"x-category": "inventory"},
        )

        @app.post(
            "/stock",
            callbacks={"updated": {"{$request.body#/url}": event}},
            openapi_extra={"x-owner": "warehouse"},
            request_examples={"local": {"sku": 7, "url": "/event"}},
            response_examples={"sample": {"sku": 7, "count": 2}},
        )
        def stock(sku: int, url: str) -> Stock:
            raise AssertionError("documentation must never invoke a handler")

        @app.get("/limited", include=("sku",))
        def limited() -> Stock:
            return Stock(7, 1, "staff")

        event.clear()
        doc = hug.openapi(app)
        self.assertEqual(doc["x-category"], "inventory")
        operation = doc["paths"]["/stock"]["post"]
        self.assertEqual(operation["x-owner"], "warehouse")
        self.assertEqual(
            operation["callbacks"]["updated"]["{$request.body#/url}"],
            doc["webhooks"]["updated"],
        )
        media = operation["responses"]["200"]["content"]["application/json"]
        self.assertEqual(media["schema"], {"$ref": "#/components/schemas/Stock"})
        self.assertEqual(media["examples"]["sample"]["value"]["count"], 2)
        self.assertNotIn("_owner", doc["components"]["schemas"]["Stock"]["properties"])
        limited_media = doc["paths"]["/limited"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]
        self.assertEqual(list(limited_media["schema"]["properties"]), ["sku"])
        if importlib.util.find_spec("openapi_spec_validator"):
            from openapi_spec_validator import validate

            validate(doc)
        doc["webhooks"].clear()
        with hug.TestClient(app) as client:
            published = client.get("/openapi.json").json()
            self.assertIn("post", published["webhooks"]["updated"])
            self.assertEqual(client.get("/limited").json(), {"sku": 7})
        for extra in ({"security": []}, {"x-hug-effects": []}):
            with self.assertRaises(ValueError):
                app.get("/bad", openapi_extra=extra)

    def test_cookies_and_repeated_headers(self):
        app = hug.Group()

        @app.get("/visit", auto_head=True)
        def visit() -> hug.Response[str]:
            response = hug.Response("ok", headers={"X-Tag": "first"})
            response.append_header("X-Tag", "second")
            response.set_cookie("__Host-theme", "dark", secure=True, httponly=True)
            response.delete_cookie("old")
            return response

        with hug.TestClient(app) as client:
            for response in (client.get("/visit"), client.head("/visit")):
                self.assertEqual(response.headers.get_all("X-Tag"), ["first", "second"])
                first, last = response.headers.get_all("Set-Cookie")
                self.assertIn("__Host-theme=dark", first)
                self.assertIn("HttpOnly", first)
                self.assertIn("Secure", first)
                self.assertIn("Max-Age=0", last)
        response = hug.Response("ok")
        for name, value in (
            ("Content-Length", "1"),
            ("Location", "/"),
            ("Set-Cookie", "x\ry"),
        ):
            with self.assertRaises(ValueError):
                response.append_header(name, value)
        for opts in ({"domain": "a;b"}, {"samesite": "none"}, {"path": "/\n"}):
            with self.assertRaises(ValueError):
                response.set_cookie("color", "red", **opts)

    def test_native_head_and_cookie_field_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                """import hug
def permit(request):
    return request.method == request.get_header("X-Method") and request.get_header("X-Color") == "red, blue"
app = hug.Group(auto_head=True, requires=permit)
@app.get("/cookies", inputs={"colors": ("header", "X-Color")})
def read(colors: list[str]) -> hug.Response[str]:
    assert colors == ["red", "blue"]
    response = hug.Response("ready")
    response.set_cookie("color", "red")
    response.set_cookie("quantity", "3")
    return response
hug.mount(app)
""",
                encoding="utf-8",
            )
            with server(root, "app.py", api=True) as host:
                connection = HTTPConnection(host, timeout=5)
                self.addCleanup(connection.close)
                for method in ("HEAD", "GET"):
                    connection.putrequest(method, "/cookies")
                    connection.putheader("X-Method", method)
                    connection.putheader("X-Color", "red")
                    connection.putheader("X-Color", "blue")
                    connection.endheaders()
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(len(response.headers.get_all("Set-Cookie")), 2)
                    self.assertEqual(
                        response.read(), b"" if method == "HEAD" else b'"ready"'
                    )

    def test_provider_and_handler_share_ordered_tasks(self):
        calls = []
        app = hug.Group()

        @hug.provider(scope="request")
        def tasks(request):
            pending = hug.BackgroundTasks()
            pending.add_task(calls.append, 1)
            return pending

        async def finish(*, number):
            calls.append(number)

        @app.get("/jobs", provide={"_tasks": tasks})
        def work(*, _tasks) -> hug.Response[int]:
            _tasks.add_task(finish, number=2)
            return hug.Response(1, background=_tasks)

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/jobs").json(), 1)
        self.assertEqual(calls, [1, 2])

    def test_unknown_override_fails_before_startup(self):
        app = hug.Group()

        def unrelated(request):
            raise AssertionError

        @app.get("/items")
        def items() -> int:
            raise AssertionError

        with (
            self.assertRaisesRegex(
                ValueError, "Unused TestClient overrides: unrelated"
            ),
            hug.TestClient(app, overrides={unrelated: lambda: 5}),
        ):
            self.fail("an override must select an active dependency")

    def test_invalid_configuration(self):
        for headers in (["*"], ["x\rheader"], ["X,Other"]):
            with self.assertRaises(ValueError):
                hug.middleware.CORSMiddleware(
                    None, allow_origins=["http://test"], allow_headers=headers
                )
        with self.assertRaises(ValueError):
            Application(hug.Group(), host="testserver", scheme="ftp")

    @unittest.skipUnless(STARLETTE, "requires Starlette and its test client")
    def test_mounted_inventory_and_preflight(self):
        from starlette.testclient import TestClient

        spec = importlib.util.spec_from_file_location(
            "mounted_inventory", INVENTORY / "mounted.py"
        )
        module = importlib.util.module_from_spec(spec)
        with (
            patch.dict(sys.modules, {spec.name: module}),
            patch.object(sys, "path", [str(INVENTORY), *sys.path]),
        ):
            spec.loader.exec_module(module)
            with TestClient(module.app, base_url="http://127.0.0.1:8000") as client:
                path = "/tools/inventory/import"
                self.assertEqual(client.get("/docs").status_code, 404)
                self.assertIn("/tools/openapi.json", client.get("/tools/docs").text)
                doc = client.get("/tools/openapi.json").json()
                self.assertEqual(doc["servers"], [{"url": "/tools"}])
                operation = doc["paths"]["/inventory/import"]["post"]
                self.assertIn(
                    "multipart/form-data", operation["requestBody"]["content"]
                )
                self.assertEqual(operation["security"], [{"Bearer": []}])
                cors = {
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "POST",
                }
                ask = "Access-Control-Request-Headers"
                denied = client.options(path, headers={**cors, ask: "X-Unlisted"})
                self.assertEqual(denied.status_code, 403)
                ok = client.options(
                    path, headers={**cors, ask: "X-Trace, Authorization"}
                )
                self.assertEqual(ok.status_code, 204)
                self.assertEqual(
                    ok.headers["access-control-allow-headers"], "authorization, x-trace"
                )
                files = {"file": ("demo.csv", b"7,2\n8,3", "text/csv")}
                self.assertEqual(client.post(path, files=files).status_code, 401)
                headers = {
                    "Origin": cors["Origin"],
                    "Authorization": "Bearer demo",
                    "X-Trace": "abc",
                }
                result = client.post(path, headers=headers, files=files)
                self.assertEqual(result.json(), 2)
                self.assertEqual(
                    result.headers["access-control-expose-headers"], "x-imported"
                )
                self.assertEqual(result.headers["x-imported"], "2")
                invalid = client.post(
                    path, headers=headers, files={"file": ("bad.csv", b"9,4\n10,-1")}
                )
                self.assertEqual(invalid.status_code, 400)
                self.assertNotIn(9, module.stockroom)
                big = client.post(
                    path, headers=headers, files={"file": ("big.csv", b"x" * 131072)}
                )
                self.assertEqual(big.status_code, 413)
                self.assertEqual(
                    big.headers["access-control-allow-origin"], cors["Origin"]
                )

    @unittest.skipUnless(STARLETTE, "requires Starlette and its test client")
    def test_explicit_https_and_root_publish_the_same_group(self):
        from starlette.testclient import TestClient

        app = hug.Group(openapi_url="/spec")

        @app.get("/here")
        def here() -> hug.Response[str]:
            result = hug.Response("here")
            result.set_cookie("one", "1")
            result.set_cookie("two", "2")
            return result

        secure = Application(app, host="testserver", scheme="https")
        with TestClient(secure, base_url="https://testserver") as client:
            self.assertNotIn("servers", client.get("/spec").json())
            self.assertEqual(client.get("http://testserver/here").status_code, 403)
            result = client.get("/here", headers={"Origin": "https://testserver"})
            self.assertEqual(len(result.headers.get_list("set-cookie")), 2)
            self.assertEqual(
                client.get(
                    "/here", headers={"Origin": "http://testserver"}
                ).status_code,
                403,
            )

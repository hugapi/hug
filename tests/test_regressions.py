"""Compatibility and routing regressions for 2.7."""

from typing import Dict, List, Optional
import logging

import pytest
import hug


def test_generics_and_dict(hug_api):
    @hug.post("/values", api=hug_api)
    def values(ips: List[str], params: dict, name: Optional[str] = None) -> Dict[str, list]:
        return {"ips": ips, "params": params, "name": name}

    data = {"ips": ["localhost"], "params": {"a": 1}}
    assert hug.test.post(hug_api, "/values", body=data).data == dict(data, name=None)


def test_handler_type_error_called_once(hug_api):
    calls = []

    def convert(value, context):
        calls.append(value)
        raise TypeError("not valid")

    @hug.get("/check", api=hug_api)
    def check(x: convert):
        return x

    assert hug.test.get(hug_api, "/check", x="bad").data["errors"]["x"] == "not valid"
    assert calls == ["bad"]


def test_body_and_route_precedence(hug_api):
    @hug.post("/echo/{item}", api=hug_api, unpack_body=False)
    def echo(item, body, query):
        return [item, body, query]

    data = {"body": "nested", "item": "body", "query": "body"}
    result = hug.test.post(hug_api, "/echo/path", body=data, query="url", item="url")
    assert result.data == ["path", data, "url"]

    @hug.post("/all", api=hug_api)
    def all_fields(body):
        return body

    assert hug.test.post(hug_api, "/all", body=data).data == data
    result = hug.test.post(hug_api, "/all", body="{", headers={"Content-Type": "application/json"})
    assert result.status.startswith("400")


def test_raw_body(hug_api):
    @hug.post("/raw", api=hug_api, parse_body="raw")
    def raw(body):
        return body.decode()

    assert hug.test.post(hug_api, "/raw", body=b"raw data").data == "raw data"


def test_nested_directive(hug_api):
    @hug.directive(api=hug_api)
    def inner(**kwargs):
        return "inner"

    @hug.directive(api=hug_api)
    def outer(value: inner, **kwargs):
        return "outer " + value

    @hug.get("/nested", api=hug_api)
    def nested(result: outer):
        return result

    assert hug.test.get(hug_api, "/nested").data == "outer inner"


def test_typed_exception_preserves_body_and_identity(hug_api):
    class Failure(Exception):
        def __init__(self):
            self.info = "expected"

    @hug.exception(Failure, api=hug_api)
    def handler(exception: Failure, body):
        return [exception.info, body]

    @hug.post("/test", api=hug_api)
    def test():
        raise Failure()

    assert hug.test.post(hug_api, "/test", body={"key": 1}, exception="other").data == [
        "expected",
        {"key": 1},
    ]


def test_static_not_found(hug_api, tmp_path):
    @hug.not_found(api=hug_api)
    def missing(exception=None):
        return isinstance(exception, hug.HTTPNotFound)

    @hug.static("/", api=hug_api)
    def files():
        return [str(tmp_path)]

    response = hug.test.get(hug_api, "/missing")
    assert response.status.startswith("404")
    assert response.data is True


def test_extended_versions(hug_api):
    for version in (1, 2):
        child = hug.API()

        @hug.get("/profile/{name}", versions=version, api=child)
        def profile(name, api_version, registered=version):
            return [name, api_version, registered]

        hug_api.http.extend(child.http)
    client = hug.test.Client(hug_api)
    assert client.get("/v2/profile/v1music").data == ["v1music", 2, 2]
    assert client.get("/profile/abc", headers={"X-API-VERSION": "1"}).data == ["abc", 1, 1]
    assert client.get("/vbad/profile/abc").status.startswith("404")


def test_logging_and_aliases(hug_api, caplog):
    caplog.set_level(logging.INFO, logger="hug")
    hug_api.http.add_middleware(hug.middleware.LogMiddleware(exclude_methods=["GET"]))

    @hug.get_post("/test", prefixes="/api", include_base=False, api=hug_api)
    def endpoint():
        return "ok"

    client = hug.test.Client(hug_api)
    assert client.get("/test").status.startswith("404")
    assert client.get("/api/test").data == "ok"
    assert not caplog.records
    client.post("/api/test")
    assert len(caplog.records) == 2


def test_csv_switch(hug_api):
    hug_api.http.auto_parse_qs_csv = False

    @hug.get("/test", api=hug_api)
    def endpoint(data: hug.types.json, value):
        return [data, value]

    assert hug.test.get(hug_api, "/test", data="[1,2]", value="a,b").data == [[1, 2], "a,b"]


def test_openapi(hug_api):
    @hug.get("/items/{id}", versions=1, api=hug_api)
    def item(id: int, search: str = ""):
        """Look up an item."""
        return id

    @hug.post("/items", api=hug_api)
    def add(name: str, request):
        return name

    @hug.get("/internal", private=True, api=hug_api)
    def internal():
        pass

    spec = hug_api.http.openapi(title="Shop", version="2")
    assert set(spec["paths"]) == {"/v1/items/{id}", "/items"}
    params = spec["paths"]["/v1/items/{id}"]["get"]["parameters"]
    assert params[0]["schema"] == {"type": "integer"}
    assert params[1]["in"] == "query"
    post = spec["paths"]["/items"]["post"]
    assert post["requestBody"]["content"]["application/json"]["schema"]["required"] == ["name"]
    assert spec["info"] == {"title": "Shop", "version": "2"}


def test_empty_versioned_route(hug_api):
    @hug.get("/{key}", versions=1, api=hug_api)
    def get(key):
        return key

    assert hug.test.get(hug_api, "/v1").status.startswith("404")
    assert hug.test.get(hug_api, "/v1/foo").data == "foo"


def test_string_formatter(hug_api):
    @hug.format.content_type("text/plain")
    def plain(data):
        return str(data)

    @hug.get("/text", api=hug_api, output=plain)
    def text():
        return "café"

    assert hug.test.get(hug_api, "/text").data == "café"


def test_property_and_object_prefix(hug_api):
    @hug.object.urls(prefixes="/example", api=hug_api)
    class View:
        @property
        def should_not_run(self):
            raise RuntimeError()

        @hug.object.get("/item")
        def item(self):
            return "ok"

    assert hug.test.get(hug_api, "/example/item").data == "ok"


def test_cli_type_message(hug_api, capsys):
    @hug.type(extend=hug.types.text)
    def only_three(value):
        if value != "3":
            raise ValueError("Expected three")
        return value

    @hug.cli(api=hug_api)
    def cli(value: only_three):
        return value

    with pytest.raises(SystemExit):
        cli.interface.cli.parser.parse_args(["2"])
    assert "Expected three" in capsys.readouterr().err


def test_reusable_client_runs_startup_once(hug_api):
    calls = []
    hug_api.add_startup_handler(lambda api: calls.append(api))
    client = hug.test.Client(hug_api)
    client.get("/")
    client.get("/")
    hug_api.http.server()
    assert calls == [hug_api]


def test_repeated_delimited_query_values(hug_api):
    hug_api.http.auto_parse_qs_csv = False

    @hug.get("/numbers", api=hug_api)
    def numbers(values: hug.types.DelimitedList[int](split_repeated=True)):
        return values

    assert hug.test.get(hug_api, "/numbers", query_string="values=1%2C2&values=3,4").data == [
        1,
        2,
        3,
        4,
    ]


def test_development_reload(tmp_path, monkeypatch):
    import sys
    from types import ModuleType
    from hug.development_runner import _watch_files

    source = tmp_path / "watched.py"
    source.write_text("initial")
    module = ModuleType("watch_this_module")
    module.__file__ = str(source)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    changed = _watch_files(0)
    assert not changed()
    source.unlink()
    assert changed()


def test_marshmallow_return_docs(hug_api):
    from marshmallow import Schema, fields

    class Item(Schema):
        """Public item"""

        name = fields.String()

    @hug.get("/item", api=hug_api)
    def item() -> Item():
        return {"name": "book", "extra": "ignored"}

    assert hug.test.get(hug_api, "/item").data == {"name": "book"}
    assert (
        hug_api.http.documentation()["handlers"]["/item"]["GET"]["outputs"]["type"] == "Public item"
    )


def test_endpoint_stop_iteration(hug_api):
    @hug.get("/stop", api=hug_api)
    def stop():
        raise StopIteration()

    with pytest.raises(RuntimeError, match="StopIteration"):
        hug.test.get(hug_api, "/stop")


def test_cli_formatter_is_not_an_argument(hug_api):
    @hug.cli(api=hug_api, output=hug.output_format.json)
    def command(value):
        return {"result": value}

    assert "--output" not in command.interface.cli.parser.format_help()
    assert hug.test.cli(command, "sample") == {"result": "sample"}


def test_live_reload(tmp_path):
    import socket
    import subprocess
    import sys
    import time
    import requests

    path = tmp_path / "reload_demo.py"

    def write(value):
        path.write_text('import hug\n@hug.get("/value")\ndef value(): return {}\n'.format(value))

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    write(1)
    server = subprocess.Popen(
        [sys.executable, "-c", "import hug; hug.development_runner.hug.interface.cli()",
         "-f", str(path), "-p", port, "--host", "127.0.0.1"]
    )
    try:
        for expected in (1, 222):
            if expected == 222:
                write(expected)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                assert server.poll() is None
                try:
                    response = requests.get("http://127.0.0.1:" + port + "/value", timeout=1)
                    if response.status_code == 200 and response.json() == expected:
                        break
                except requests.ConnectionError:
                    pass
                time.sleep(0.2)
            else:
                pytest.fail("The server did not serve the expected revision")
    finally:
        server.terminate()
        server.wait(timeout=10)

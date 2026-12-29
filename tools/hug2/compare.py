"""Run trusted archived examples with network access disabled, under both interpreters."""

import ast
import base64
import hashlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BASE = "c588961850408aa1956296125e0132acd9fd84d7"
HERE = Path(__file__).resolve()
ADDITIONAL = {
    "authentication_login": "authentication",
    "sqlalchemy_create": "sqlalchemy_example/demo/app",
}
CASES = {
    "docker_compose_with_mongodb/app": [
        ("/", {}),
        ("/new", {"body": {"name": "fixture", "description": "sample"}}),
        ("/", {}),
    ],
    "secure_auth_with_db_example": [
        ("/api/get_api_key", {}),
        ("/api/job", {"job_id": "7"}),
        ("/api/job", {}),
        ("/api/job/7/", {}),
    ],
    "force_https": [("/my_endpoint", {})],
    "matplotlib/plot": [("/plot", {})],
    "smtp_envelope_example": [("/hello", {})],
    "use_socket": [("/get_time", {})],
    "docker_nginx/api/__main__": [("/", {}), ("/add", {"num": "2"}), ("/add", {})],
    "multiple_files/part_1": [("/part1", {})],
    "multiple_files/part_2": [("/part2", {})],
    "import_example/import_example_server": [("/hello", {})],
    "quick_server": [("/quick", {})],
    "pil_example/pill": [("/image.png", {})],
    "html_serve": [("/get/document", {})],
    "on_startup": [("/test", {})],
    "return_400": [("/only_positive", {"positive": -1})],
    "redirects": [("/redirect_set_variables", {"body": {"number": 3}})],
    "cli": [],
    "cli_multiple": [],
    "multi_file_cli/api": [],
    "multi_file_cli/sub_api": [],
    "authentication_login": [
        ("/token_generation", {"body": {"username": "sample", "password": "invalid"}})
    ],
    "sqlalchemy_create": [
        ("/create_user", {"body": {}}),
        ("/create_user2", {"body": {}}),
        ("/create_user", {"body": {}, "headers": {"Authorization": "Basic"}}),
        ("/create_user2", {"body": {}, "headers": {"Authorization": "Basic !!!"}}),
    ],
    "quick_start/first_step_1": [],
    "quick_start/first_step_2": [("/happy_birthday", {"name": "HUG", "age": "1"})],
    "quick_start/first_step_3": [("/happy_birthday", {"name": "HUG", "age": "1"})],
    "post_body_example": [("/post_here", {"body": {"one": "two"}})],
    "test_happy_birthday": [],
    "hello_world": [("/hello", {})],
    "unicode_output": [("/unicode_response", {})],
    "happy_birthday": [
        ("/happy_birthday", {"name": "HUG", "age": "1"}),
        ("/happy_birthday", {"name": "HUG", "age": "x"}),
    ],
    "write_once": [("/top_post", {})],
    "authentication": [
        ("/authenticated", {}),
        (
            "/authenticated",
            {"headers": {"Authorization": "fixture"}},
        ),
        ("/authenticated", {"headers": {"Authorization": "Basic YTpi"}}),
        ("/authenticated", {"headers": {"Authorization": "Basic %%%"}}),
        ("/key_authenticated", {}),
        ("/key_authenticated", {"headers": {"X-Api-Key": "invalid"}}),
        ("/token_authenticated", {}),
        ("/token_authenticated", {"headers": {"Authorization": "invalid"}}),
    ],
    "versioning": [
        ("/v1/echo", {"text": "hello"}),
        ("/v3/echo", {"text": "hello"}),
        ("/echo", {"text": "hello", "headers": {"X-API-Version": "2"}}),
        ("/echo", {"text": "hello", "api_version": "4"}),
        (
            "/v6/echo",
            {"text": "hello", "api_version": "6", "headers": {"X-API-Version": "6"}},
        ),
        ("/unversioned", {}),
    ],
    "file_upload_example": [
        (
            "/upload",
            {
                "headers": {"Content-Type": "multipart/form-data; boundary=demo"},
                "body": b'--demo\r\nContent-Disposition: form-data; name="sample"; filename="a"\r\nContent-Type: application/octet-stream\r\n\r\nabc\r\n--demo--\r\n',
            },
        )
    ],
    "image_serve": [("/image.png", {})],
    "cors_middleware": [("/demo", {"headers": {"Origin": "https://app.example"}})],
    "cors_per_route": [
        ("/cors_supported", {}),
        ("/cors_supported", {"headers": {"Origin": "https://example.org"}}),
    ],
    "override_404": [("/missing", {})],
    "sink_example": [("/all/hello", {})],
    "cli_object": [],
    "multiple_files/api": [("/part1", {})],
    "sqlalchemy_example/demo/app": [
        ("/hello", {}),
        ("/protected", {}),
        ("/hello2", {}),
    ],
    "marshmallow_example": [
        ("/dateadd", {"value": "2020-01-01T10:00:00", "addend": "1"})
    ],
    "static_serve": [("/static/a/hi.txt", {})],
    "streaming_movie_server/movie_server": [("/watch", {})],
}


def probe(key, old):
    if old:
        sys.path.insert(0, os.getcwd())
    import requests

    import hug

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            raise RuntimeError("external access disabled")

    sys.addaudithook(offline)
    if key == "exports":
        import inspect
        from importlib import metadata

        modules = public_names(Path(hug.__file__).resolve().parent, archive=old)
        lazy = []
        if not old:
            for name in ("input_format", "output_format", "middleware", "test", "use"):
                if name not in vars(hug) and getattr(hug, name, None) is not None:
                    lazy.append(name)
        return {
            "lazy": lazy,
            "modules": modules,
            "names": sorted(
                {n for n in dir(hug) if not n.startswith("_")}
                | set(getattr(hug, "__all__", ()))
            ),
            "dependencies": sorted(metadata.requires("hug") or [])
            if not old
            else ["falcon>=2,<5", "requests>=2.33"],
            "public_functions": sorted(
                n
                for n, f in vars(hug).items()
                if not n.startswith("_") and inspect.isfunction(f)
            ),
        }
    isolated = {
        "isolated_invalid_args": "test_validate_route_args_negative_case",
        "isolated_converter_errors": "test_extending_types_with_context_with_error_messages",
    }.get(key)
    if key == "type_suite" or isolated:
        import pytest

        class Observations:
            def __init__(self):
                self.tests = []

            def pytest_runtest_logreport(self, report):
                if report.when == "call":
                    self.tests.append([report.nodeid.split("::")[-1], report.outcome])
                elif report.failed:
                    raise RuntimeError("Archived fixture failed")

        test = Path("test_types.py")
        test.write_bytes(Path("tests/test_types.py").read_bytes())
        results = Observations()
        os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        # The archive repeats /hello and /check_the_types. Also run the
        # original error assertions without the preceding registrations.
        target = str(test) + (f"::{isolated}" if isolated else "")
        status = pytest.main(
            [
                "-o",
                "addopts=",
                "--import-mode=importlib",
                "-q",
                "-p",
                "no:cacheprovider",
                "--tb=no",
                target,
            ],
            plugins=[results],
        )
        if status not in (0, 1) or len(results.tests) != (1 if isolated else 37):
            raise RuntimeError("Incomplete archived type suite")
        return results.tests
    if key == "codecs":
        types = hug.types
        results = []
        for cast, value in [
            (types.Multiple[int](), ["1", "2"]),
            (types.json, ['["a"', '"b"]']),
            (types.multi(types.json, types.smart_boolean), "t"),
            (types.accept(int), "1"),
            (types.cut_off(3), "abcd"),
            (types.length(2, 3), 42),
            (types.length(1, 2), "hi"),
            (types.less_than(2), 2),
            (types.greater_than(1), "1"),
            (types.longer_than(1), "a"),
            (types.shorter_than(1), "b"),
            (types.InlineDictionary[str, int](), "x:3"),
        ]:
            try:
                results.append(cast(value))
            except ValueError as exc:
                results.append(["ValueError", str(exc)])
        return results
    if key == "middleware":
        events = []

        @hug.request_middleware()
        def before(request, response):
            events.append(["before", request.path, response.status])
            request.context["original"] = response
            response.set_header("X-Call", "start")

        @hug.response_middleware()
        def after(request, response, resource):
            events.append(
                [
                    "after",
                    response.status,
                    resource is not None,
                    response is request.context["original"],
                ]
            )
            response.set_header("X-After", response.get_header("X-Call"))
            return response

        @hug.middleware_class()
        class Tracking:
            def process_request(self, request, response):
                events.append(["class", response.get_header("X-Call")])

            def process_response(self, request, response, resource, req_succeeded):
                events.append(
                    ["result", response.status, req_succeeded, resource is not None]
                )
                response.set_header("X-Call", "done")

        @hug.reqresp_middleware()
        def around(request):
            events.append("open")
            response, resource = yield request
            events.append(["sent", response.status, resource is not None])
            yield response

        @hug.get("/item/{n}")
        def item(n: int):
            events.append("run")
            return n

        @hug.not_found()
        def missing():
            return "missing"

        observations = []
        for path in ["/item/2", "/item/bad", "/absent"]:
            response = hug.test.get(sys.modules[__name__], path)
            observations.append(
                [
                    response.status,
                    response.data,
                    response.headers_dict["X-Call"],
                    response.headers_dict["X-AFTER"],
                ]
            )
        return [observations, events]
    if key == "version_inputs":

        @hug.local(version=2)
        def local_version(hug_api_version):
            return hug_api_version

        @hug.get("/echo", versions=False)
        def plain(text):
            return ["plain", text]

        @hug.get("/echo", versions=range(1, 4))
        def numbered(text, api_version, hug_api_version):
            return [text, api_version, hug_api_version]

        @hug.get("/release", versions=(False, 2))
        def release(hug_api_version):
            return [hug_api_version]

        results = [local_version(), local_version(4)]
        for path, options in [
            ("/echo", {"text": "bare"}),
            ("/v1/echo", {"text": "url"}),
            ("/echo", {"text": "query", "api_version": 3}),
            ("/echo", {"text": "header", "headers": {"X-API-Version": "2"}}),
            ("/release", {}),
            ("/v2/release", {}),
        ]:
            reply = hug.test.get(sys.modules[__name__], path, **options)
            results.append([reply.status, reply.data])
        return results

    if key == "version_handlers":
        events = []

        @hug.exception(exceptions=(LookupError, ValueError), status="409 Conflict")
        def common(exception):
            events.append("common")
            return "common"

        @hug.exception(Exception, versions=(1, 2), status="400 Bad Request")
        def base(exception):
            events.append("base")
            return "base"

        @hug.exception(
            LookupError, versions=(1, 2), exclude=IndexError, status="410 Gone"
        )
        def specific(exception):
            events.append("specific")
            return "specific"

        @hug.not_found()
        def missing():
            return "missing"

        @hug.not_found(versions=(1, 2, 4))
        def version_missing(api_version):
            return ["missing", api_version]

        @hug.get("/fail", versions=range(1, 4))
        def fail(key: str):
            if key == "index":
                raise IndexError("private")
            raise KeyError("private")

        observations = []
        for path, params in [
            ("/v1/fail", {"key": "x"}),
            ("/v2/fail", {"key": "index"}),
            ("/v3/fail", {"key": "x"}),
            ("/fail", {"key": "x", "api_version": 1}),
            ("/v1/nothing", {}),
            ("/nothing", {"api_version": 2}),
            ("/nothing", {"headers": {"X-API-Version": "1"}}),
            ("/fail", {"api_version": 4}),
            ("/fail", {"headers": {"X-API-Version": "4"}}),
            ("/v3/nothing", {}),
            ("/nothing", {}),
        ]:
            response = hug.test.get(sys.modules[__name__], path, **params)
            observations.append([response.status, response.data])
        return [observations, events]
    if key == "local_context":
        events = []

        @hug.context_factory()
        def create(api_version, **kwargs):
            return {"offset": api_version}

        @hug.delete_context()
        def finish(context, errors=None, **kwargs):
            events.append(["finish", context["offset"], bool(errors)])

        def quantity(value, *, context):
            events.append(["convert", context["offset"]])
            return int(value) + context["offset"]

        @hug.local(version=3)
        def count(value: quantity):
            return value

        return [count("4"), count("bad"), events]
    if key == "local_marshmallow":
        from marshmallow import Schema, fields, post_dump, validates_schema

        events = []

        @hug.context_factory()
        def create(api_version, **kwargs):
            return {"version": api_version}

        @hug.delete_context()
        def finish(context, errors=None, **kwargs):
            events.append(["finish", bool(errors)])

        class Item(Schema):
            units = fields.Integer(required=True)

            @validates_schema
            def check(self, data, **kwargs):
                events.append(["load", self.context["version"]])

            @post_dump
            def show(self, data, **kwargs):
                events.append(["dump", self.context["version"]])
                return data

        @hug.local(version=2, on_invalid=False)
        def echo(item: Item()) -> Item():
            return item

        @hug.local(version=3, transform=Item(), on_invalid=False)
        def render(item: Item()):
            return item

        return [echo({"units": "4"}), echo({}), render('{"units":"5"}'), events]
    if key == "local_lifecycle":
        events = []

        @hug.context_factory()
        def setup(**kwargs):
            events.append("start")
            return {}

        @hug.delete_context()
        def close(context, exception=None, errors=None, **kwargs):
            events.append(["end", type(exception).__name__, errors])

        class Resource:
            def cleanup(self, exception=None):
                events.append(["cleanup", type(exception).__name__])

        @hug.directive()
        def resource(api_version, **kwargs):
            events.append(["open", api_version])
            return Resource()

        def format_value(value):
            events.append("output")
            return str(value)

        @hug.local(
            version=2,
            output=format_value,
            transform=lambda value: value * 2,
            on_invalid=False,
            map_params={"n": "number"},
        )
        def render(number: int, db: resource):
            events.append(["run", number])
            if number < 0:
                raise RuntimeError
            return number

        result = render(n="2")
        try:
            render(n="-1")
        except RuntimeError:
            events.append("caught")
        return [result, events]
    if key == "local_invalid":

        @hug.local(
            map_params={"n": "number"},
            on_invalid=lambda result: sorted(result["errors"]),
            output_invalid=lambda keys: ",".join(keys),
        )
        def parse(number: int):
            return number

        return [parse(n="x"), parse(), parse(n="1")]
    if key == "cors_preflight":
        api = hug.API(__name__)
        api.http.add_middleware(
            hug.middleware.CORSMiddleware(
                api,
                allow_origins=["https://app.example"],
                max_age=30,
                allow_credentials=True,
            )
        )
        invoked = []

        @hug.get("/items/{sku}", versions=2)
        def item(sku: int):
            invoked.append(sku)
            return sku

        replies = []
        for send in (hug.test.options, hug.test.get):
            headers = {"Origin": "https://app.example"}
            if send is hug.test.options:
                headers.update(
                    {
                        "Access-Control-Request-Method": "GET",
                        "Access-Control-Request-Headers": "authorization",
                    }
                )
            result = send(sys.modules[__name__], "/v2/items/7", headers=headers)
            fields = {}
            for name, value in result.headers_dict.items():
                name = name.lower()
                if name.startswith("access-control-") or name in (
                    "allow",
                    "vary",
                    "content-type",
                ):
                    if name in ("allow", "access-control-allow-methods"):
                        value = sorted(method.strip() for method in value.split(","))
                    fields[name] = value
            data = getattr(result, "data", None)
            replies.append(
                [result.status, None if data == b"" else data, fields, list(invoked)]
            )
        return replies
    if key == "local_variadic":
        calls = []

        @hug.local()
        def amounts(*items: int, **charges: int):
            calls.append([items, charges])
            return [items, charges]

        replies = []
        for args, kwargs in [
            ((), {}),
            (("1", "2"), {}),
            ((), {"fee": "3"}),
            (("1",), {"fee": "3"}),
        ]:
            try:
                replies.append(amounts(*args, **kwargs))
            except IndexError as error:
                replies.append(type(error).__name__)
        return [replies, calls]
    if key == "local_options":
        events = []

        @hug.directive()
        def identity(**kwargs):
            events.append("inject")
            return "actor"

        def permit(**kwargs):
            events.append("check")

        def deny(**kwargs):
            events.append("deny")
            return {"denied": True}

        @hug.local(
            requires=permit, transform=lambda x: x * 2, output=str, on_invalid=False
        )
        def twice(n: int, actor: identity):
            events.append(actor)
            return n

        @hug.local(requires=deny)
        def hidden():
            raise AssertionError("denied call ran")

        @hug.local(validate=False)
        def unchecked(n: int):
            return n

        class Calculator:
            @hug.local()
            def add(self, a: int, b: int):
                return a + b

        return [
            twice("3"),
            hidden(),
            unchecked("2"),
            Calculator().add("3", "4"),
            events,
        ]
    if key == "local":

        @hug.local()
        def add(a: int, b: int):
            return a + b

        return [add("1", "2"), add("x", "2"), add()]
    source = ADDITIONAL.get(key, key)
    path = Path("examples", source + ".py").resolve()
    os.chdir(path.parent)
    sys.path.insert(
        0, str(path.parent.parent if source.endswith("demo/app") else path.parent)
    )
    effects = []
    if key == "secure_auth_with_db_example":
        # Per-interpreter database under the disposable archive.
        directory = Path("oracle-db" if old else "candidate-db")
        directory.mkdir()
        os.chdir(directory)
    if key == "matplotlib/plot":
        os.environ.update(MPLBACKEND="Agg", MPLCONFIGDIR=str(path.parent / "mpl"))
    if key == "docker_compose_with_mongodb/app":

        class Collection:
            def find(self):
                return [row.copy() for row in effects]

            def insert_one(self, row):
                row["_id"] = len(effects) + 1
                effects.append(row.copy())

        def mongo(host, port):
            assert (host, port) == ("db", 27017)
            return {"our-database": {"our-items": Collection()}}

        sys.modules["pymongo"] = SimpleNamespace(MongoClient=mongo)
    if key == "smtp_envelope_example":

        class Outbox:
            def __init__(self, host):
                effects.append(["host", host])

            def send(self, envelope):
                effects.append(["send", envelope])

        sys.modules["envelopes"] = SimpleNamespace(SMTP=Outbox, Envelope=dict)
    if key == "use_socket":
        import socket
        import struct
        import time
        from unittest.mock import MagicMock

        os.environ["TZ"] = "UTC"
        time.tzset()
        datagram = MagicMock()
        datagram.__enter__.return_value = datagram
        reply = struct.pack("!12I", *[0] * 10, 2208988800, 0)
        datagram.recvfrom.return_value = (reply, ("127.0.0.1", 123))
        datagram.recv.return_value = reply
        # Substitute only the OS socket constructor in the destination adapter.
        transport = MagicMock(wraps=socket)
        transport.socket.return_value = datagram
        hug.use.socket = transport

    if source.endswith("demo/app") or path.stem == "__main__":
        sys.path.insert(0, str(path.parent.parent))
        module = importlib.import_module(f"{path.parent.name}.{path.stem}")
    else:
        module = importlib.import_module(path.stem)
    if key == "test_happy_birthday":
        module.tests_happy_birthday()
        module.tests_season_greetings()
        return ["tests_happy_birthday", "tests_season_greetings"]
    if key == "authentication":
        # Take the public demonstration pair from the pinned example itself.
        verify = next(
            n
            for n in ast.walk(ast.parse(path.read_bytes()))
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "verify"
        )
        sample = ":".join(ast.literal_eval(arg) for arg in verify.args)
        CASES[key][1][1]["headers"]["Authorization"] = (
            "Basic " + base64.b64encode(sample.encode()).decode()
        )
    if key == "cli":
        return [hug.test.cli(module.cli, "HUG", 1)]
    if key == "cli_multiple":
        return [hug.test.cli(module.add, numbers=["1", "2"])]
    if key == "multi_file_cli/api":
        return [hug.test.cli(module.echo, "Hello")]
    if key == "multi_file_cli/sub_api":
        return [hug.test.cli(module.hello)]
    if key == "cli_object":
        return hug.test.cli(module.GIT.push)
    results = []
    if key.startswith("quick_start/"):
        hug.directives.python_timer = lambda: 0.0
        results.append(module.happy_birthday("HUG", "1"))
    with patch.object(
        requests,
        "get",
        return_value=SimpleNamespace(
            content=b"<tr class='athing'><a href='x'>fixture</a>"
        ),
    ) as get:
        if key == "write_once":
            results.append(module.top_post())
        for path, kwargs in CASES[key]:
            method = "post" if "body" in kwargs else "get"
            r = getattr(hug.test, method)(module, path, **kwargs)
            body = getattr(r, "data", b"") if key == "redirects" else r.data
            if isinstance(body, bytes):
                body = {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
            results.append(
                [
                    int(str(r.status).split()[0]),
                    body,
                    {
                        k.lower(): v
                        for k, v in r.headers_dict.items()
                        if k.lower()
                        in (
                            "content-type",
                            "access-control-allow-origin",
                            "access-control-allow-credentials",
                            "www-authenticate",
                            "location",
                        )
                    },
                ]
            )
        if key == "use_socket":
            sent = datagram.send if old else datagram.sendall
            effects.append(
                [
                    datagram.connect.call_args.args[0],
                    sent.call_count,
                    sent.call_args.args[0].hex(),
                    datagram.settimeout.call_args.args[0],
                ]
            )
        if effects:
            results.append(effects)
        if key == "write_once":
            results.append(get.call_count)
        if source == "sqlalchemy_example/demo/app":
            from demo.context import session_factory
            from demo.models import TestModel, TestUser

            session_factory.remove()
            try:
                session = session_factory()
                results.append(
                    {
                        "committed": [
                            row.name
                            for row in session.query(TestModel).order_by(TestModel.id)
                        ],
                        "users": session.query(TestUser).count(),
                    }
                )
            finally:
                session_factory.remove()
    return results


def public_names(package, *, archive=False):
    api = {}
    for p in sorted(package.rglob("*.py")):
        relative = p.relative_to(package)
        if not archive and any(
            part.startswith("_") and part != "__init__.py" for part in relative.parts
        ):
            continue
        names = set()
        for node in ast.parse(p.read_bytes()).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
                if isinstance(node, ast.ClassDef):
                    names.update(
                        node.name + "." + f.name
                        for f in node.body
                        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and not f.name.startswith("_")
                    )
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names.add(node.target.id)
            if isinstance(node, ast.Assign):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
            if isinstance(node, ast.ImportFrom):
                names.update(a.asname or a.name for a in node.names)
        api["hug/" + relative.as_posix()] = sorted(
            n for n in names if not n.startswith("_")
        )
    return api


def inventory(root):
    files = {
        str(p.relative_to(root)): len(p.read_bytes().splitlines())
        for p in sorted((root / "examples").rglob("*"))
        if p.is_file()
    }
    api = public_names(root / "hug", archive=True)
    modules = {}
    for name in files:
        if not name.endswith(".py"):
            continue
        tree = ast.parse((root / name).read_bytes())
        modules[name] = {
            "imports": sorted(
                {
                    node.module if isinstance(node, ast.ImportFrom) else alias.name
                    for node in ast.walk(tree)
                    if isinstance(node, (ast.ImportFrom, ast.Import))
                    for alias in node.names
                    if not isinstance(node, ast.ImportFrom) or node.module
                }
            ),
            "interfaces": [
                ast.unparse(d.func if isinstance(d, ast.Call) else d)
                for node in ast.walk(tree)
                if isinstance(
                    node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                )
                for d in node.decorator_list
            ],
            "probe": name[9:-3] in CASES,
        }
    return {
        "revision": BASE,
        "lines": files,
        "public_candidates": api,
        "examples": modules,
    }


def gaps(report):
    """Separate syntax coverage, unchanged probes and focused port costs."""
    exports = report["exports"]
    old, new = (set(exports[k]["names"]) for k in ("oracle", "candidate"))
    report["export_changes"] = {
        "missing": sorted(old - new),
        "added": sorted(new - old),
        "same_name_unverified": sorted(old & new),
    }
    candidate = exports["candidate"]["modules"]
    report["public_name_comparison"] = {}
    for path, names in report["public_candidates"].items():
        peer = set(candidate.get(path, ()))
        report["public_name_comparison"][path] = {
            "module_present": path in candidate,
            "same_name_unverified": sorted(set(names) & peer),
            "unmatched": sorted(set(names) - peer),
        }
    pending = {
        "docker_nginx/setup": "Distribution metadata. Do not execute setup during inspection.",
        "import_example/example_resource": "Loaded by the import_example server probe.",
    }
    for name, entry in report["examples"].items():
        key = name[9:-3]
        if not entry["probe"]:
            entry["status"] = "inventory only"
            if key.endswith("/__init__"):
                entry["gap"] = "Package initializer without an independent probe."
            elif key.startswith("sqlalchemy_example/demo/"):
                entry["gap"] = (
                    "SQLAlchemy fixture component without an independent probe."
                )
            else:
                entry["gap"] = pending[key]
            continue
        related = [key, *(name for name, target in ADDITIONAL.items() if target == key)]
        entry["observations"] = {k: report["cases"][k]["match"] for k in related}
        entry["status"] = (
            "exact observation" if all(entry["observations"].values()) else "difference"
        )
        entry["source_line_delta"] = 0
        entry["client_change"] = "unchanged request"
        entry["added_interfaces"] = []
    costs = {}
    root = HERE.parents[2]
    for folder in ("managed", "inventory_client"):
        for file in sorted((root / "examples" / folder).iterdir()):
            if file.suffix not in (".py", ".pyi", ".toml"):
                continue
            source = file.read_bytes()
            tree = (
                ast.parse(source)
                if file.suffix != ".toml"
                else ast.Module(body=[], type_ignores=[])
            )
            costs[str(file.relative_to(root))] = {
                "lines": len(source.splitlines()),
                "imports": [
                    ast.unparse(n)
                    for n in ast.walk(tree)
                    if isinstance(n, (ast.Import, ast.ImportFrom))
                ],
                "decorators": [
                    ast.unparse(d.func if isinstance(d, ast.Call) else d)
                    for n in ast.walk(tree)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for d in n.decorator_list
                ],
            }
    report["candidate_examples"] = costs


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(
            ["tar", "-x", "-C", tmp],
            input=subprocess.check_output(["git", "archive", BASE]),
            check=True,
        )
        report = inventory(root)
        report["cases"] = {}
        for key in [
            "exports",
            "local",
            "local_options",
            "local_variadic",
            "cors_preflight",
            "type_suite",
            "isolated_invalid_args",
            "isolated_converter_errors",
            "codecs",
            "version_inputs",
            "version_handlers",
            "middleware",
            "local_context",
            "local_marshmallow",
            "local_lifecycle",
            "local_invalid",
            *CASES,
        ]:
            pair = []
            for exe, mode in [(sys.argv[1], "old"), (sys.executable, "new")]:
                p = subprocess.run(
                    [exe, "-IB", HERE, key, mode],
                    check=False,
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                pair.append(
                    {"error": p.stderr.strip().splitlines()[-1]}
                    if p.returncode
                    else json.loads(p.stdout.splitlines()[-1])
                )
            if key == "exports":
                report["exports"] = {"oracle": pair[0], "candidate": pair[1]}
                continue
            report["cases"][key] = {
                "oracle": pair[0],
                "candidate": pair[1],
                "match": pair[0] == pair[1] and not isinstance(pair[0], dict),
            }
        gaps(report)
        baseline = HERE.with_name("cases.json")
        if sys.argv[2:] == ["--check"]:
            expected = json.loads(baseline.read_text())
            changes = sorted(
                k
                for k in expected.keys() | report["cases"].keys()
                if expected.get(k) != report["cases"].get(k)
            )
            if changes:
                print("Changed observations:", ", ".join(changes), file=sys.stderr)
                return 1
            print(
                f"{len(expected)} stable observations, {sum(v['match'] for v in expected.values())} exact matches"
            )
            return 0
        print(json.dumps(report, indent=2))
        return int(any(not case["match"] for case in report["cases"].values()))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[2] in ("old", "new"):
        print(json.dumps(probe(sys.argv[1], sys.argv[2] == "old")))
    else:
        sys.exit(main())

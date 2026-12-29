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
    "authentication_login": [
        ("/token_generation", {"body": {"username": "sample", "password": "invalid"}})
    ],
    "sqlalchemy_create": [
        ("/create_user", {"body": {}}),
        ("/create_user2", {"body": {}}),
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
    "versioning": [("/v1/echo", {"text": "hello"}), ("/v3/echo", {"text": "hello"})],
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

        return {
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
    module = importlib.import_module(
        "demo.app" if source.endswith("demo/app") else path.stem
    )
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
            body = r.data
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
                            "www-authenticate",
                            "location",
                        )
                    },
                ]
            )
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


def inventory(root):
    files = {
        str(p.relative_to(root)): len(p.read_bytes().splitlines())
        for p in sorted((root / "examples").rglob("*"))
        if p.is_file()
    }
    api = {}
    for p in sorted((root / "hug").rglob("*.py")):
        names = set()
        for node in ast.parse(p.read_bytes()).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
                if isinstance(node, ast.ClassDef):
                    names.update(
                        node.name + "." + f.name
                        for f in node.body
                        if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")
                    )
            if isinstance(node, ast.Assign):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
            if isinstance(node, ast.ImportFrom):
                names.update(a.asname or a.name for a in node.names)
        api[str(p.relative_to(root))] = sorted(
            n for n in names if not n.startswith("_")
        )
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
    for name, entry in report["examples"].items():
        key = name[9:-3]
        if not entry["probe"]:
            entry["status"] = "inventory only"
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

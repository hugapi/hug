import sys
import unittest
from types import ModuleType
from unittest.mock import patch

import graphql as g
import httpx
from hug_graphql import schema
from hug_graphql.server import Endpoint, Limits


class Schema(unittest.IsolatedAsyncioTestCase):
    def module(self, source):
        module = ModuleType("fixture")
        self.enterContext(patch.dict(sys.modules, {"fixture": module}))
        exec(  # noqa: S102 - literal fixture modules
            "import hug\nfrom hug_graphql import query, field, mutation\n" + source,
            vars(module),
        )
        return module

    async def request(self, endpoint, query, **options):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=endpoint), base_url="http://example"
        ) as client:
            return await client.post("/", json=dict(query=query, **options))

    async def test_shapes(self):
        module = self.module("""
from dataclasses import dataclass
from enum import Enum
from hug_graphql import ID
class Color(Enum):
    BLUE = 1
@dataclass
class Node:
    id: ID
    color: Color
    child: 'Node | None'=None
    _hidden: str="private"
@query(name="lookup",deprecated="Use item")
def find(node:Node)->Node:return node
@query()
def optional(text:str|None="default")->str:return "null" if text is None else text
""")
        built = schema(module)
        self.assertIn('@deprecated(reason: "Use item")', g.print_schema(built))
        self.assertNotIn("_hidden", g.print_schema(built))
        response = await self.request(
            Endpoint(built),
            "query Run($n:NodeInput!){lookup(node:$n){id color child{id}} a:optional b:optional(text:null)}",
            variables={
                "n": {"id": 2, "color": "BLUE", "child": {"id": 3, "color": "BLUE"}}
            },
        )
        self.assertEqual(
            response.json(),
            {
                "data": {
                    "lookup": {"id": "2", "color": "BLUE", "child": {"id": "3"}},
                    "a": "default",
                    "b": "null",
                }
            },
        )

    async def test_collection_inputs(self):
        module = self.module("""
from dataclasses import dataclass, field
@dataclass
class Filters:
    rows: list[tuple[int, ...] | None]
    tags: set[str] = field(default_factory=set)
@query()
def match(ids:tuple[int,...], filters:Filters)->int:
    assert isinstance(ids,tuple)
    assert filters.rows == [(1,2),None]
    assert isinstance(filters.tags,set)
    filters.tags.add("new")
    return len(filters.tags)+sum(ids)
""")
        app = Endpoint(schema(module))
        for tags, expected in (({}, 4), ({"tags": ["a", "a"]}, 5), ({}, 4)):
            result = await self.request(
                app,
                "query($f:FiltersInput!){match(ids:[3],filters:$f)}",
                variables={"f": {"rows": [[1, 2], None], **tags}},
            )
            self.assertEqual(result.json(), {"data": {"match": expected}})

    async def test_composition_and_stacking(self):
        module = self.module("""
def lookup(code:int)->str:return str(code)
@hug.inject(city=lookup)
def place(city:str)->str:return city+"!"
@query()
@hug.inject(origin=place)
def trip(origin:str)->str:return origin
@hug.get("/echo")
@query()
@hug.managed()
def echo(text:str)->str:return text
""")
        built = schema(module)
        self.assertEqual(module.echo("hi"), "hi")
        result = await self.request(Endpoint(built), '{trip(code:3) echo(text:"hi")}')
        self.assertEqual(result.json(), {"data": {"trip": "3!", "echo": "hi"}})

    async def test_nested_denial_partial_and_masking(self):
        module = self.module("""
from dataclasses import dataclass
@dataclass
class Plan:
    name:str
    _secret:str="hidden"
@query()
def plan()->Plan:return Plan("public")
def deny(request):raise PermissionError("secret")
@field(Plan,provide={"_user":deny})
def price(plan:Plan,_user)->int|None:raise AssertionError()
@query()
def broken()->str|None:raise RuntimeError("secret")
""")
        app = Endpoint(schema(module))
        result = await self.request(app, "{plan{name price} broken}")
        self.assertEqual(
            result.json()["data"],
            {"plan": {"name": "public", "price": None}, "broken": None},
        )
        self.assertEqual(len(result.json()["errors"]), 2)
        self.assertNotIn("secret", result.text)
        self.assertEqual((await self.request(app, "{plan{_secret}}")).status_code, 400)

    async def test_guards(self):
        module = self.module("""
import asyncio
calls=[]
@hug.effect(kind="write",default=lambda: calls.append(1) or 1)
def save()->int:...
@query()
def read()->int:return save()
@mutation()
@hug.effects(save)
def update()->int:return save()
@query()
async def wait()->int:
    await asyncio.sleep(1)
    return 3
""")
        app = Endpoint(
            schema(module),
            limits=Limits(bytes=256, cost=4, depth=2, aliases=1, seconds=0.05),
        )
        for q, status in [
            ("{", 400),
            ("{__schema{queryType{name}}}", 400),
            ("{a:read b:read}", 400),
            ("{read read read read read}", 400),
            ("{read}" + " " * 256, 413),
            ("{wait}", 408),
            ("{...A} fragment A on Query {...B} fragment B on Query {read}", 400),
        ]:
            self.assertEqual((await self.request(app, q)).status_code, status, q)
        self.assertIn("errors", (await self.request(app, "{read}")).json())
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://example"
        ) as client:
            self.assertEqual(
                (await client.get("/?query=mutation{update}")).status_code, 405
            )
            self.assertEqual(
                (
                    await client.post(
                        "/",
                        content=b"bad",
                        headers={"content-type": "application/json"},
                    )
                ).status_code,
                400,
            )
        self.assertEqual(
            (
                await self.request(
                    app, "mutation{update}", extensions={"schema": "old"}
                )
            ).status_code,
            409,
        )
        self.assertFalse(module.calls)
        self.assertEqual(
            (await self.request(app, "mutation{update}")).json(),
            {"data": {"update": 1}},
        )
        self.assertEqual(module.calls, [1])
        module.query()(module.update)
        with self.assertRaisesRegex(ValueError, "managed writes"):
            schema(module)

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            schema(
                self.module("""
@query()
def x()->int:return 1
@query(name="x")
def y()->int:return 2
""")
            )

    async def test_scalar_and_introspection(self):
        module = self.module("""
from typing import NewType
Tag = NewType("Tag",str)
@query()
def tag(value:Tag)->Tag:return value
""")
        scalar = g.GraphQLScalarType("Tag", serialize=str, parse_value=str.upper)
        app = Endpoint(schema(module, scalars={module.Tag: scalar}), introspection=True)
        response = await self.request(
            app,
            "query($tag:Tag!){tag(value:$tag) __schema{queryType{name}}}",
            variables={"tag": "coffee"},
        )
        self.assertEqual(response.json()["data"]["tag"], "COFFEE")

    async def test_non_null_failure_cancels_siblings_before_request_exit(self):
        module = self.module("""
import asyncio
from contextlib import asynccontextmanager
events=[]
started=asyncio.Event()
@hug.provider(scope="request")
@asynccontextmanager
async def account(request):
    try:
        yield "account"
    finally:
        events.append("released")
@query(provide={"_account":account})
async def slow(_account)->int:
    try:
        started.set()
        await asyncio.sleep(1)
        events.append("late")
        return 1
    finally:
        events.append("closed")
@query()
async def broken()->int:
    await started.wait()
    raise ValueError
""")
        result = await self.request(Endpoint(schema(module)), "{slow broken}")
        self.assertIsNone(result.json()["data"])
        self.assertEqual(module.events, ["closed", "released"])

    async def test_bad_result_never_stringifies_private_records(self):
        module = self.module("""
from dataclasses import dataclass
from hug_graphql import ID
@dataclass
class Secret:
    _label:str="not for clients"
@query()
@hug.managed()
def broken()->str:return Secret()
@query()
def ids()->list[ID]:return [Secret()]
""")
        app = Endpoint(schema(module))
        for query in ("{broken}", "{ids}"):
            response = await self.request(app, query)
            self.assertNotIn("not for clients", response.text)
            self.assertIn("errors", response.json())

    async def test_decorator_identity(self):
        module = self.module("""
def echo(info:str)->str:return info
original=echo
echo=hug.graphql.query()(echo)
assert echo is original
del original
echo=hug.cli()(hug.mcp()(hug.get("/echo")(echo)))
""")
        self.assertEqual(module.echo("direct"), "direct")
        result = await self.request(Endpoint(schema(module)), '{echo(info:"hi")}')
        self.assertEqual(result.json(), {"data": {"echo": "hi"}})

    async def test_reject_ambiguous_json_and_identity(self):
        app = Endpoint(
            schema(
                self.module("""
@query()
def ok()->int:return 1
""")
            )
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://example"
        ) as client:
            for raw in (
                b'{"query":"{ok}","query":"{ok}"}',
                b'{"query":"{ok}","variables":false}',
                b'{"query":"{ok}","variables":{"x":NaN}}',
            ):
                response = await client.post(
                    "/", content=raw, headers={"content-type": "application/json"}
                )
                self.assertEqual(response.status_code, 400)
            response = await client.post(
                "/",
                json={"query": "{ok}"},
                headers=[("Authorization", "one"), ("Authorization", "two")],
            )
            self.assertEqual(response.status_code, 400)

    async def test_composed_providers(self):
        module = self.module("""
def member(request):
    if not request.authorization:raise PermissionError
    return request.authorization
def lookup(code:int,_actor)->str:return f"{_actor}:{code}"
@query(provide={"_actor":member})
@hug.inject(city=lookup)
def trip(city:str,_actor)->str:return f"{city}:{_actor}"
""")
        app = Endpoint(schema(module))
        self.assertNotIn("_actor", g.print_schema(app.schema))
        denied = await self.request(app, "{trip(code:3)}")
        self.assertEqual(denied.json()["errors"][0]["message"], "Forbidden")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://example"
        ) as client:
            response = await client.post(
                "/", json={"query": "{trip(code:3)}"}, headers={"authorization": "Ada"}
            )
            self.assertEqual(response.json(), {"data": {"trip": "Ada:3:Ada"}})
        with self.assertRaises(PermissionError):
            module.hug.call(module.trip, code=3, _actor="forged")

    async def test_wrong_record_and_nullable_omission(self):
        module = self.module("""
from dataclasses import dataclass
@dataclass
class Item:
    name:str
@dataclass
class Secret:
    _hidden:str="secret"
@query()
def item()->Item:return Secret()
@field(Item)
def tag(parent)->str:return repr(parent)
@query()
def optional(label:str|None)->str:return label or "empty"
alias=optional
""")
        app = Endpoint(schema(module))
        for field in ("__typename", "tag"):
            response = await self.request(app, "{item{" + field + "}}")
            self.assertIn("errors", response.json())
            self.assertNotIn("secret", response.text)
        self.assertEqual(
            (await self.request(app, "{optional}")).json(),
            {"data": {"optional": "empty"}},
        )

    def test_bad_input_or_parent_contract(self):
        for invalid in ("_secret:str", "extra:str=dataclasses.field(init=False)"):
            with self.assertRaisesRegex(TypeError, "public fields"):
                schema(
                    self.module(f"""
import dataclasses
@dataclasses.dataclass
class Data:
    name:str
    {invalid}
@query()
def check(record:Data)->str:return record.name
""")
                )
        for arguments in ("", "_parent"):
            with self.assertRaisesRegex(ValueError, "parent"):
                schema(
                    self.module(f"""
@field(str)
def invalid({arguments})->str:return "bad"
""")
                )

    async def test_stream_headers_and_failures(self):
        module = self.module("""
import asyncio
from collections.abc import AsyncIterator
from hug_graphql import subscription, Batch
async def load(keys):return {k:k+1 for k in keys}
batch=Batch(load)
def member(request):
    if not request.authorization:raise PermissionError("secret")
    return request.authorization
@query()
def hello()->str:return "hello"
@subscription(provide={"_user":member})
async def updates(_user)->AsyncIterator[int]:
    yield await batch(2)
    if _user=="timeout":await asyncio.sleep(2)
    raise ValueError("secret")
""")
        app = Endpoint(schema(module), limits=Limits(seconds=0.1))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://example"
        ) as client:
            data = {"query": "subscription{updates}"}
            self.assertEqual((await client.post("/", json=data)).status_code, 406)
            headers = [
                ("Accept", "Text/Event-Stream"),
                ("Accept", "application/json"),
                ("Content-Type", "application/json ; charset=utf-8"),
            ]
            denied = await client.post("/", json=data, headers=headers)
            self.assertNotIn("secret", denied.text)
            self.assertIn("Stream closed", denied.text)
            for user in ("reader", "timeout"):
                response = await client.post(
                    "/", json=data, headers=[*headers, ("Authorization", user)]
                )
                self.assertIn('"updates":3', response.text)
                self.assertIn("event: complete", response.text)
                self.assertNotIn("secret", response.text)
            self.assertEqual(
                (
                    await client.post(
                        "/",
                        json=data,
                        headers=[*headers, ("Content-Type", "application/json")],
                    )
                ).status_code,
                400,
            )

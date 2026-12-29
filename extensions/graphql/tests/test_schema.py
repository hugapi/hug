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
@hug.local()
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
@hug.local()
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

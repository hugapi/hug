"""Exercise the installed clients with a disposable, persistent inventory."""

import contextlib
import importlib.util
import inspect
import json
import os
import selectors
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import UTC
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Literal
from unittest.mock import patch

from hug.use import Local

import hug
from hug import use

FIXTURE = Path(__file__).resolve().parents[1] / "examples/inventory_client"


class Inventory(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path in FIXTURE.glob("*"):
            if path.is_file() and path.suffix in (".py", ".pyi", ".toml"):
                shutil.copy(path, self.root)
        self.stub = self.root / "catalog.pyi"
        self.config = self.root / "services.toml"
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        self.enterContext(patch.dict(os.environ, HUG_SERVICES=str(self.config)))
        sys.modules.pop("inventory", None)
        sys.modules.pop("api", None)

    def select(self, transport, options):
        self.config.write_text(
            f'[services.inventory]\ntransport="{transport}"\ninterface="catalog.pyi"\n'
            + options
        )
        return hug.use("inventory")

    def exercise(self, client):
        self.assertEqual(
            str(inspect.signature(client.reserve)),
            "(product: int, *, quantity: int = 1) -> bool",
        )
        self.assertIn("Reserve", client.reserve.__doc__)
        for args in (("42",), (True,), (42, 3)):
            with self.assertRaises(TypeError):
                client.reserve(*args)
        with self.assertRaises(TypeError):
            client.reserve(42, product=1)
        self.assertEqual(client.get_product(42), 12)
        self.assertIs(client.reserve(42, quantity=3), True)
        self.assertIs(client.reserve(product=42), True)
        self.assertIs(client.reserve(42, quantity=30), False)
        self.assertEqual(client.get_product(product=42), 8)

    def test_local(self):
        self.assertIs(use, hug.use)
        self.assertIs(use.Local, Local)
        self.assertTrue(callable(use))
        service = hug.use("inventory")
        self.exercise(service)
        import api

        client = Local(api.routes)
        self.assertEqual(client.get_product(42), 8)
        self.assertEqual(client.post("/get_product", product=42).data, 8)
        self.assertEqual(client.post("/get_product", product=False).status_code, 400)
        self.stub.write_text("def reserve(product:int, *, quantity:int=2)->bool: ...")
        with self.assertRaisesRegex(ValueError, "incompatible"):
            hug.use("inventory").reserve(42)
        self.assertEqual(client.get_product(42), 8)

    def test_description_envelopes(self):
        from dataclasses import dataclass

        app = hug.Group()

        @dataclass
        class Result:
            value: int

        @app.get("/items/{name}")
        def lookup(name: str) -> str:
            return name

        self.assertEqual(Local(app).lookup("abc"), "abc")

        @app.get("/option")
        def option(mode: Literal["low", "high"], note: str | None = None):
            return {"mode": mode, "note": note}

        @app.post("/mix/{n}")
        def mix(n: int, delta: int) -> Result:
            return Result(n + delta)

        @app.put("/update")
        def update(n: int) -> int:
            return n

        @app.delete("/remove/{n}")
        def remove(n: int) -> int:
            return n

        doc = hug.openapi(app)

        def request(path, method="get"):
            return Local(app).operation(doc, doc["paths"][path][method]["operationId"])

        self.assertEqual(request("/items/{name}")(name="abc").data, "abc")
        with self.assertRaisesRegex(ValueError, "path parameter"):
            request("/items/{name}")(name="..")
        self.assertEqual(
            request("/option")(mode="low").data, {"mode": "low", "note": None}
        )
        with self.assertRaisesRegex(ValueError, "choice"):
            request("/option")(mode="other")
        self.assertEqual(request("/mix/{n}", "post")(n=2, delta=1).data, {"value": 3})
        self.assertEqual(request("/update", "put")(n=2).data, 2)
        self.assertEqual(request("/remove/{n}", "delete")(n=1).data, 1)

    def choice_contract(self):
        class Role(Enum):
            VIEW = "view"
            EDIT = "edit"

            @classmethod
            def _missing_(cls, value):
                raise AssertionError("Do not resolve unknown members")

        app = hug.Group()

        @app.patch("/role")
        def assign(
            role: Role = hug.UNSET, mode: Literal["auto", "manual"] | None = hug.UNSET
        ) -> Role:
            if mode is None:
                return Role.VIEW
            return Role.EDIT if role is hug.UNSET else role

        @app.get("/mode")
        def select_mode(
            mode: Literal["auto", "manual"] = "auto",
        ) -> Literal["auto", "manual"]:
            return mode

        return app, Role

    def check_choices(self, client, role):
        self.assertIs(client.assign(), role.EDIT)
        self.assertIs(client.assign(role.VIEW, "manual"), role.VIEW)
        self.assertIs(client.assign(role.EDIT, None), role.VIEW)
        self.assertEqual(client.select_mode(), "auto")
        self.assertEqual(client.select_mode("manual"), "manual")
        with patch.object(client, "_describe") as describe:
            for args in [("edit",), (None,), (role.EDIT, "bad")]:
                with self.assertRaises((TypeError, ValueError)):
                    client.assign(*args)
            describe.assert_not_called()

    def test_patch_choices(self):
        app, role = self.choice_contract()
        client = Local(app)
        self.check_choices(client, role)
        doc = hug.openapi(app)
        operation = doc["paths"]["/role"]["patch"]
        request = client.operation(doc, operation["operationId"])
        self.assertEqual(request(role="view", mode=None).data, "view")
        with self.assertRaises(TypeError):
            request(mode="unexpected")
        for change in ("result", "input", "missing null", "duplicate", "extra"):
            doc = hug.openapi(app)
            op = doc["paths"]["/role"]["patch"]
            props = op["requestBody"]["content"]["application/json"]["schema"][
                "properties"
            ]
            if change == "result":
                op["responses"]["200"]["content"]["application/json"]["schema"][
                    "enum"
                ].append("owner")
            elif change == "input":
                props["role"]["enum"].remove("view")
            elif change == "missing null":
                props["mode"]["enum"].remove(None)
            elif change == "duplicate":
                props["mode"]["enum"].append("manual")
            else:
                props["role"]["pattern"] = ".*"
            with (
                self.subTest(change=change),
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaises(ValueError):
                    client.assign()
                send.assert_not_called()
        with (
            patch.object(
                client, "_invoke", return_value=use.Response("owner", 200, {})
            ),
            self.assertRaisesRegex(TypeError, "Check effects"),
        ):
            client.assign()

    def choice_stub(self):
        self.stub.write_text(
            "from typing import Literal\n"
            'def choose(mode: Literal["low","high"]) -> Literal["high","low"]: ...'
        )

    def test_choice_stub(self):
        app = hug.Group()

        @app.post("/choose")
        def choose(mode: Literal["low", "high"]) -> Literal["low", "high"]:
            return mode

        self.choice_stub()
        client = Local(app, interface=self.stub)
        self.assertEqual(client.choose("low"), "low")
        with self.assertRaises(TypeError):
            client.choose("medium")
        with patch.object(use, "Execution") as connect:
            with self.assertRaisesRegex(ValueError, "scalar contracts"):
                use.Socket(self.root / "unused.sock", interface=self.stub).choose("low")
            connect.assert_not_called()
        for expr in [
            "print(1)",
            "1",
            '"a","a"',
            ",".join(repr(str(i)) for i in range(129)),
        ]:
            self.stub.write_text(
                f"from typing import Literal\ndef choose(mode: Literal[{expr}]) -> str: ..."
            )
            with self.assertRaises(TypeError):
                Local(app, interface=self.stub)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_choice_mcp(self):
        self.choice_stub()
        (self.root / "modes.py").write_text(
            'from typing import Literal\ndef choose(mode: Literal["low","high"]) -> Literal["low","high"]:\n    return mode\n'
        )
        client = self.select("mcp", 'script="modes.py"')
        self.assertEqual(client.choose("high"), "high")

    @unittest.skipUnless(importlib.util.find_spec("pydantic"), "optional Pydantic")
    def test_patch_model(self):
        from pydantic import VERSION

        if not VERSION.startswith("2.") or int(VERSION.split(".")[1]) < 12:
            self.skipTest("needs pydantic>=2.12,<3")
        from pydantic import BaseModel, Field, model_serializer

        class Update(BaseModel):
            units: int
            mode: Literal["new", "used"]
            label: str = "server"

            @model_serializer
            def dump(self):
                raise AssertionError("Never serialize the whole instance")

        app = hug.Group()
        calls = []

        @app.patch("/apply")
        def apply(change: Update = hug.UNSET) -> str:
            if change is hug.UNSET:
                return "absent"
            calls.append(change.model_fields_set)
            return change.label

        client = Local(app)
        self.assertEqual(client.apply(), "absent")
        item = Update(units=0, mode="new")
        self.assertEqual(client.apply(item), "server")
        self.assertEqual(client.apply(Update(units=3, mode="used", label="")), "")
        self.assertEqual(calls, [{"units", "mode"}, {"units", "mode", "label"}])
        with patch.object(client, "_describe") as describe:
            for invalid in (
                None,
                {},
                Update.model_construct(units=True, mode="new"),
                Update.model_construct(mode="used"),
            ):
                with self.assertRaises(TypeError):
                    client.apply(invalid)
            describe.assert_not_called()
        doc = hug.openapi(app)
        dynamic = client.operation(doc, doc["paths"]["/apply"]["patch"]["operationId"])
        self.assertEqual(dynamic(change={"units": 1, "mode": "used"}).data, "server")
        with self.assertRaises(TypeError):
            dynamic(change={"units": True, "mode": "used"})
        body = doc["paths"]["/apply"]["patch"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        body["required"].append("label")
        with (
            patch.object(client, "_describe", return_value=doc),
            patch.object(client, "_submit") as send,
        ):
            with self.assertRaises(ValueError):
                client.apply(item)
            send.assert_not_called()

        class Status(Enum):
            NEW = "new"
            OLD = "used"
            USED = OLD

        for raw in (False, True):

            class Tag(BaseModel):
                model_config = {"use_enum_values": raw}
                kind: Literal["item"]
                status: Status

            tags = hug.Group()

            @tags.post("/tag")
            def tag(value: Tag) -> str:
                return value.status if type(value.status) is str else value.status.value

            with self.subTest(use_enum_values=raw):
                tagged = Local(tags)
                self.assertEqual(
                    tagged.tag(Tag(kind="item", status=Status.USED)), "used"
                )
                changed = Tag(kind="item", status=Status.NEW)
                changed.status = Status.OLD
                self.assertEqual(tagged.tag(changed), "used")
                self.assertIs(changed.status, Status.OLD)
                with patch.object(tagged, "_describe") as discover:
                    changed.status = "unlisted"
                    with self.assertRaises((TypeError, ValueError)):
                        tagged.tag(changed)
                    discover.assert_not_called()
                schema = hug.openapi(tags)
                operation = schema["paths"]["/tag"]["post"]["operationId"]
                send_tag = tagged.operation(schema, operation)
                self.assertEqual(
                    send_tag(value={"kind": "item", "status": "new"}).data, "new"
                )
                with self.assertRaises(TypeError):
                    send_tag(value={"kind": "other", "status": "new"})

        class Priority(Enum):
            HIGH = 1
            LOW = 2
            NORMAL = LOW

        class Ticket(BaseModel):
            priority: Priority

        tickets = hug.Group()

        @tickets.post("/open")
        def open_ticket(ticket: Ticket) -> int:
            return ticket.priority.value

        body = hug.openapi(tickets)["paths"]["/open"]["post"]["requestBody"]
        schema = body["content"]["application/json"]["schema"]
        self.assertEqual(schema["properties"]["priority"]["enum"], [1, 2])

        class Private(BaseModel):
            internal: str = Field(exclude=True)

        @app.patch("/private")
        def save(row: Private) -> str:
            raise AssertionError

        with self.assertRaisesRegex(TypeError, "excluded"):
            Local(app, interface=app)

    def patch_contract(self, calls):
        app = hug.Group()

        @app.patch("/stock/{item}", versions=2)
        def change(
            item: int,
            count: int = hug.UNSET,
            flags: tuple[bool, ...] = hug.UNSET,
            label: str | None = hug.UNSET,
        ) -> int:
            calls.append((item, count, flags, label))
            return len(calls)

        return app

    def check_patch(self, client, doc, calls):
        operation = doc["paths"]["/v2/stock/{item}"]["patch"]
        request = client.operation(doc, operation["operationId"])
        for method in (request, client.change):
            sig = inspect.signature(method)
            self.assertIs(sig.parameters["count"].default, hug.UNSET)
            self.assertIn("hug.UNSET", str(sig))
            with self.assertRaises(TypeError):
                method(item=1, count=None)
            with self.assertRaises(TypeError):
                method(item=hug.UNSET)
        self.assertEqual(calls, [])
        self.assertEqual(client.change(1), 1)
        self.assertEqual(client.change(2, hug.UNSET, (False,), None), 2)
        self.assertEqual(request(item=3, count=0, flags=[], label=hug.UNSET).data, 3)
        self.assertEqual(request(item=4, label=None).data, 4)
        self.assertEqual(
            calls,
            [
                (1, hug.UNSET, hug.UNSET, hug.UNSET),
                (2, hug.UNSET, (False,), None),
                (3, 0, (), hug.UNSET),
                (4, hug.UNSET, hug.UNSET, None),
            ],
        )

    def test_patch_contract(self):
        calls = []
        app = self.patch_contract(calls)
        client = Local(app, version=2)
        doc = hug.openapi(app)
        self.check_patch(client, doc, calls)
        body = doc["paths"]["/v2/stock/{item}"]["patch"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        with (
            patch.object(client, "_describe", return_value=doc),
            patch.object(client, "_submit") as submit,
        ):
            body["properties"]["count"]["default"] = 0
            with self.assertRaisesRegex(ValueError, "incompatible field"):
                client.change(1)
            del body["properties"]["count"]["default"]
            body["required"].append("count")
            with self.assertRaisesRegex(ValueError, "incompatible field"):
                client.change(1)
            submit.assert_not_called()

    def test_patch_policy_before_change(self):
        app = hug.Group()
        seen = []

        @app.patch(
            "/change",
            requires=hug.auth.bearer(
                lambda token: "editor" if token == "fixture" else None
            ),
        )
        def change(user: hug.directives.user, count: int = hug.UNSET) -> bool:
            seen.append(user)
            return count is not hug.UNSET

        with self.assertRaises(use.ServiceError) as denied:
            Local(app).change()
        self.assertEqual(denied.exception.response.status_code, 401)
        self.assertEqual(seen, [])
        client = Local(app, headers={"Authorization": "Bearer fixture"})
        self.assertFalse(client.change())
        self.assertTrue(client.change(0))
        self.assertEqual(seen, ["editor", "editor"])
        with self.assertRaisesRegex(ValueError, "PATCH contracts"):
            use.Socket(self.root / "missing.sock", interface=app)

    def test_mounted_version_contract(self):
        child = hug.Group(prefix="/team")
        root = hug.Group(prefix="/api")
        calls = []

        @child.get("/literal/v2/{item}", versions=range(1, 3))
        def inventory(item: int, version: hug.directives.api_version) -> int:
            calls.append((version, item))
            return version * item

        root.include(child, prefix="/shop")
        self.assertEqual(
            hug.version_diff(root, 1, 2), {"removed": [], "added": [], "changed": []}
        )
        document = hug.openapi(root)
        path = "/api/shop/team/v2/literal/v2/{item}"
        operation = document["paths"][path]["get"]
        self.assertEqual(operation["x-hug-version"], 2)
        name = operation["operationId"]
        service = Local(root, version=2)
        with self.assertRaisesRegex(ValueError, "version"):
            Local(root, version=1).operation(document, name)
        self.assertEqual(calls, [])
        self.assertEqual(service.inventory(3), 6)
        request = service.operation(document, name)
        self.assertEqual(request(item=4).data, 8)
        for wrong in (1, True, "2"):
            operation["x-hug-version"] = wrong
            with patch.object(service, "_describe", return_value=document):
                with self.assertRaisesRegex(ValueError, "version"):
                    service.inventory(3)
                with self.assertRaisesRegex(ValueError, "changed"):
                    request(item=4)
        self.assertEqual(calls, [(2, 3), (2, 4)])

    def test_description_drift_before_dispatch(self):
        app = hug.Group()
        calls = []

        @app.get("/items/{item}", versions=2)
        def item_info(item: int, quantity: int = 1) -> int:
            calls.append(item)
            return item * quantity

        description = hug.openapi(app)
        route = description["paths"]["/v2/items/{item}"]["get"]
        name = route["operationId"]
        with self.assertRaisesRegex(ValueError, "version"):
            Local(app, version=1).operation(description, name)
        service = Local(app, version=2)
        request = service.operation(description, name)
        self.assertEqual(request(item=3).data, 3)
        self.assertEqual(service.item_info(4, 2), 8)
        route["parameters"][0]["in"] = "query"
        with self.assertRaisesRegex(ValueError, "locations"):
            service.operation(description, name)
        with patch.object(service, "_describe", return_value=description):
            with self.assertRaisesRegex(ValueError, "locations"):
                request(item=2)
            with self.assertRaisesRegex(ValueError, "locations"):
                service.item_info(2)
        self.assertEqual(calls, [3, 4])

    def test_concurrent_local_lifespans(self):
        from concurrent.futures import ThreadPoolExecutor

        app = hug.Group()
        events = []

        @app.lifespan
        def resource():
            events.append("open")
            yield
            events.append("close")

        @app.get("/increment")
        def increment(value: int) -> int:
            return value + 1

        service = Local(app)
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(
                list(pool.map(lambda n: service.increment(n), range(20))),
                list(range(1, 21)),
            )
        self.assertEqual(events, ["open", "close"] * 20)

    def test_unknown_charset(self):
        from email.message import Message

        import api

        client = use.HTTP(
            "http://localhost", interface=self.stub, description=hug.openapi(api.routes)
        )
        headers = Message()
        headers["Content-Type"] = "text/plain; charset=no-such-encoding"
        with patch.object(
            client, "_send", return_value=(200, headers, b"true")
        ) as send:
            with self.assertRaises(use.OutcomeUnknown):
                client.reserve(42)
            send.assert_called_once()

    def test_wire_types(self):
        from decimal import Decimal
        from uuid import UUID

        self.stub.write_text(
            "from uuid import UUID\nfrom decimal import Decimal\ndef price(item:UUID)->Decimal: ...\n"
        )
        app = hug.Group()

        @app.post("/price")
        def price(item: UUID) -> Decimal:
            self.assertIs(type(item), UUID)
            return Decimal("1.230")

        service = Local(app, interface=self.stub)
        self.assertEqual(str(service.price(UUID(int=1))), "1.230")
        with self.assertRaises(TypeError):
            service.price("bad")
        self.stub.write_text("def price(item:str)->str: ...\n")
        with self.assertRaises(ValueError):
            Local(app, interface=self.stub).price("bad")

    def calendar(self):
        from datetime import date, datetime, time

        self.stub.write_text(
            "from datetime import date, time, datetime\ndef booking(day:date,start:time,*,entered:datetime)->datetime: ...\n"
        )
        app = hug.Group()

        @app.post("/booking")
        def booking(day: date, start: time, *, entered: datetime) -> datetime:
            if entered.tzinfo is not None or entered.date() != day:
                raise ValueError
            return datetime.combine(day, start, tzinfo=UTC)

        return app

    def check_calendar(self, client):
        from datetime import date, datetime, time

        day = date(2024, 2, 29)
        entered = datetime(2024, 2, 29, 8, 15)
        expected = entered.replace(microsecond=120000, tzinfo=UTC)
        self.assertEqual(
            client.booking(day, time(8, 15, 0, 120000), entered=entered), expected
        )
        with self.assertRaises(TypeError):
            client.booking(entered, time(8, 15), entered=entered)
        for invalid in (
            time(8, 15, 0, 1),
            time(8, 15, fold=1),
            time(8, 15, tzinfo=UTC),
        ):
            with self.assertRaises(ValueError):
                client.booking(day, invalid, entered=entered)

    def check_paths(self, client):
        value = Path("draft folder/é.txt")
        with patch.object(client, "_invoke") as invoke:
            for invalid in (str(value), Path("bad\0name"), 3):
                with self.assertRaises(TypeError):
                    client.rename_copy(invalid)
            invoke.assert_not_called()
            invoke.return_value.status_code = 200
            for bad in ("", "a//b", "a\0b", 1):
                invoke.return_value.data = bad
                with self.assertRaisesRegex(TypeError, "Unexpected result"):
                    client.rename_copy(value)
        self.assertEqual(client.rename_copy(value), value.with_suffix(".bak"))

    def test_paths(self):
        app = hug.Group()

        @app.post("/rename_copy")
        def rename_copy(location: Path) -> Path:
            return location.with_suffix(".bak")

        client = Local(app)
        self.check_paths(client)
        raw = client.operation(hug.openapi(app), "post_rename_copy")
        self.assertEqual(raw(location="draft.txt").data, "draft.bak")
        with self.assertRaises(TypeError):
            raw(location=Path("draft.txt"))
        self.stub.write_text(
            "from pathlib import Path\ndef rename_copy(location: Path) -> Path: ..."
        )
        self.check_paths(Local(app, interface=self.stub))
        document = hug.openapi(app)
        schema = document["paths"]["/rename_copy"]["post"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]
        schema["format"] = "uuid"
        client = use.HTTP("http://localhost", interface=self.stub, description=document)
        with patch.object(client, "_send") as send:
            with self.assertRaisesRegex(ValueError, "destination contract changed"):
                client.rename_copy(Path("draft"))
            send.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_paths_mcp(self):
        self.stub.write_text(
            "from pathlib import Path\ndef rename_copy(location: Path) -> Path: ..."
        )
        (self.root / "copies.py").write_text("""from pathlib import Path
def rename_copy(location: Path) -> Path:
    return location.with_suffix(".bak")
""")
        self.check_paths(self.select("mcp", 'script="copies.py"'))

    def test_calendar(self):
        from datetime import date, datetime, time

        app = self.calendar()
        self.check_calendar(Local(app, interface=self.stub))
        document = hug.openapi(app)
        field = document["paths"]["/booking"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]["properties"]["start"]
        field["pattern"] = ".*"
        client = use.HTTP("http://localhost", interface=self.stub, description=document)
        with patch.object(client, "_send") as send:
            with self.assertRaisesRegex(ValueError, "incompatible field start"):
                client.booking(date(2024, 2, 29), time(), entered=datetime(2024, 2, 29))
            send.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_calendar_mcp(self):
        self.calendar()
        (
            self.root / "booking.py"
        ).write_text("""from datetime import date,datetime,time,timezone
def booking(day:date,start:time,*,entered:datetime)->datetime:
    assert type(entered) is datetime and entered.date()==day
    return datetime.combine(day,start,tzinfo=timezone.utc)
""")
        self.check_calendar(self.select("mcp", 'script="booking.py"'))

    def nullable_contract(self):
        imports = """from datetime import time
from decimal import Decimal
from uuid import UUID
"""
        (self.root / "nulls.py").write_text(
            imports
            + """from dataclasses import dataclass
__all__ = ["revise", "count_items", "history"]

@dataclass
class Draft:
    name: str | None
    quantity: int | None = 2
    cost: Decimal | None = None
    item: UUID | None = None
    at: time | None = None
    tags: list[str] | None = None
    _warehouse: str = "private"

def revise(draft: Draft) -> Draft | None:
    return None if draft.name == "drop" else draft

def count_items(items: list[int] | None = None) -> int | None:
    return None if items is None else len(items)

@dataclass
class History:
    current: Draft | None
    previous: list[Draft] | None

def history(limit: int | None = 5) -> History:
    if limit is None:
        return History(None, None)
    row = Draft(None, limit)
    return History(row, [row])
"""
        )
        stub = self.root / "nulls.pyi"
        stub.write_text(
            imports
            + """from typing import TypedDict, NotRequired, Optional

class Input(TypedDict):
    name: Optional[str]
    quantity: NotRequired[int | None]
    cost: NotRequired[Decimal | None]
    item: NotRequired[Optional[UUID]]
    at: NotRequired[time | None]
    tags: NotRequired[list[str] | None]

class Output(TypedDict):
    name: str | None
    quantity: int | None
    cost: Decimal | None
    item: UUID | None
    at: time | None
    tags: list[str] | None

class History(TypedDict):
    current: Output | None
    previous: list[Output] | None

def history(limit: int | None = 5) -> History: ...
def revise(draft: Input) -> Output | None: ...
def count_items(items: list[int] | None = None) -> Optional[int]: ...
"""
        )
        return stub

    def check_nullable(self, client, schema=None):
        from datetime import time
        from decimal import Decimal
        from uuid import UUID

        values = {
            "name": None,
            "quantity": None,
            "cost": Decimal("1.20"),
            "item": UUID(int=3),
            "at": time(10, 30),
            "tags": ["x"],
        }
        self.assertEqual(client.revise(values), values)
        expected = dict.fromkeys(values) | {"quantity": 2}
        self.assertEqual(client.revise({"name": None}), expected)
        self.assertIsNone(client.revise({"name": "drop"}))
        self.assertIsNone(client.count_items())
        self.assertEqual(client.count_items([]), 0)
        row = expected | {"quantity": 5}
        self.assertEqual(client.history(), {"current": row, "previous": [row]})
        self.assertEqual(client.history(None), {"current": None, "previous": None})
        if schema:
            submit = client.operation(schema, "post_revise")
            self.assertEqual(submit(draft={"name": None}).data, expected)
            self.assertEqual(submit(draft=values).data["cost"], "1.20")

    def test_nullable_records(self):
        stub = self.nullable_contract()
        import nulls

        routes = hug.Group()
        routes.post("/revise")(nulls.revise)
        routes.post("/count_items")(nulls.count_items)
        routes.post("/history")(nulls.history)
        client = Local(routes, interface=stub)
        self.check_nullable(client, hug.openapi(routes))
        with patch.object(client, "_describe") as discover:
            for item in (
                {},
                {"name": False},
                {"name": None, "quantity": True},
                {"name": "tea", "cost": "3"},
                {"name": None, "tags": [None]},
                {"name": "x", "_warehouse": None},
            ):
                with self.subTest(item=item), self.assertRaises(TypeError):
                    client.revise(item)
            discover.assert_not_called()
        for change in ("input", "result", "third", "constraint", "open"):
            doc = hug.openapi(routes)
            op = doc["paths"]["/revise"]["post"]
            props = op["requestBody"]["content"]["application/json"]["schema"][
                "properties"
            ]
            result = op["responses"]["200"]["content"]["application/json"]["schema"][
                "anyOf"
            ]
            if change == "input":
                props["name"]["type"] = "string"
            elif change == "result":
                result[0]["properties"]["quantity"] = {
                    "type": "integer",
                    "format": "int64",
                }
            elif change == "third":
                props["cost"]["type"].append("integer")
            elif change == "constraint":
                result[1]["enum"] = [None]
            else:
                result[0]["additionalProperties"] = True
            with (
                self.subTest(change=change),
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaises(ValueError):
                    client.revise({"name": None})
                send.assert_not_called()
        with patch.object(
            client, "_invoke", return_value=use.Response({"name": None}, 200, {})
        ) as invoke:
            with self.assertRaisesRegex(TypeError, "Check effects"):
                client.revise({"name": None})
            invoke.assert_called_once()

    def test_nullable_description(self):
        app = hug.Group()

        @app.post("/labels")
        def labels(values: list[int] | None = None) -> int | None:
            return None if values is None else len(values)

        client = Local(app, interface=app)
        self.assertIsNone(client.labels())
        self.assertEqual(client.labels([1]), 1)
        doc = hug.openapi(app)
        submit = client.operation(doc, "post_labels")
        self.assertIsNone(submit(values=None).data)
        self.assertEqual(submit(values=[]).data, 0)
        with self.assertRaises(TypeError):
            submit(values=[True])
        spec = doc["paths"]["/labels"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]["properties"]["values"]
        original = spec.copy()
        for changed in (
            {k: v for k, v in original.items() if k != "default"},
            original | {"type": "array"},
        ):
            spec.clear()
            spec.update(changed)
            with (
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaisesRegex(
                    ValueError, "labels: incompatible field values"
                ):
                    client.labels()
                send.assert_not_called()
        spec.update(original)
        for tags in (
            ["array", "integer"],
            ["array", "null", "string"],
            ["null", "null"],
        ):
            spec["type"] = tags
            with self.assertRaises(ValueError):
                client.operation(doc, "post_labels")
        app = hug.Group()

        @app.get("/lookup")
        def lookup(value: int | None = None) -> int:
            return value or 0

        typed = Local(app, interface=app)
        self.assertEqual(typed.lookup(), 0)
        self.assertEqual(typed.lookup(3), 3)
        doc = hug.openapi(app)
        read = Local(app).operation(doc, "get_lookup")
        self.assertEqual(read().data, 0)
        self.assertEqual(read(value=3).data, 3)
        self.assertEqual(read(value=None).data, 0)
        doc["paths"]["/lookup"]["get"]["parameters"][0]["schema"]["type"] = [
            "integer",
            "null",
        ]
        with self.assertRaisesRegex(ValueError, "nullable"):
            Local(app).operation(doc, "get_lookup")

    def tuple_stub(self):
        path = self.root / "tuples.pyi"
        path.write_text("def reverse(values: tuple[int, ...]) -> tuple[int, ...]: ...")
        return path

    def test_scalar_tuples(self):
        app = hug.Group()
        calls = []

        @app.post("/reverse")
        @hug.managed()
        def reverse(values: tuple[int, ...]) -> tuple[int, ...]:
            self.assertIs(type(values), tuple)
            calls.append(values)
            return values[::-1]

        self.assertEqual(reverse(["1", "2"]), (2, 1))
        self.assertEqual(reverse.raw(("1", "2")), ("2", "1"))
        client = Local(app, interface=self.tuple_stub())
        self.assertEqual(client.reverse(()), ())
        self.assertEqual(client.reverse((1, 2)), (2, 1))
        self.assertEqual(Local(app).reverse((3, 4)), (4, 3))
        with patch.object(client, "_describe") as discover:
            for bad in ([1, 2], (False,), (1,) * 129, ("2",)):
                with self.assertRaises(TypeError):
                    client.reverse(bad)
            discover.assert_not_called()
        for invalid in ([True], [1] * 129, ("1",)):
            with (
                patch.object(
                    client, "_invoke", return_value=use.Response(invalid, 200, {})
                ),
                self.assertRaisesRegex(TypeError, "Check effects"),
            ):
                client.reverse((2,))
        doc = hug.openapi(app)
        operation = Local(app).operation(doc, "post_reverse")
        self.assertEqual(operation(values=[4, 5]).data, [5, 4])
        body = doc["paths"]["/reverse"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        body["properties"]["values"]["items"] = {"type": "boolean"}
        with (
            patch.object(client, "_describe", return_value=doc),
            self.assertRaisesRegex(ValueError, "incompatible field"),
        ):
            client.reverse((2,))
        with hug.TestClient(app) as http:
            for bad in (["1"], [True], [1] * 129):
                self.assertEqual(
                    http.post("/reverse", json={"values": bad}).status_code, 400
                )
        self.assertEqual(calls, [(1, 2), ("1", "2"), (), (1, 2), (3, 4), (4, 5)])
        self.stub.write_text("def reverse(values:tuple[int,str])->tuple[int,...]: ...")
        with self.assertRaises(TypeError):
            Local(app, interface=self.stub)
        with (
            patch.object(use, "Execution") as connect,
            self.assertRaisesRegex(ValueError, "scalar contracts"),
        ):
            use.Socket(self.root / "missing.sock", interface=self.tuple_stub()).reverse(
                (1,)
            )
        connect.assert_not_called()

    def test_optional_tuple(self):
        app = hug.Group()

        @app.post("/labels")
        def labels(names: tuple[str, ...] | None = None) -> tuple[str, ...] | None:
            return names

        self.stub.write_text(
            "def labels(names:tuple[str,...]|None=None)->tuple[str,...]|None: ..."
        )
        client = Local(app, interface=self.stub)
        self.assertIsNone(client.labels())
        self.assertEqual(client.labels(()), ())
        self.assertEqual(client.labels(("x",)), ("x",))

    def test_scalar_lists(self):
        app = hug.Group()
        calls = []

        @app.post("/adjust")
        def adjust(values: list[int]) -> list[int]:
            calls.append(values)
            return [x + 1 for x in values]

        @app.get("/flags")
        def flags(values: list[bool]) -> list[bool]:
            return values

        service = Local(app)
        self.assertEqual(service.flags([False, True]), [False, True])
        with self.assertRaises(ValueError):
            service.flags([])
        self.stub.write_text("def adjust(values:list[int])->list[int]: ...")
        client = Local(app, interface=self.stub)
        self.assertEqual(client.adjust([]), [])
        self.assertEqual(client.adjust([1, 2]), [2, 3])
        for bad in ([False], [1] * 129, [1.0], ("1",), ["1"]):
            with self.assertRaises(TypeError):
                client.adjust(bad)
        self.assertEqual(calls, [[], [1, 2]])
        doc = hug.openapi(app)
        flags_op = doc["paths"]["/flags"]["get"]
        request = service.operation(doc, flags_op["operationId"])
        self.assertEqual(request(values=[True, False]).data, [True, False])
        with self.assertRaises(TypeError):
            request(values=[1])
        flags_op["parameters"][0]["explode"] = False
        with self.assertRaisesRegex(ValueError, "repeated"):
            service.operation(doc, flags_op["operationId"])
        body = doc["paths"]["/adjust"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        body["properties"]["values"]["items"] = {"type": "string"}
        with (
            patch.object(client, "_describe", return_value=doc),
            self.assertRaisesRegex(ValueError, "incompatible field"),
        ):
            client.adjust([2])
        self.assertEqual(len(calls), 2)
        with (
            patch.object(client, "_invoke", return_value=use.Response([True], 200, {})),
            self.assertRaisesRegex(TypeError, "Check effects"),
        ):
            client.adjust([2])

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_tuples_mcp(self):
        self.stub.write_text(self.tuple_stub().read_text())
        (self.root / "tuples.py").write_text(
            "def reverse(values: tuple[int,...]) -> tuple[int,...]:\n"
            "    assert type(values) is tuple\n"
            "    return values[::-1]\n"
        )
        self.assertEqual(
            self.select("mcp", 'script="tuples.py"').reverse((1, 2)), (2, 1)
        )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_get_module_mcp(self):
        (self.root / "dual.py").write_text("""import hug
@hug.get("/look")
@hug.mcp()
def look(page:int|None=None)->int:return page or 0
@hug.get("/count")
@hug.mcp()
def count(tags:list[str])->int:return len(tags)
""")
        import dual

        self.config.write_text(
            '[services.inventory]\ntransport="mcp"\nscript="dual.py"\n'
        )
        client = use.MCP("inventory", config=self.config, interface=dual)
        self.assertEqual(client.look(), 0)
        self.assertEqual(client.look(3), 3)
        self.assertEqual(client.count([]), 0)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_lists_mcp(self):
        self.stub.write_text("def reorder(names:list[str])->list[str]: ...")
        (self.root / "labels.py").write_text(
            "def reorder(names:list[str])->list[str]: return names[::-1]"
        )
        self.assertEqual(
            self.select("mcp", 'script="labels.py"').reorder(["a", "b"]), ["b", "a"]
        )

    def line(self):
        from decimal import Decimal
        from uuid import UUID

        return {"item": UUID(int=42), "price": Decimal("3.20"), "quantity": 2}

    def check_quote(self, client):
        from decimal import Decimal

        line = self.line()
        self.assertEqual(
            client.quote([line]), {"lines": [line], "total": Decimal("6.40")}
        )
        self.assertEqual(client.quote([]), {"lines": [], "total": Decimal(0)})

    def test_record_contract(self):
        import receipts

        app = hug.Group()
        app.post("/quote")(receipts.quote)
        client = Local(app, interface=self.root / "receipts.pyi")
        self.check_quote(client)
        execution = use.Socket(
            self.root / "unavailable.sock", interface=self.root / "receipts.pyi"
        )
        with (
            patch.object(use, "Execution") as connect,
            self.assertRaisesRegex(ValueError, "scalar contracts"),
        ):
            execution.quote([self.line()])
        connect.assert_not_called()
        line = self.line()
        with patch.object(client, "_describe") as discover:
            for values in [
                [line | {"quantity": True}],
                [line | {"extra": 1}],
                [{}],
                [line] * 33,
                [line | {"price": "3"}],
            ]:
                with self.assertRaises(TypeError):
                    client.quote(values)
            with self.assertRaisesRegex(TypeError, r"lines\[1\]\.price"):
                client.quote([line, line | {"price": 0}])
            discover.assert_not_called()
        malformed = hug.openapi(app)
        malformed["paths"]["/quote"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]["properties"]["lines"]["items"] = True
        with self.assertRaisesRegex(ValueError, "supported schema"):
            client.operation(malformed, "post_quote")
        doc = hug.openapi(app)
        submit = client.operation(doc, "post_quote")
        self.assertEqual(
            submit(lines=[line]).data,
            {
                "lines": [{"item": str(line["item"]), "price": "3.20", "quantity": 2}],
                "total": "6.40",
            },
        )
        for change in ("private", "format", "optional", "open", "bound", "constraint"):
            doc = hug.openapi(app)
            op = doc["paths"]["/quote"]["post"]
            rows = op["requestBody"]["content"]["application/json"]["schema"][
                "properties"
            ]["lines"]
            item = rows["items"]
            result = op["responses"]["200"]["content"]["application/json"]["schema"]
            if change == "private":
                result["properties"]["_internal"] = {"type": "string"}
                result["required"].append("_internal")
            elif change == "format":
                del item["properties"]["price"]["format"]
            elif change == "optional":
                item["required"].remove("item")
            elif change == "open":
                item["additionalProperties"] = True
            elif change == "bound":
                rows["maxItems"] = 1
            else:
                item["properties"]["quantity"]["minimum"] = 1
            with (
                self.subTest(change=change),
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaises(ValueError):
                    client.quote([line])
                send.assert_not_called()
        for value in (
            {"lines": [], "total": "3", "_internal": "hidden"},
            {"lines": [{}], "total": "3"},
            {"lines": [], "total": "NaN"},
        ):
            with patch.object(
                client, "_invoke", return_value=use.Response(value, 200, {})
            ) as invoke:
                with self.assertRaisesRegex(TypeError, "Check effects"):
                    client.quote([line])
                invoke.assert_called_once()

    def slots(self, *, result_clock="time"):
        fields = """    label: str
    count: int
    ready: bool
    score: float
    price: Decimal
    item: UUID
    day: date
    at: time
    entered: datetime
"""
        imports = "from datetime import date, datetime, time\nfrom decimal import Decimal\nfrom uuid import UUID\n"
        (self.root / "slots.py").write_text(
            imports
            + "from dataclasses import dataclass\nfrom datetime import UTC\n@dataclass\nclass Slot:\n"
            + fields
            + "def schedule(slot:Slot)->Slot:\n    slot.entered=slot.entered.replace(tzinfo=UTC)\n    return slot\n"
        )
        stub = self.root / "slots.pyi"
        stub.write_text(
            imports
            + "from typing import TypedDict\nclass Slot(TypedDict):\n"
            + fields
            + "class Result(TypedDict):\n"
            + fields.replace("at: time", f"at: {result_clock}")
            + "def schedule(slot:Slot)->Result: ...\n"
        )
        return stub

    def check_slot(self, client):
        from datetime import date, datetime, time

        slot = self.line()
        slot.update(
            label="Tea",
            count=slot.pop("quantity"),
            ready=True,
            score=1.5,
            day=date(2026, 5, 1),
            at=time(9, 30),
            entered=datetime(2026, 5, 1, 9, 30),
        )
        self.assertEqual(
            client.schedule(slot),
            slot | {"entered": slot["entered"].replace(tzinfo=UTC)},
        )

    def test_record_scalars(self):
        stub = self.slots()
        import slots

        app = hug.Group()
        app.post("/schedule")(slots.schedule)
        self.check_slot(Local(app, interface=stub))
        self.slots(result_clock="str")
        client = Local(app, interface=stub)
        with (
            patch.object(client, "_submit") as send,
            self.assertRaisesRegex(ValueError, "contract changed"),
        ):
            self.check_slot(client)
        send.assert_not_called()

        @app.get("/lookup")
        def lookup(x: slots.Slot) -> str:
            return x.label

        params = hug.openapi(app)["paths"]["/lookup"]["get"]["parameters"]
        formats = {field["name"]: field["schema"].get("format") for field in params}
        self.assertEqual(formats["x.price"], "decimal")
        self.assertEqual(formats["x.item"], "uuid")

    def defaults_contract(self):
        imports = """from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID
"""
        (self.root / "estimates.py").write_text(
            imports
            + """from dataclasses import dataclass, field
__all__ = ["estimate"]

@dataclass
class Line:
    weight: float = 2

@dataclass
class Draft:
    lines: list[Line] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    at: datetime = datetime(2026, 1, 2)
    day: date = date(2026, 1, 2)
    start: time = time(9, 30)
    cost: Decimal = Decimal("1.20")
    item: UUID = UUID(int=1)

def estimate(draft: Draft) -> str:
    assert type(draft.cost) is Decimal and type(draft.item) is UUID
    return f"{draft.at.isoformat()} {draft.day} {draft.start} {draft.cost} {draft.item.int} {sum(line.weight for line in draft.lines):g} {len(draft.labels)}"
"""
        )
        stub = self.root / "estimates.pyi"
        stub.write_text(
            imports
            + """from typing import TypedDict

class Line(TypedDict, total=False):
    weight: float

class Draft(TypedDict, total=False):
    lines: list[Line]
    labels: list[str]
    at: datetime
    day: date
    start: time
    cost: Decimal
    item: UUID

def estimate(draft: Draft) -> str: ...
"""
        )
        return stub

    def check_defaults(self, client, schema=None):
        from datetime import datetime
        from decimal import Decimal
        from uuid import UUID

        expected = "2026-01-02T00:00:00 2026-01-02 09:30:00 1.20 1 0 0"
        self.assertEqual(client.estimate({}), expected)
        self.assertEqual(
            client.estimate(
                {
                    "lines": [{}, {"weight": 3.5}],
                    "at": datetime(2026, 2, 1),
                    "cost": Decimal("0.50"),
                    "item": UUID(int=4),
                    "labels": ["tea"],
                }
            ),
            "2026-02-01T00:00:00 2026-01-02 09:30:00 0.50 4 5.5 1",
        )
        if schema:
            submit = client.operation(schema, "post_estimate")
            self.assertEqual(submit(draft={}).data, expected)

    def test_record_defaults(self):
        stub = self.defaults_contract()
        import estimates

        routes = hug.Group()
        routes.post("/estimate")(estimates.estimate)
        client = Local(routes, interface=stub)
        self.check_defaults(client, hug.openapi(routes))
        for field, invalid in [
            ("at", "2026-01-02T00:00:00Z"),
            ("cost", "NaN"),
            ("cost", "bad"),
            ("lines", [{}]),
            ("weight", True),
            ("weight", 2**53 + 1),
        ]:
            doc = hug.openapi(routes)
            props = doc["paths"]["/estimate"]["post"]["requestBody"]["content"][
                "application/json"
            ]["schema"]["properties"]
            if field == "weight":
                props = props["lines"]["items"]["properties"]
            props[field]["default"] = invalid
            with (
                self.subTest(field=field),
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaises(ValueError):
                    client.estimate({})
                send.assert_not_called()

    def test_native_defaults(self):
        from decimal import Decimal
        from uuid import UUID

        routes = hug.Group()

        default_item = UUID(int=3)

        @routes.post("/price")
        def price(amount: Decimal = Decimal("1.20"), item: UUID = default_item) -> str:
            return f"{amount.quantize(Decimal('0.1'))} {item.int}"

        self.assertEqual(Local(routes, interface=routes).price(), "1.2 3")
        self.assertEqual(Local(routes).post("/price").data, "1.2 3")
        for invalid in ("1.20", Decimal("NaN"), Decimal("Infinity")):
            app = hug.Group()

            @app.post("/bad")
            def bad(amount: Decimal = invalid) -> str:
                return str(amount)

            with self.assertRaisesRegex(ValueError, "Decimal default"):
                hug.openapi(app)

    def order_contract(self):
        (self.root / "orders.py").write_text("""from dataclasses import dataclass
__all__ = ["order"]

@dataclass
class Item:
    name: str
    quantity: int = 2
    _private: str = "internal"

def order(items: list[Item]) -> list[Item]:
    return items
""")
        stub = self.root / "orders.pyi"
        stub.write_text("""from typing import TypedDict, Required, NotRequired

class Input(TypedDict, total=False):
    name: Required[str]
    quantity: int

class Output(TypedDict):
    name: str
    quantity: int

def order(items: list[Input]) -> list[Output]: ...
""")
        return stub

    def check_order(self, client):
        items = [{"name": "tea"}, {"name": "rice", "quantity": 0}]
        self.assertEqual(
            client.order(items), [{"name": "tea", "quantity": 2}, items[1]]
        )
        self.assertNotIn("quantity", items[0])

    def test_optional_records(self):
        stub = self.order_contract()
        import orders

        routes = hug.Group()
        routes.post("/order")(orders.order)
        client = Local(routes, interface=stub)
        self.check_order(client)
        submit = client.operation(hug.openapi(routes), "post_order")
        self.assertEqual(
            submit(items=[{"name": "tea"}]).data, [{"name": "tea", "quantity": 2}]
        )
        with patch.object(client, "_describe") as discover:
            for item in (
                {},
                {"name": "tea", "quantity": None},
                {"name": "tea", "_private": "x"},
            ):
                with self.assertRaises(TypeError):
                    client.order([item])
            discover.assert_not_called()
        stub.write_text(
            stub.read_text()
            .replace(", total=False", "")
            .replace("Required[str]", "str")
            .replace("quantity: int", "quantity: NotRequired[int]", 1)
        )
        self.check_order(Local(routes, interface=stub))
        for change in ("private", "default", "duplicate", "missing", "result"):
            doc = hug.openapi(routes)
            op = doc["paths"]["/order"]["post"]
            row = op["requestBody"]["content"]["application/json"]["schema"][
                "properties"
            ]["items"]["items"]
            if change == "private":
                row["properties"]["password"] = {"type": "string"}
            elif change == "default":
                row["properties"]["quantity"]["default"] = False
            elif change == "duplicate":
                row["required"].append("name")
            elif change == "missing":
                row["required"] = ["unknown"]
            else:
                op["responses"]["200"]["content"]["application/json"]["schema"][
                    "items"
                ]["required"].remove("quantity")
            with (
                self.subTest(change=change),
                patch.object(client, "_describe", return_value=doc),
                patch.object(client, "_submit") as send,
            ):
                with self.assertRaises(ValueError):
                    client.order([{"name": "tea"}])
                send.assert_not_called()

    def test_record_stub_restrictions(self):
        for expression in ("1", "flag", "print(1)"):
            self.stub.write_text(
                f"from typing import TypedDict\nclass Row(TypedDict, total={expression}):\n"
                " n: int\ndef quote(item:Row)->Row: ..."
            )
            with self.subTest(total=expression), self.assertRaises(ValueError):
                use.HTTP("http://localhost", interface=self.stub)

        for body in (
            "_hidden: int",
            "password: str",
            "n: int = 1",
            "n: int\n n: str",
            "n: Nested",
            "n: int | str",
            "n: int | None | str",
            "n: int | print(1)",
            "n: int = print(1)",
            "pass",
        ):
            self.stub.write_text(
                "from typing import TypedDict\nclass Row(TypedDict):\n "
                + body
                + "\ndef quote(item:Row)->Row: ..."
            )
            with self.subTest(body=body), self.assertRaises((TypeError, ValueError)):
                use.HTTP("http://localhost", interface=self.stub)
        self.stub.write_text(
            "from typing import TypedDict\nclass R0(TypedDict): n:int\n"
            + "".join(
                f"class R{i}(TypedDict):\n a:R{i - 1}\n b:R{i - 1}\n"
                for i in range(1, 12)
            )
            + "def quote(item:R11)->R11: ..."
        )
        with self.assertRaisesRegex(TypeError, "too large"):
            use.HTTP("http://localhost", interface=self.stub)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_record_mcp(self):
        self.stub.write_text((self.root / "receipts.pyi").read_text())
        self.check_quote(self.select("mcp", 'script="receipts.py"'))
        self.stub.write_text(self.defaults_contract().read_text())
        self.check_defaults(self.select("mcp", 'script="estimates.py"'))
        self.stub.write_text(self.nullable_contract().read_text())
        self.check_nullable(self.select("mcp", 'script="nulls.py"'))
        self.stub.write_text(
            self.stub.read_text().replace(
                "limit: int | None = 5", "limit: int | None = 6"
            )
        )
        drifted = self.select("mcp", 'script="nulls.py"')
        with (
            patch.object(use.MCP, "request") as send,
            self.assertRaisesRegex(ValueError, "verify MCP contract"),
        ):
            drifted.history()
        send.assert_not_called()
        self.stub.write_text(self.order_contract().read_text())
        self.check_order(self.select("mcp", 'script="orders.py"'))
        self.stub.write_text(self.slots().read_text())
        self.check_slot(self.select("mcp", 'script="slots.py"'))

    def test_auth(self):
        app = hug.Group()
        calls = []

        @app.get(
            "/item/{product}",
            requires=hug.auth.bearer(
                lambda token: "buyer" if token == "fixture" else None
            ),
        )
        def item(product: int, user: hug.directives.user) -> int:
            calls.append(user)
            return product

        with self.assertRaises(use.ServiceError) as err:
            Local(app).item(42)
        self.assertEqual(err.exception.response.status_code, 401)
        self.assertFalse(calls)
        self.assertEqual(
            Local(app, headers={"Authorization": "Bearer fixture"}).item(42), 42
        )
        self.assertEqual(calls, ["buyer"])

    def test_stub_only(self):
        self.stub.write_text('raise AssertionError("never evaluate")')
        with self.assertRaises(ValueError):
            use.HTTP("http://localhost", interface=self.stub)
        self.assertNotIn("inventory", sys.modules)
        with self.assertRaises(KeyError):
            hug.use("missing")
        with self.assertRaises(ValueError):
            self.select("missing", "")

    @unittest.skipUnless(importlib.util.find_spec("uvicorn"), "optional uvicorn")
    def test_http(self):
        import api
        import uvicorn
        from hug.asgi import Application

        inventory_stub = self.stub.read_text()
        calendar = self.calendar()
        calendar_stub = self.root / "booking.pyi"
        calendar_stub.write_text(self.stub.read_text())
        self.stub.write_text(inventory_stub)
        api.routes.include(calendar)

        @api.routes.post("/rename_copy")
        def rename_copy(location: Path) -> Path:
            return location.with_suffix(".bak")

        @api.routes.post("/reverse")
        def reverse(values: tuple[int, ...]) -> tuple[int, ...]:
            return values[::-1]

        @api.routes.post("/amounts")
        def amounts(values: list[float]) -> list[float]:
            return values

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            host, port = listener.getsockname()
            endpoint = f"{host}:{port}"
            import receipts

            slot_stub = self.slots()
            import slots

            defaults_stub = self.defaults_contract()
            import estimates

            null_stub = self.nullable_contract()
            import nulls

            order_stub = self.order_contract()
            import orders

            combined = hug.Group()
            combined.post("/estimate")(estimates.estimate)
            combined.post("/revise")(nulls.revise)
            combined.post("/count_items")(nulls.count_items)
            combined.post("/history")(nulls.history)
            combined.post("/order")(orders.order)
            combined.post("/schedule")(slots.schedule)
            combined.include(api.routes)
            combined.post("/quote")(receipts.quote)
            mounted = hug.Group(prefix="/shop")

            @mounted.get("/stock/{item}", versions=range(1, 3))
            def stock(item: int, version: hug.directives.api_version) -> int:
                return version * item

            combined.include(mounted)
            patch_calls = []
            changes = self.patch_contract(patch_calls)
            combined.include(changes)
            choices, role = self.choice_contract()
            combined.include(choices)
            app = Application(combined, host=endpoint)
            server = uvicorn.Server(
                uvicorn.Config(app, lifespan="on", ws="none", log_level="error")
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
                url = "http://" + endpoint
                self.check_choices(use.HTTP(url, interface=choices), role)
                tuples = use.HTTP(url, interface=self.tuple_stub())
                self.assertEqual(tuples.reverse((1, 2)), (2, 1))
                versioned = use.HTTP(url, interface=mounted, version=2)
                self.assertEqual(versioned.stock(6), 12)
                schema = hug.openapi(combined)
                self.check_patch(
                    use.HTTP(url, interface=changes, version=2), schema, patch_calls
                )
                read = versioned.operation(schema, "get_shop_v2_stock_item")
                self.assertEqual(read(item=9).data, 18)
                self.check_defaults(use.HTTP(url, interface=defaults_stub), schema)
                self.check_nullable(use.HTTP(url, interface=null_stub), schema)
                self.check_order(use.HTTP(url, interface=order_stub))
                self.check_slot(use.HTTP(url, interface=slot_stub))
                self.check_quote(use.HTTP(url, interface=self.root / "receipts.pyi"))
                self.check_calendar(use.HTTP(url, interface=calendar_stub))
                self.check_paths(use.HTTP(url, interface=api.routes))
                self.assertEqual(
                    use.HTTP(url, interface=api.routes).amounts([1.5, 2.0]), [1.5, 2.0]
                )
                self.exercise(self.select("http", f'url="{url}"'))
                self.assertEqual(use.HTTP(url, interface=api.routes).get_product(42), 8)
                self.assertEqual(
                    use.HTTP(url, interface=api.inventory).get_product(42), 8
                )
                client = use.HTTP(
                    url, interface=self.stub, description=hug.openapi(api.routes)
                )
                with patch.object(client, "_send", side_effect=TimeoutError) as send:
                    with self.assertRaises(use.OutcomeUnknown):
                        client.reserve(42)
                    send.assert_called_once()
            finally:
                server.should_exit = True
                thread.join(8)
            self.assertFalse(thread.is_alive())

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "Unix sockets")
    def test_socket(self):
        for name in ("get_product", "reserve"):
            endpoint = self.root / (name + ".sock")
            process = self.enterContext(
                subprocess.Popen(
                    [
                        Path(sys.executable).with_name("hug"),
                        "serve",
                        name,
                        "--socket",
                        endpoint,
                    ],
                    cwd=self.root,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            )
            self.addCleanup(process.terminate)
            with selectors.DefaultSelector() as ready:
                ready.register(process.stdout, selectors.EVENT_READ)
                self.assertTrue(ready.select(8), "No socket startup message")
            line = process.stdout.readline()
            if not line:
                process.wait(timeout=5)
                self.fail(process.stderr.read().decode(errors="replace"))
            self.assertIn(f"Serving {name} on ".encode(), line)
            self.assertTrue(endpoint.exists())
        self.exercise(self.select("socket", 'socket="."'))
        discovered = use.Socket(self.root)
        self.assertEqual(discovered.get_product(42), 8)
        self.assertEqual(
            inspect.signature(discovered.reserve).parameters["quantity"].default, 1
        )
        self.assertNotIn("inventory", sys.modules)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK")
    def test_mcp(self):
        self.exercise(self.select("mcp", 'script="inventory.py"'))
        self.assertNotIn("inventory", sys.modules)

    @unittest.skipUnless(importlib.util.find_spec("botocore"), "optional botocore")
    def test_aws_offline(self):
        from hug import _aws, _execution

        path = self.root / "inventory.py"
        contracts = {
            name: _execution.describe(path, name) for name in ("get_product", "reserve")
        }
        loaded = {}
        sent = []

        class Lambda:
            def get_alias(self, **options):
                return {"FunctionVersion": "7"}

            def invoke(self, *, FunctionName, Qualifier, InvocationType, Payload):
                event = json.loads(Payload)
                name = FunctionName.split(":")[-1]
                sent.append((name, Qualifier, event["action"]))
                result = _execution._dispatch(path, contracts[name], event, "7", loaded)
                return {
                    "Payload": BytesIO(_execution.encode(result)),
                    "StatusCode": 200,
                    "ExecutedVersion": "7",
                }

        @contextlib.contextmanager
        def offline(destination):
            yield Lambda(), "fixture"

        with patch.object(_aws, "_client", offline):
            self.exercise(
                self.select(
                    "aws",
                    """account="000000000000"
region="us-west-2"
profile="offline"
functions={reserve="reserve",get_product="get_product"}""",
                )
            )
        self.assertEqual([q for _, q, a in sent if a == "invoke"], ["7"] * 5)

    @unittest.skipUnless(importlib.util.find_spec("mypy"), "optional mypy")
    def test_typing(self):
        def check():
            return subprocess.run(
                [sys.executable, "-m", "mypy", "--follow-imports=skip", "shop.py"],
                cwd=self.root,
                text=True,
                capture_output=True,
                timeout=30,
                check=False,
            )

        with (self.root / "shop.py").open("a") as f:
            f.write("""
from uuid import UUID
from decimal import Decimal
import receipts
receipt = receipts.quote([{"item": UUID(int=1), "price": Decimal("2"), "quantity": 3}])
total: Decimal = receipt["total"]
""")
        good = check()
        self.assertEqual(good.returncode, 0, good.stdout)
        with (self.root / "shop.py").open("a") as f:
            f.write(
                '\ninventory.reserve("bad",quantity=1)\ninventory.reserve(42,3)\nwrong: str = inventory.get_product(42)\n'
            )
            f.write('receipt["_internal"]\nreceipts.quote([{"quantity": 1}])\n')
        bad = check()
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertEqual(bad.stdout.count("error:"), 5, bad.stdout)

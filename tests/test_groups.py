"""Explicit composition must never turn ordinary discovery into publication."""

import unittest
from types import ModuleType

from hug._registry import bindings

import hug
from hug import _worker


class Groups(unittest.TestCase):
    def test_no_implicit_exposure(self):
        module = ModuleType("example")
        module.__file__ = "example.py"
        exec(  # noqa: S102 - fixed declaration
            """import hug
items = hug.Group()
@items.get("/items")
def read():
    raise AssertionError("discovery called the handler")
""",
            vars(module),
        )
        self.assertEqual(bindings(module), ())
        with self.assertRaisesRegex(ValueError, "authored"):
            _worker._select(module, "serve", "read")
        with self.assertRaisesRegex(ValueError, "No matching"):
            _worker._select(module, "dev", "")
        exec("hug.mount(items)", vars(module))  # noqa: S102
        self.assertIs(_worker._select(module, "dev", "")[0][0], module.read)

    def test_two_apps_and_nested_aliases(self):
        users = hug.Group(tags=["users"])

        @users.get("/{user}")
        @users.cli("show", aliases=["read"], defaults={"user": "me"})
        def show(user: str):
            return user

        first, second = hug.Group(prefix="/a"), hug.Group(prefix="/b")
        first.include(users, name="users", prefix="/users")
        second.include(users, prefix="/people", cli=False)
        command, route = bindings(first)
        self.assertEqual(command.name, "users show")
        self.assertEqual(command.aliases, ("users read",))
        self.assertEqual(command.defaults, {"user": "me"})
        self.assertEqual(route.defaults, {})
        self.assertEqual(route.name, "/a/users/{user}")
        self.assertEqual(route.tags, ("users",))
        self.assertEqual([b.name for b in bindings(second)], ["/b/people/{user}"])
        self.assertEqual(show("you"), "you")
        users.get("/later")(show)
        self.assertEqual(bindings(first)[-1].name, "/a/users/later")
        self.assertEqual(bindings(second)[-1].name, "/b/people/later")

    def test_command_cannot_default_a_group_provider(self):
        def deny(request):
            raise PermissionError

        def purge(*, _actor=None):
            self.fail("No handler during registration")

        group = hug.Group(provide={"_actor": deny})
        with self.assertRaisesRegex(ValueError, "purge.*CLI provide=.*_actor"):
            group.cli("purge")(purge)
        self.assertEqual(bindings(group), ())

        child = hug.Group()
        child.cli("purge")(purge)
        child.delete("/purge")(purge)
        with self.assertRaisesRegex(ValueError, "Group providers are HTTP-only"):
            group.include(child)
        self.assertEqual(bindings(group), ())
        group.include(child, cli=False)
        self.assertIs(bindings(group)[0].provide["_actor"], deny)

    def test_command_has_independent_provider(self):
        def deny(request):
            raise PermissionError

        group = hug.Group(provide={"_actor": deny})

        @group.get("/who")
        @group.cli("who", provide={"_actor": lambda request: "local"})
        def who(*, _actor=None) -> str:
            return _actor or "direct"

        self.assertEqual(who(), "direct")
        with hug.TestClient(group) as client:
            self.assertEqual(client.get("/who").status_code, 403)
        result = hug.CliRunner(group).invoke(["who"])
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertIn("local", result.stdout)

    def test_atomic_conflicts(self):
        group, app = hug.Group(), hug.Group()

        def read():
            return 1

        group.get("/one")(read)
        group.cli("two", aliases=["also"])(read)
        app.cli("also")(read)
        with self.assertRaisesRegex(ValueError, "Duplicate CLI"):
            app.include(group)
        self.assertEqual([b.name for b in bindings(app)], ["also"])

    def test_same_path_methods(self):
        group = hug.Group()
        for method in ("get", "put", "patch", "post", "delete", "head", "options"):
            group.route(method, "/items/{item}")(int)
        self.assertEqual(len(bindings(group)), 7)
        with self.assertRaisesRegex(ValueError, "Duplicate PUT"):
            group.put("/items/{item}")(int)
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            group.delete("/items/{other}")(int)
        with self.assertRaises(ValueError):
            group.route("invalid", "/")(int)

    def test_cli_mount_does_not_claim_documentation(self):
        module = ModuleType("example")
        exec(  # noqa: S102 - fixed declarations
            """import hug
tools = hug.Group()
tools.cli("hello")(str)
hug.mount(tools)
api = hug.Group(title="Items")
api.get("/items")(list)
hug.mount(api)
""",
            vars(module),
        )
        self.assertEqual(module.__hug_docs__["title"], "Items")
        self.assertEqual([b.name for b in module.__hug_docs__["bindings"]], ["/items"])

    def test_document_selection_is_independent_of_mount_order(self):
        first, second = hug.Group(), hug.Group(docs=False)
        first.get("/published")(lambda: "listed")
        second.get("/unlisted")(lambda: "omitted")
        for pair in [(first, second), (second, first)]:
            module = ModuleType("shop")
            module.groups = pair
            exec("import hug\nfor group in groups: hug.mount(group)", vars(module))  # noqa: S102
            with hug.TestClient(module) as client:
                self.assertEqual(client.get("/unlisted").json(), "omitted")
                self.assertEqual(
                    list(client.get("/openapi.json").json()["paths"]), ["/published"]
                )

    def test_command_cannot_hide_subcommands(self):
        outer, inner = hug.Group(), hug.Group("users")
        outer.cli("users")(str)
        inner.cli("list")(list)
        with self.assertRaisesRegex(ValueError, "hides"):
            outer.include(inner)


class GroupResources(unittest.TestCase):
    def test_group_module_and_included_lifespans(self):
        module = ModuleType("shop")
        exec(  # noqa: S102 - fixed declarations
            """import hug
events = []
items = hug.Group()
@items.lifespan
def storage():
    events.append("start")
    try:
        yield
    finally:
        events.append("stop")

@items.get("/")
def ready() -> str:
    return events[-1]

root = hug.Group()
root.include(items, prefix="/items")
root.include(items, prefix="/more")
hug.mount(root)
""",
            vars(module),
        )
        for app in (module.root, module):
            module.events.clear()
            with hug.TestClient(app) as client:
                self.assertEqual(client.get("/items").json(), "start")
                self.assertEqual(client.get("/more").json(), "start")
            self.assertEqual(module.events, ["start", "stop"])
        with self.assertRaisesRegex(ValueError, "before"):
            module.items.lifespan(module.storage)

    def test_patch_unset(self):
        app = hug.Group()

        @app.patch("/item")
        def change(label: str | None = hug.UNSET) -> str:
            if label is hug.UNSET:
                return "keep"
            return "clear" if label is None else label

        self.assertEqual(change(), "keep")
        with hug.TestClient(app) as client:
            for body, expected in [
                ({}, "keep"),
                ({"label": None}, "clear"),
                ({"label": "red"}, "red"),
            ]:
                self.assertEqual(client.patch("/item", json=body).json(), expected)
            self.assertEqual(client.patch("/item", json={"label": 1}).status_code, 400)
        op = hug.openapi(app)["paths"]["/item"]["patch"]
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        self.assertNotIn("label", schema.get("required", []))
        self.assertNotIn("default", schema["properties"]["label"])

    def test_patch_non_nullable_omission(self):
        app = hug.Group()
        calls = []

        @app.patch("/stock/{sku}")
        def change(
            sku: int,
            revision: int,
            count: int = hug.UNSET,
            tags: tuple[str, ...] = hug.UNSET,
            *,
            active: bool = hug.UNSET,
        ) -> int:
            calls.append((sku, revision, count, tags, active))
            return len(calls)

        with hug.TestClient(app) as client:
            for data in (
                {},
                {"count": None},
                {"active": None},
                {"tags": None},
                {"tags": [2]},
                {"tags": ["a"] * 129},
                {"count": False},
                {"unknown": True},
            ):
                body = {"revision": 5, **data} if data else {}
                result = client.patch("/stock/2", json=body)
                self.assertEqual(result.status_code, 400, body)
            self.assertEqual(calls, [])
            self.assertEqual(client.patch("/stock/2", json={"revision": 5}).json(), 1)
            self.assertEqual(
                client.patch(
                    "/stock/2",
                    json={"revision": 5, "count": 0, "tags": [], "active": False},
                ).json(),
                2,
            )
        self.assertEqual(
            calls, [(2, 5, hug.UNSET, hug.UNSET, hug.UNSET), (2, 5, 0, (), False)]
        )
        op = hug.openapi(app)["paths"]["/stock/{sku}"]["patch"]
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["required"], ["revision"])
        for name, kind in (
            ("count", "integer"),
            ("tags", "array"),
            ("active", "boolean"),
        ):
            self.assertEqual(schema["properties"][name]["type"], kind)
            self.assertNotIn("default", schema["properties"][name])

    def test_unset_stays_on_patch_body(self):
        def update(count: int = hug.UNSET):
            self.fail("planning must not execute handlers")

        for method, path, options in [
            ("post", "/item", {}),
            ("patch", "/item/{count}", {}),
            ("patch", "/item", {"inputs": {"count": ("header", "X-Count")}}),
        ]:
            app = hug.Group()
            getattr(app, method)(path, **options)(update)
            with self.assertRaisesRegex(ValueError, "hug.UNSET"):
                hug.openapi(app)

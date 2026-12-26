"""Choose an existing request provider, then run exact protected pages on Hug alone."""

import json
import re
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

# Disposable accounts, not a deployable authentication system. The two markers
# distinguish importing a module and invoking a reader from static inspection.
AUTH = b"""from pathlib import Path

Path("imported").touch()

def identify(request) -> str:
    name = {"test moderator": "Ada", "test writer": "Lin"}.get(request.authorization)
    if not name or Path("revoked-" + name).exists():
        raise PermissionError
    return name


def _hidden(request) -> str:
    raise AssertionError("private-canary")


async def background(request) -> str:
    raise AssertionError("async-canary")


def untyped(request):
    raise AssertionError("untyped-canary")
"""
TASKS = b"""import json
from pathlib import Path


def save(text: str, *, _actor: str) -> str:
    if text == "publish" and _actor != "Ada":
        raise PermissionError
    with Path("entries").open("a", encoding="utf-8") as stream:
        print(json.dumps([_actor, text]), file=stream)
    return f"Saved by {_actor}"


def summary():
    Path("read").touch()
    entries = Path("entries")
    lines = entries.read_text(encoding="utf-8").splitlines() if entries.exists() else []
    return [{"count": len(lines)}]
"""
SCOPED = (
    TASKS.partition(b"def summary")[0]
    + b"""def summary(*, _actor: str):
    Path("read").write_text(_actor, encoding="utf-8")
    entries = Path("entries")
    if not entries.exists():
        return []
    rows = map(json.loads, entries.read_text(encoding="utf-8").splitlines())
    return [{"text": text} for owner, text in rows if owner == _actor]
"""
)
PUBLIC = b"""import hug


@hug.page("/about")
def about():
    return hug.heading("Public help")
"""
IMPORTS = b"""from auth import identify
from tasks import save, summary
"""
PAGE = b"""

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    first = hug.form(save, key="first", button="Save above")
    last = hug.form(save, key="last", button="Save below")
    return hug.column(
        first,
        hug.table(
            summary,
            columns=["count"],
            page_size=1,
            refresh_on=first.success,
        ),
        last,
    )
"""
PROVIDER = {"path": "auth.py", "name": "identify"}
LINE = AUTH.splitlines().index(b"def identify(request) -> str:") + 1
FORM = {
    "kind": "form",
    "target": {"path": "tasks.py", "name": "save"},
    "clear_on_success": [],
}
INTENT = {
    "kind": "create_page",
    "name": "home",
    "path": "app.py",
    "route": "/",
    "root": {
        "kind": "column",
        "children": [
            dict(FORM, binding="first", button="Save above"),
            {
                "kind": "table",
                "target": {"path": "tasks.py", "name": "summary"},
                "columns": ["count"],
                "page_size": 1,
                "refresh_on": "first",
            },
            dict(FORM, binding="last", button="Save below"),
        ],
    },
}


class ActorRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Protected page "))
        )
        self.auth = self.root / "auth.py"
        self.tasks = self.root / "tasks.py"
        self.app = self.root / "app.py"
        self.entries = self.root / "entries"
        self.auth.write_bytes(AUTH)
        self.tasks.write_bytes(TASKS)

    def editor(self, source="."):
        return server(
            self.root, HUG, "design", source, "--no-open", python=sys.executable
        )

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def test_candidates_require_a_visible_matching_function_and_never_import(self):
        before = self.files()
        with self.editor() as url:
            catalog = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(catalog) if t["name"] == "identify"]
            [actor] = api(url, "actors")["actors"]
            self.assertEqual(
                actor,
                {"target": target, "file": "auth.py", "name": "identify", "line": LINE},
            )
            self.assertNotIn("canary", json.dumps(catalog))
            self.auth.write_bytes(AUTH.replace(b"identify(request)", b"identify(user)"))
            changed = api(url, "actors")
            self.assertEqual(changed["actors"], [])
            self.assertEqual(changed["targets"][target]["fields"], ["user"])
            self.auth.write_bytes(AUTH)
            restored = api(url, "actors")
            self.assertEqual(restored["actors"], [actor])
            self.assertEqual(restored["targets"][target]["fields"], ["request"])
        with self.editor("tasks.py") as url:
            scoped = api(url, "actors")
            self.assertEqual(scoped["actors"], [])
            self.assertEqual({item["file"] for item in scoped["targets"]}, {"tasks.py"})
            api(url, "create", mode="review", intent=INTENT, actor=PROVIDER, status=409)
        self.assertEqual(self.files(), before)

    def proposed(self, url, attach, scoped=False):
        intent = deepcopy(INTENT)
        if scoped:
            intent["root"]["children"][1]["columns"] = ["text"]
        if not attach:
            return "create", {"intent": intent, "actor": PROVIDER}
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == "about"]
        opened = api(url, "open", target=target)
        operation = {"kind": "attach", "intent": intent, "actor": PROVIDER}
        return "manage", {
            "target": target,
            "revision": opened["revision"],
            "operation": operation,
        }

    def test_provider_errors_and_private_dependencies_never_fall_back_to_public(self):
        for attach in (False, True):
            if attach:
                self.app.write_bytes(PUBLIC)
            with self.subTest(attach=attach), self.editor() as url:
                before = self.files()
                op, draft = self.proposed(url, attach)
                review = api(url, op, mode="review", **draft)
                self.auth.write_bytes(AUTH + b"\n# Changed permissions.\n")
                api(
                    url,
                    op,
                    mode="save",
                    digest=review["digest"],
                    acknowledged=True,
                    status=409,
                    **draft,
                )
                self.assertEqual(
                    self.auth.read_bytes(), AUTH + b"\n# Changed permissions.\n"
                )
                self.auth.write_bytes(AUTH)
                for actor in (
                    None,
                    dict(PROVIDER, name="untyped"),
                    dict(PROVIDER, name="_hidden"),
                ):
                    denied = dict(draft)
                    if attach:
                        denied["operation"] = dict(draft["operation"], actor=actor)
                    else:
                        denied["actor"] = actor
                    error = api(url, op, mode="review", status=409, **denied)
                    self.assertNotIn("canary", error)
                for replacement in (
                    TASKS.replace(b"_actor: str", b'_actor: str = "canary"'),
                    TASKS.replace(b"summary()", b"summary(*, _actor: int)"),
                ):
                    self.tasks.write_bytes(replacement)
                    error = api(url, op, mode="review", status=409, **draft)
                    self.assertNotIn("canary", error)
                    self.assertEqual(self.tasks.read_bytes(), replacement)
                self.tasks.write_bytes(TASKS)
                self.assertEqual(self.files(), before)

    def inspect_guard(self, opened, line=LINE, event="first", scoped=False):
        self.assertTrue(opened["readonly"])
        self.assertEqual(opened["actor"], dict(PROVIDER, line=line))
        self.assertNotIn("canary", json.dumps(opened))
        top, table, bottom = opened["page"]["root"]["children"]
        self.assertEqual([top["binding"], bottom["binding"]], ["first", "last"])
        for form in (top, bottom):
            self.assertEqual(form["fields"], ["text"])
        self.assertEqual(table["properties"]["refresh_on"]["value"], event + ".success")
        source = SCOPED if scoped else TASKS
        controls = []
        for index, (target, binding) in enumerate(
            (("save", "first"), ("summary", None), ("save", "last"))
        ):
            definition = source.index(f"def {target}(".encode())
            controls.append(
                {
                    "node": [index],
                    "target": target,
                    "binding": binding,
                    "path": "tasks.py",
                    "line": len(source[:definition].splitlines()) + 1,
                    "kind": "form" if binding else "table",
                    "receives_actor": bool(binding or scoped),
                }
            )
        self.assertEqual(opened["controls"], controls)

    def test_unresolved_actor_or_dynamic_body_hides_the_layout_until_repair(self):
        original = b"import hug\n" + IMPORTS + PAGE
        self.app.write_bytes(original)
        with self.editor() as url:
            targets = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
            opened = api(url, "open", target=target)
            self.inspect_guard(opened)
            edit = {"op": "button", "path": [0], "value": "Edit"}
            api(
                url,
                "layout",
                target=target,
                revision=opened["revision"],
                mode="review",
                edits=[edit],
                status=409,
            )
            for path, changed in (
                (
                    self.auth,
                    AUTH
                    + b"\ndef identify(request) -> str:\n    return 'ambiguous-canary'\n",
                ),
                (
                    self.app,
                    original.replace(
                        b"    first =",
                        b"    if _actor:\n        return hug.text('dynamic-canary')\n    first =",
                    ),
                ),
            ):
                before = path.read_bytes()
                path.write_bytes(changed)
                blocked = api(url, "open", target=target)
                self.assertEqual(blocked["page"]["root"]["kind"], "opaque")
                self.assertTrue(blocked["readonly"])
                self.assertFalse(blocked.get("actor"))
                self.assertFalse(blocked.get("controls"))
                self.assertNotIn("canary", json.dumps(blocked))
                path.write_bytes(before)
            self.auth.write_bytes(b"# A moved definition.\n" + AUTH)
            repaired = api(url, "open", target=target)
            self.inspect_guard(repaired, LINE + 1)
            self.assertNotEqual(opened["revision"], repaired["revision"])
        self.assertEqual(
            self.files(),
            {
                "auth.py": b"# A moved definition.\n" + AUTH,
                "tasks.py": TASKS,
                "app.py": original,
            },
        )

    def launch(self, attach=False, scoped=False):
        if scoped:
            self.tasks.write_bytes(SCOPED)
        if attach:
            self.app.write_bytes(PUBLIC)
        before = self.files()
        with self.editor() as url:
            op, draft = self.proposed(url, attach, scoped)
            preview = api(url, op, mode="preview", **draft)
            self.assertNotIn("<form", preview["html"])
            self.assertNotIn("<script", preview["html"])
            review = api(url, op, mode="review", **draft)
            notes = "\n".join(review["review"])
            for text in (
                "auth.identify",
                "PermissionError",
                "public inputs [text]",
                "Refresh summary when first succeeds",
                "Form first",
                "Form last",
            ):
                self.assertIn(text, notes)
            self.assertIn("Pass the verified account to tasks.save", notes)
            self.assertIn(
                "Pass the verified account to tasks.summary"
                if scoped
                else "Shared reader tasks.summary receives no account",
                notes,
            )
            self.assertNotIn("No access provider", notes)
            self.assertNotIn("canary", json.dumps(review))
            self.assertIn('provide={"_actor": identify}', review["diff"])
            commit = dict(draft, mode="save", digest=review["digest"])
            api(url, op, status=409, acknowledged=False, **commit)
            self.assertEqual(self.files(), before)
            saved = api(url, op, acknowledged=True, **commit)
            opened = api(url, "open", target=saved["target"])
            self.inspect_guard(opened, scoped=scoped)
            self.assertEqual(opened["page"], review["page"])
        base = PUBLIC if attach else b"import hug\n"
        expected = base.replace(b"import hug\n", b"import hug\n" + IMPORTS) + PAGE
        if scoped:
            expected = expected.replace(b'columns=["count"]', b'columns=["text"]')
        return self.verified(expected, SCOPED if scoped else TASKS)

    def records(self):
        return [
            json.loads(line)
            for line in self.entries.read_text(encoding="utf-8").splitlines()
        ]

    def verified(self, expected, tasks=TASKS):
        self.assertEqual(
            self.files(), {"auth.py": AUTH, "tasks.py": tasks, "app.py": expected}
        )
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        url = self.enterContext(
            server(self.root, worker, "dev", "app.py", python=RUNTIME)
        )
        self.assertTrue((self.root / "imported").exists())
        request(url, status=403)
        request(url, headers={"Authorization": "unknown"}, status=403)
        request(url, headers={"X-Hug-Table": "summary"}, status=403)
        self.assertFalse((self.root / "read").exists())
        self.assertFalse(self.entries.exists())
        return url

    def session(self, url, role, event="first"):
        headers = {
            "Authorization": "test " + role,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        page, cookie = request(url, headers=headers)
        self.assertNotIn('name="_actor"', page)
        self.assertIn(f'data-refresh-on="{event}"', page)
        self.assertEqual(
            re.findall(r'name="_hug_form" value="([^"]+)"', page), ["first", "last"]
        )
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        headers["Cookie"] = cookie.split(";")[0]
        return headers, {"_hug_csrf": token, "_hug_form": "first"}

    def test_repeated_actions_separate_feedback_and_enforce_authority(self):
        url = self.launch()
        ada, first = self.session(url, "moderator")
        lin, second = self.session(url, "writer")
        publish = second | {"text": "publish"}
        request(url, "/", urlencode(publish), lin, 403)
        request(url, "/", urlencode(publish | {"_actor": "Ada"}), lin, 400)
        request(url, "/", urlencode(publish), lin | {"Authorization": ""}, 403)
        self.assertFalse(self.entries.exists())
        for key, value in (("first", "publish"), ("last", "notes")):
            headers = ada | {"X-Hug-Form": key}
            request(
                url,
                "/",
                urlencode(first | {"_hug_form": key, "text": value}),
                headers,
                303,
            )
        for key, other in (("last", "first"), ("first", "last")):
            html = request(url, headers=ada | {"X-Hug-Form": key})[0]
            self.assertIn(f'data-hug-form="{key}"', html)
            self.assertNotIn(f'data-hug-form="{other}"', html)
            self.assertIn("Saved by Ada", html)
            self.assertEqual('data-hug-table="summary"' in html, key == "first")
        request(url, "/", urlencode(second | {"text": "edit"}), lin, 303)
        other = request(url, headers=lin)[0]
        self.assertIn("Saved by Lin", other)
        self.assertNotIn("Saved by Ada", other)
        (self.root / "revoked-Ada").touch()
        request(url, headers=ada, status=403)
        request(url, "/", urlencode(first | {"text": "retry"}), ada, 403)
        request(url, headers=lin)
        self.assertEqual(
            self.records(), [["Ada", "publish"], ["Ada", "notes"], ["Lin", "edit"]]
        )

    def test_reader_filters_rows_by_current_account_on_every_refresh(self):
        url = self.launch(scoped=True)
        ada, first = self.session(url, "moderator")
        lin, second = self.session(url, "writer")
        for headers, fields, text in (
            (ada, first, "Garden plan"),
            (lin, second, "Tool list"),
        ):
            request(url, "/", urlencode(fields | {"text": text}), headers, 303)
        table = ada | {"X-Hug-Table": "summary"}
        mine = request(url, headers=table)[0]
        self.assertIn("Garden plan", mine)
        self.assertNotIn("Tool list", mine)
        request(url, "/?_actor=Lin", headers=table, status=400)
        switched = table | {"Authorization": lin["Authorization"]}
        other = request(url, headers=switched)[0]
        self.assertIn("Tool list", other)
        self.assertNotIn("Garden plan", other)
        (self.root / "revoked-Ada").touch()
        request(url, headers=table, status=403)
        self.assertEqual((self.root / "read").read_text(), "Lin")
        self.assertEqual(self.records(), [["Ada", "Garden plan"], ["Lin", "Tool list"]])

    def test_success_options_require_the_selected_form_and_unchanged_provider(self):
        source = b"import hug\n" + IMPORTS + PAGE
        self.app.write_bytes(source)
        before = self.files()
        with self.editor() as url:
            targets = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
            opened = api(url, "open", target=target)
            selection = {"target": target, "revision": opened["revision"]}
            operation = {
                "kind": "set_form_success",
                "path": [0],
                "clear_on_success": ["text"],
                "focus_on_success": "text",
            }
            for wrong in (
                dict(operation, path=[1]),
                dict(operation, clear_on_success=["_actor"]),
                dict(operation, clear_on_success=["text", "text"]),
                dict(operation, focus_on_success="missing"),
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=wrong,
                    status=409,
                    **selection,
                )
            self.assertEqual(before, self.files())
            review = api(url, "manage", mode="review", operation=operation, **selection)
            self.assertIn("identify from auth.py", " ".join(review["review"]))
            self.auth.write_bytes(AUTH + b"\n# new rule\n")
            api(
                url,
                "manage",
                mode="save",
                operation=operation,
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **selection,
            )
            self.assertEqual(self.app.read_bytes(), source)
            self.auth.write_bytes(AUTH)
            review = api(url, "manage", mode="review", operation=operation, **selection)
            api(
                url,
                "manage",
                mode="save",
                operation=operation,
                digest=review["digest"],
                acknowledged=True,
                **selection,
            )
            changed = api(url, "open", target=target)
            self.assertEqual(changed["actor"], opened["actor"])
            self.assertEqual(changed["controls"], opened["controls"])
            first, table, last = changed["page"]["root"]["children"]
            self.assertEqual(first["properties"]["clear_on_success"]["value"], "text")
            self.assertEqual(first["properties"]["focus_on_success"]["value"], "text")
            self.assertNotIn("focus_on_success", last["properties"])
            self.assertNotIn("clear_on_success", last["properties"])
            self.assertEqual(
                table["properties"]["refresh_on"]["value"], "first.success"
            )
            self.assertEqual(set(self.files()), set(before))

    def test_copy_a_guarded_group_keeps_provider_and_refuses_stale_access(self):
        source = b"""import hug
from auth import identify
from tasks import save, summary

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    writer = hug.form(save)
    return hug.row(
        hug.column(writer, hug.table(summary, columns=["count"], refresh_on=writer.success)),
        hug.row(hug.text("Protected")),
    )
"""
        self.app.write_bytes(source)
        before = self.files()
        with self.editor() as url:
            targets = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
            opened = api(url, "open", target=target)
            current = {"target": target, "revision": opened["revision"]}
            operation = {
                "kind": "copy_component",
                "path": [0],
                "parent": [],
                "index": 1,
            }
            for invalid in (
                dict(operation, path=[0, 1]),
                dict(operation, index=5),
                {"kind": "extract_section", "path": [1], "name": "leak"},
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=invalid,
                    status=409,
                    **current,
                )
            review = api(url, "manage", mode="review", operation=operation, **current)
            self.assertIn("writer_copy.success", review["diff"])
            self.assertEqual(before, self.files())
            self.auth.write_bytes(AUTH + b"\n# revoked\n")
            api(
                url,
                "manage",
                mode="save",
                operation=operation,
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **current,
            )
            self.assertEqual(self.app.read_bytes(), source)
            self.auth.write_bytes(AUTH)
            review = api(url, "manage", mode="review", operation=operation, **current)
            saved = api(
                url,
                "manage",
                mode="save",
                operation=operation,
                digest=review["digest"],
                acknowledged=True,
                **current,
            )
            changed = api(url, "open", target=target)
            self.assertEqual(changed["actor"], opened["actor"])
            self.assertEqual(len(changed["controls"]), 4)
            for key in ("writer", "writer_copy"):
                self.assertIn(
                    f"refresh_on={key}.success".encode(), self.app.read_bytes()
                )
            token = saved["reverse"]
            inverse = api(url, "reverse", token=token)
            api(
                url, "reverse", token=token, digest=inverse["digest"], acknowledged=True
            )
            self.assertEqual(self.files(), before)

    def test_guarded_reconnect_and_rename_keep_provider_and_route(self):
        source = b"import hug\n" + IMPORTS + PAGE
        self.app.write_bytes(source)
        with self.editor() as url:
            targets = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(targets) if t["name"] == "home"]
            initial = target
            for operation, before, after in (
                (
                    {"kind": "connect", "path": [1], "binding": "last"},
                    b"first.success",
                    b"last.success",
                ),
                ({"kind": "rename", "name": "desk"}, b"def home(", b"def desk("),
            ):
                revision = api(url, "open", target=target)["revision"]
                draft = {"target": target, "revision": revision, "operation": operation}
                review = api(url, "manage", mode="review", **draft)
                self.assertIn(after.decode(), review["diff"])
                self.assertNotIn("canary", json.dumps(review))
                self.assertEqual(self.app.read_bytes(), source)
                change = api(
                    url,
                    "manage",
                    mode="save",
                    **draft,
                    digest=review["digest"],
                    acknowledged=True,
                )
                source = source.replace(before, after)
                self.assertEqual(self.app.read_bytes(), source)
                target = change["target"]
                opened = api(url, "open", target=target)
                self.inspect_guard(opened, event="last")
                self.assertEqual(opened["page"]["route"], "/")
            self.assertEqual(opened["name"], "desk")
            api(url, "open", target=initial, status=409)
        url = self.verified(source)
        headers, fields = self.session(url, "moderator", event="last")
        headers["X-Hug-Form"] = "last"
        request(
            url,
            "/",
            urlencode(fields | {"_hug_form": "last", "text": "publish"}),
            headers,
            303,
        )
        self.assertIn('data-hug-table="summary"', request(url, headers=headers)[0])
        self.assertEqual(self.records(), [["Ada", "publish"]])

    def test_attached_page_rejects_identity_switch_without_restricting_help(self):
        url = self.launch(attach=True)
        self.assertIn("Public help", request(url, "/about")[0])
        ada, first = self.session(url, "moderator")
        lin = ada | {"Authorization": "test writer"}
        data = urlencode(first | {"text": "local draft"})
        request(url, "/", data, lin, 409)
        self.assertFalse(self.entries.exists())
        request(url, "/", data, ada, 303)
        switched = request(url, headers=lin)[0]
        for value in ("local draft", "Saved by Ada", first["_hug_csrf"]):
            self.assertNotIn(value, switched)
        request(url, "/", data, ada, 403)
        self.assertEqual(self.records(), [["Ada", "local draft"]])


if __name__ == "__main__":
    unittest.main()

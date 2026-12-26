"""Insert selected controls into existing public and protected pages on disk."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, LINE, PROVIDER, SCOPED
from test_runtime import EXAMPLES, HUG, RUNTIME, SUFFIX, api, request, server

APP = b"""import hug
from auth import identify


@hug.page("/shipping")
def quotes():
    return hug.column(
        hug.heading("Shipping desk"),  # Keep the units beside the form.
        hug.row(hug.text("Rates per kilogram")),
    )


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.column(
        hug.heading("My tasks"),
        hug.text("Only your own tasks appear here"),
    )
"""
TASKS = SCOPED.replace(b"def summary(", b"def mine(")
SHIPPING = (EXAMPLES / "shipping/file.py").read_bytes()
FORM = {
    "kind": "form",
    "target": {"path": "tasks.py", "name": "save"},
    "binding": "editor",
    "button": None,
    "clear_on_success": [],
    "focus_on_success": None,
}
TABLE = {
    "kind": "table",
    "target": {"path": "tasks.py", "name": "mine"},
    "columns": ["text"],
    "page_size": 10,
    "refresh_on": "editor",
}
WITH_FORM = (
    APP.replace(
        b"from auth import identify",
        b"from auth import identify\nfrom tasks import save",
    )
    .replace(
        b"def home(*, _actor):", b"def home(*, _actor):\n    editor = hug.form(save)"
    )
    .replace(b'        hug.text("Only', b'        editor,\n        hug.text("Only')
)
WITH_TABLE = WITH_FORM.replace(
    b"from tasks import save", b"from tasks import save\nfrom tasks import mine"
).replace(
    b"        editor,\n",
    b"""        editor,
        hug.table(
            mine,
            columns=["text"],
            page_size=10,
            refresh_on=editor.success,
        ),
""",
)


class InsertRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Insert page "))
        )
        self.app = self.root / "app.py"
        self.auth = self.root / "auth.py"
        for name, source in self.expected(APP).items():
            (self.root / name).write_bytes(source)

    def expected(self, source, provider=AUTH):
        return {
            "app.py": source,
            "auth.py": provider,
            "tasks.py": TASKS,
            "shipping.py": SHIPPING,
        }

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def draft(self, url, component, index, page="home", parent=()):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == page]
        revision = api(url, "open", target=target)["revision"]
        operation = {
            "kind": "insert",
            "parent": list(parent),
            "index": index,
            "component": component,
        }
        return {"target": target, "revision": revision, "operation": operation}

    def add(self, url, draft, expected, *warnings):
        before = self.files()
        review = api(url, "manage", mode="review", **draft)
        self.assertNotIn("canary", json.dumps(review))
        self.assertNotIn("<form", review["html"])
        for warning in warnings:
            self.assertIn(warning, "\n".join(review["review"]))
        commit = dict(draft, mode="save", digest=review["digest"])
        api(url, "manage", **commit, acknowledged=False, status=409)
        self.assertEqual(self.files(), before)
        result = api(url, "manage", **commit, acknowledged=True)
        self.assertEqual(result["target"], draft["target"])
        self.assertEqual(self.files(), before | {"app.py": expected})
        opened = api(url, "open", target=result["target"])
        self.assertEqual(opened["page"], review["page"])
        self.assertEqual(opened["html"], review["html"])
        return opened

    def live(self, expected, provider=AUTH):
        # Keep all runtime effects in a second copy. Check all files before importing.
        self.assertEqual(self.files(), self.expected(expected, provider))
        copy = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Inserted worker "))
        )
        for name, content in self.files().items():
            (copy / name).write_bytes(content)
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        return server(copy, worker, "dev", "app.py", python=RUNTIME)

    def session(self, url, role=None, route="/"):
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if role:
            headers["Authorization"] = "test " + role
        html, cookie = request(url, route, headers=headers)
        self.assertNotIn('name="_actor"', html)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
        )
        self.assertIn("_hug_csrf", fields)
        headers["Cookie"] = cookie.split(";")[0]
        return fields, headers, html

    def test_page_link_requires_selected_destination_and_unchanged_provider(self):
        link = {"kind": "link", "label": "My tasks", "path": "/"}
        with self.editor() as url:
            for path in [
                "https://example.org",
                "/missing",
                "//example.org",
                "/items/{key}",
            ]:
                draft = self.draft(url, dict(link, path=path), 1, "quotes")
                api(url, "manage", mode="review", status=409, **draft)
            draft = self.draft(url, link, 1, "quotes")
            review = api(url, "manage", mode="review", **draft)
            self.assertIn("grants no access", " ".join(review["review"]))
            self.assertNotIn("href=", review["html"])
            self.auth.write_bytes(AUTH + b"\n# policy changed\n")
            api(
                url,
                "manage",
                mode="save",
                status=409,
                **draft,
                digest=review["digest"],
                acknowledged=True,
            )
        self.auth.write_bytes(AUTH)
        with server(
            self.root,
            HUG,
            "design",
            "app.py:quotes",
            "--no-open",
            python=sys.executable,
        ) as url:
            draft = self.draft(url, link, 1, "quotes")
            for item in [link, {"kind": "column", "children": [link]}]:
                draft["operation"]["component"] = item
                api(url, "manage", mode="review", status=409, **draft)
        self.assertEqual(self.files(), self.expected(APP))

    def test_copy_cannot_republish_an_out_of_scope_destination(self):
        linked = APP.replace(
            b'hug.row(hug.text("Rates per kilogram"))',
            b'hug.row(hug.text("Rates per kilogram"), hug.link("Team", "/"))',
        )
        self.app.write_bytes(linked)
        with server(
            self.root,
            HUG,
            "design",
            "app.py:quotes",
            "--no-open",
            python=sys.executable,
        ) as url:
            rev = api(url, "open", target=0)["revision"]
            for op in [
                {"kind": "duplicate", "name": "copy", "route": "/copy"},
                {"kind": "copy_component", "path": [1], "parent": [], "index": 2},
            ]:
                reason = api(
                    url,
                    "manage",
                    mode="review",
                    operation=op,
                    target=0,
                    revision=rev,
                    status=409,
                )
                self.assertIn("full file", reason)
        self.assertEqual(self.files(), self.expected(linked))

    def test_insert_form_reopen_and_connect_an_account_scoped_reader(self):
        with self.editor() as url:
            opened = self.add(
                url, self.draft(url, FORM, 1), WITH_FORM, "auth.identify", "tasks.save"
            )
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
        with self.live(WITH_FORM) as url:
            request(url, status=403)
            fields, _, page = self.session(url, "moderator")
            key = fields["_hug_form"]
            self.assertNotIn("data-hug-table=", page)

        with self.editor() as url:
            duplicate = self.draft(url, dict(FORM, binding="another"), 2)
            api(url, "manage", mode="review", **duplicate, status=409)
            opened = self.add(
                url,
                self.draft(url, TABLE, 2),
                WITH_TABLE,
                "auth.identify",
                "tasks.mine",
                "editor succeeds",
            )
            self.assertEqual(opened["actor"], dict(PROVIDER, line=LINE))
            self.assertEqual(
                [
                    (c["node"], c["target"], c["receives_actor"])
                    for c in opened["controls"]
                ],
                [([1], "save", True), ([2], "mine", True)],
            )
        with self.live(WITH_TABLE) as url:
            request(url, status=403)
            request(url, headers={"X-Hug-Table": "mine"}, status=403)
            first, ada, page = self.session(url, "moderator")
            self.assertEqual(first["_hug_form"], key)
            self.assertIn(f'data-refresh-on="{key}"', page)
            partial = ada | {"X-Hug-Form": key}
            request(url, "/", urlencode(first | {"text": "Reserve room"}), partial, 303)
            fragment = request(url, headers=partial)[0]
            self.assertIn('data-hug-table="mine"', fragment)
            self.assertIn("Reserve room", fragment)
            second, lin, other = self.session(url, "writer")
            self.assertNotIn("Reserve room", other)
            request(url, "/", urlencode(second | {"text": "publish"}), lin, 403)
            request(url, "/", urlencode(second | {"text": "Draft notes"}), lin, 303)
            for headers, own, hidden in (
                (ada, "Reserve room", "Draft notes"),
                (lin, "Draft notes", "Reserve room"),
            ):
                table = request(url, headers=headers | {"X-Hug-Table": "mine"})[0]
                self.assertIn(own, table)
                self.assertNotIn(hidden, table)
                self.assertNotIn("publish", table)

    def test_provider_body_change_requires_fresh_review_before_insert(self):
        restricted = AUTH.replace(b"not name or", b'not name or name == "Lin" or')
        with self.editor() as url:
            draft = self.draft(url, FORM, 1)
            review = api(url, "manage", mode="review", **draft)
            self.auth.write_bytes(restricted)
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            self.assertEqual(self.files(), self.expected(APP, restricted))
            refreshed = self.draft(url, FORM, 1)
            self.assertNotEqual(refreshed["revision"], draft["revision"])
            fresh = api(url, "manage", mode="review", **refreshed)
            self.assertEqual(fresh["diff"], review["diff"])
            self.assertNotEqual(fresh["digest"], review["digest"])
            self.add(url, refreshed, WITH_FORM, "auth.identify")
        with self.live(WITH_FORM, restricted) as url:
            request(url, headers={"Authorization": "test writer"}, status=403)
            self.session(url, "moderator")

    def test_public_nested_shipping_preserves_guard_comments_and_line_endings(self):
        calculator = dict(
            FORM,
            target={"path": "shipping.py", "name": "calculate_shipping"},
            binding="calculator",
        )
        self.app.write_bytes(APP.replace(b"\n", b"\r\n"))
        expected = (
            APP.replace(
                b"from auth import identify",
                b"from auth import identify\nfrom shipping import calculate_shipping",
            )
            .replace(
                b"def quotes():",
                b"def quotes():\n    calculator = hug.form(calculate_shipping)",
            )
            .replace(b"hug.row(", b"hug.row(calculator, ")
            .replace(b"\n", b"\r\n")
        )
        with self.editor() as url:
            draft = self.draft(url, calculator, 0, page="quotes", parent=[1])
            self.add(url, draft, expected, "No access provider", "calculate_shipping")
        with self.live(expected) as url:
            request(url, status=403)
            fields, headers, html = self.session(url, route="/shipping")
            self.assertLess(html.index("Shipping desk"), html.index("<form"))
            self.assertLess(html.index("<form"), html.index("Rates per kilogram"))
            data = urlencode(fields | {"weight": "10", "international": "true"})
            request(url, "/shipping", data, headers, 303)
            self.assertIn(
                "<pre>45.0</pre>", request(url, "/shipping", headers=headers)[0]
            )

    def test_refuse_missing_link_bad_location_public_writer_and_unknown_provider(self):
        with self.editor() as url:
            for draft in (
                self.draft(url, TABLE, 1),
                self.draft(url, FORM, 3),
                self.draft(url, FORM, 0, parent=[0]),
                self.draft(url, FORM, 1, page="quotes"),
            ):
                api(url, "manage", mode="review", status=409, **draft)
            unknown = AUTH.replace(b"identify(request)", b"identify(user)")
            self.auth.write_bytes(unknown)
            api(url, "manage", mode="review", status=409, **self.draft(url, FORM, 1))
        self.assertEqual(self.files(), self.expected(APP, unknown))


if __name__ == "__main__":
    unittest.main()

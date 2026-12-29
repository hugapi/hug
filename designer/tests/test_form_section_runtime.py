"""One keyed action, two guarded pages and a separate hug-only worker."""

import json
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH
from test_runtime import HUG, RUNTIME, SUFFIX, Project, api, request, server

WRITER = b"""import json
from pathlib import Path


def save_note(item: str, note: str, *, _actor: str) -> str:
    if note == "Retire" and _actor != "Ada":
        raise PermissionError
    with Path("notes.jsonl").open("a", encoding="utf-8") as log:
        print(json.dumps([_actor, item, note]), file=log)
    return "Saved by " + _actor
"""
APP = b"""import hug
from auth import identify
from notes import save_note


def note_form(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.form(
            save_note,
            key="note",
            button="Save & continue",
            clear_on_success=["note"],
            focus_on_success="note",
        ),
    )


@hug.page("/")
def visitors():
    return hug.column(hug.heading("Library"))


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Desk"), key="loans")  # keep


@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.column(hug.heading("Returns"), note_form(title="Return notes"))
"""
TITLE = "Tools & repairs"
UPDATED_TITLE = "Tool care"
INSERT = {
    "kind": "insert_section",
    "section": "note_form",
    "arguments": {"title": TITLE},
    "parent": [],
    "index": 1,
}
EDIT = {
    "kind": "set_section_argument",
    "path": [1],
    "parameter": "title",
    "value": UPDATED_TITLE,
}
PLACED = APP.replace(
    b', key="loans"', b', note_form(title="Tools & repairs"), key="loans"'
)
UPDATED = PLACED.replace(TITLE.encode(), UPDATED_TITLE.encode())


class Inputs(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            field = dict(attrs)
            if field["name"] in self.fields:
                raise AssertionError("Duplicate submitted input")
            self.fields[field["name"]] = field


class GuardedFormSection(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(APP)
        self.auth = self.project / "auth.py"
        self.auth.write_bytes(AUTH)
        self.writer = self.project / "notes.py"
        self.writer.write_bytes(WRITER)
        self.log = self.project / "notes.jsonl"

    def editor(self, scope="."):
        return server(
            self.project, HUG, "design", scope, "--no-open", python=sys.executable
        )

    def check(self, source, auth=AUTH, writer=WRITER):
        # Also catches the provider's import marker, a submission or a draft file.
        self.assertEqual(
            {
                p.name: p.read_bytes() if p.is_file() else None
                for p in self.project.iterdir()
            },
            {"file.py": source, "auth.py": auth, "notes.py": writer},
        )

    def select(self, url, name="desk"):
        targets = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(targets) if t["name"] == name]
        page = api(url, "open", target=target)
        for private in ("notes.jsonl", "Retire", "private-canary"):
            self.assertNotIn(private, json.dumps(page))
        return page, {"target": target, "revision": page["revision"]}

    def test_repair_an_input_across_both_verified_uses(self):
        self.source.write_bytes(PLACED)
        writer = (
            WRITER.replace(b"note: str", b"message: str")
            .replace(b"if note ==", b"if message ==")
            .replace(b"item, note]", b"item, message]")
        )
        self.writer.write_bytes(writer)
        op = {
            "kind": "repair_form_section",
            "section": "note_form",
            "old": "note",
            "new": "message",
        }
        for scope, name in [("file.py:desk", "desk"), (".", "visitors")]:
            with self.editor(scope) as url:
                _, args = self.select(url, name)
                api(url, "manage", mode="review", status=409, operation=op, **args)
        with self.editor() as url:
            _, args = self.select(url)
            for bad in ("_actor", "missing", "note"):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    operation=op | {"new": bad},
                    **args,
                )
            review = api(url, "manage", mode="review", operation=op, **args)
            self.assertEqual([a["name"] for a in review["affected"]], ["returns"])
            self.check(PLACED, writer=writer)
            changed = AUTH + b"# policy changed\n"
            self.auth.write_bytes(changed)
            save = dict(
                mode="save",
                operation=op,
                acknowledged=True,
                digest=review["digest"],
                **args,
            )
            api(url, "manage", status=409, **save)
            self.check(PLACED, auth=changed, writer=writer)
        self.auth.write_bytes(AUTH)
        with self.editor() as url:
            _, args = self.select(url)
            review = api(url, "manage", mode="review", operation=op, **args)
            saved = api(
                url,
                "manage",
                mode="save",
                operation=op,
                acknowledged=True,
                digest=review["digest"],
                **args,
            )
            fixed = PLACED.replace(b'["note"]', b'["message"]').replace(
                b'focus_on_success="note"', b'focus_on_success="message"'
            )
            self.check(fixed, writer=writer)
            token = saved["reverse"]
            undo = api(url, "reverse", token=token)
            self.assertIn("Undo restores the missing input note", undo["review"][0])
            self.assertIn("writer still uses message", undo["review"][0])
            undone = api(
                url, "reverse", token=token, digest=undo["digest"], acknowledged=True
            )
            self.check(PLACED, writer=writer)
            redo = api(url, "reverse", token=undone["reverse"])
            self.assertNotIn("Undo restores", str(redo["review"]))
            self.assertIn("Replace note with message", str(redo["review"]))
            api(
                url,
                "reverse",
                token=undone["reverse"],
                digest=redo["digest"],
                acknowledged=True,
            )
            self.check(fixed, writer=writer)

    def test_only_an_authorized_page_can_add_a_verified_writer(self):
        with self.editor() as url:
            public, visitors = self.select(url, "visitors")
            self.assertFalse(public.get("sections"))
            api(url, "manage", mode="review", status=409, operation=INSERT, **visitors)
            page, desk = self.select(url)
            [helper] = [s for s in page["sections"] if s["name"] == "note_form"]
            self.assertEqual(
                helper["writer"],
                {
                    "target": "save_note",
                    "path": "notes.py",
                    "line": 5,
                    "node": [1],
                    "receives_actor": True,
                },
            )
            self.assertNotIn("reader", helper)
            self.assertEqual(helper["root"]["children"][1]["fields"], ["item", "note"])
            for injected in (
                {"actor": {"path": "auth.py", "name": "identify"}},
                {"writer": helper["writer"]},
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=400,
                    operation=INSERT | injected,
                    **visitors,
                )
            for bad in (
                dict(INSERT, section="save_note"),
                dict(INSERT, arguments={"title": TITLE, "_actor": "Ada"}),
            ):
                api(url, "manage", mode="review", status=409, operation=bad, **desk)
            self.check(APP)
        with self.editor("file.py:desk") as url:
            page, desk = self.select(url)
            self.assertFalse(page.get("sections"))
            api(url, "manage", mode="review", status=409, operation=INSERT, **desk)
            self.check(APP)

    def test_sibling_edits_expire_approval_without_overwriting_any_file(self):
        with self.editor() as url:
            for path, changed in (
                (
                    self.auth,
                    AUTH.replace(b"not name or", b'not name or name == "Lin" or'),
                ),
                (self.writer, WRITER.replace(b'== "Retire"', b'== "Issue"')),
            ):
                _, selected = self.select(url)
                proposal = selected | {"operation": INSERT}
                review = api(url, "manage", mode="review", **proposal)
                original = path.read_bytes()
                path.write_bytes(changed)
                api(
                    url,
                    "manage",
                    mode="save",
                    status=409,
                    digest=review["digest"],
                    acknowledged=True,
                    **proposal,
                )
                self.check(
                    APP,
                    auth=changed if path == self.auth else AUTH,
                    writer=changed if path == self.writer else WRITER,
                )
                path.write_bytes(original)

    def test_key_clash_and_wrong_call_arguments(self):
        clash = APP.replace(b'hug.heading("Desk")', b'hug.form(save_note, key="note")')
        for source, status in (
            (clash, 409),
            (clash.replace(b'key="note")', b'key="short")'), 200),
        ):
            self.source.write_bytes(source)
            with self.editor() as url:
                _, desk = self.select(url)
                api(
                    url,
                    "manage",
                    mode="review",
                    operation=INSERT,
                    status=status,
                    **desk,
                )
                self.check(source)
        self.source.write_bytes(PLACED)
        with self.editor() as url:
            _, desk = self.select(url)
            for op in (
                INSERT,
                dict(EDIT, path=[0]),
                dict(EDIT, path=[1, 1]),
                dict(EDIT, parameter="note"),
                dict(EDIT, parameter="button"),
                dict(EDIT, value=" "),
                {
                    "kind": "set_section_text",
                    "section": "note_form",
                    "path": [0],
                    "value": "Replace",
                },
            ):
                with self.subTest(op=op):
                    api(url, "manage", mode="review", status=409, operation=op, **desk)
                    self.check(PLACED)

    def test_saved_placement_changes_one_title_and_submits_only_visible_fields(self):
        with self.editor() as url:
            other, _ = self.select(url, "returns")
            for operation, before, expected in (
                (INSERT, APP, PLACED),
                (EDIT, PLACED, UPDATED),
            ):
                _, desk = self.select(url)
                proposal = desk | {"operation": operation}
                preview = api(url, "manage", mode="preview", **proposal)
                review = api(url, "manage", mode="review", **proposal)
                self.assertEqual(preview["html"], review["html"])
                self.assertIn("Save &amp; continue", review["html"])
                for active in ("<form", "<input", "<button", "_actor", "notes.jsonl"):
                    self.assertNotIn(active, review["html"])
                effects = " ".join(review["review"])
                for evidence in (
                    '["item","note"]',
                    "save_note",
                    "notes.py",
                    "loans.note",
                    "identify",
                    "auth.py",
                    "receives _actor",
                    "clear note",
                    "focus note",
                ):
                    self.assertIn(evidence, effects)
                save = proposal | {"mode": "save", "digest": review["digest"]}
                api(url, "manage", status=409, acknowledged=False, **save)
                if operation == EDIT:
                    forged = dict(save, operation=dict(EDIT, value="Another title"))
                    api(url, "manage", status=409, acknowledged=True, **forged)
                self.check(before)
                api(url, "manage", acknowledged=True, **save)
                self.check(expected)
                opened, _ = self.select(url)
                self.assertEqual(opened["html"], review["html"])
                self.assertEqual(
                    opened["page"]["root"]["children"][1]["kind"], "form_section"
                )
                [control] = opened["controls"]
                self.assertEqual(control["node"], [1, 1])
                self.assertTrue(control["receives_actor"])
                unchanged, _ = self.select(url, "returns")
                self.assertEqual(unchanged["html"], other["html"])
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        if RUNTIME != sys.executable:
            self.assertFalse(worker.parent.samefile(HUG.parent))
            subprocess.run(
                [
                    RUNTIME,
                    "-IBc",
                    (
                        "from importlib.util import find_spec; "
                        "assert not any(map(find_spec, ['hug_designer', 'hug_studio']))"
                    ),
                ],
                check=True,
                timeout=10,
            )
        with server(self.project, worker, "dev", "file.py", python=RUNTIME) as url:
            request(url, "/desk", status=403)
            request(url, "/returns", status=403)
            self.assertNotIn("<form", request(url)[0])
            self.submissions(url)

    def session(self, url, path, role, key, title):
        headers = {
            "Authorization": "test " + role,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        page, cookie = request(url, path, headers=headers)
        self.assertIn(title, page)
        fields = Inputs(page).fields
        self.assertEqual(list(fields), ["_hug_csrf", "_hug_form", "item", "note"])
        self.assertEqual(fields["_hug_form"]["value"], key)
        headers["Cookie"] = cookie.split(";")[0]
        payload = {
            "_hug_csrf": fields["_hug_csrf"]["value"],
            "_hug_form": key,
            "item": "Desk & café",
            "note": "Retire",
        }
        return headers, payload

    def submissions(self, url):
        lin, first = self.session(url, "/desk", "writer", "loans.note", UPDATED_TITLE)
        ada, other = self.session(url, "/returns", "moderator", "note", "Return notes")
        for extra, status in (
            ({}, 403),
            ({"_actor": "Ada"}, 400),
            ({"_hug_form": "note"}, 409),
        ):
            request(url, "/desk", urlencode(first | extra), lin, status)
        self.assertFalse(self.log.exists())
        request(url, "/desk", urlencode(first | {"note": "Inspect"}), lin, 303)
        receipt = request(url, "/desk", headers=lin)[0]
        self.assertIn("Saved by Lin", receipt)
        fields = Inputs(receipt).fields
        self.assertEqual(fields["item"]["value"], first["item"])
        self.assertEqual(fields["note"]["value"], "")
        self.assertIn("autofocus", fields["note"])
        self.assertNotIn("autofocus", fields["item"])
        request(url, "/returns", urlencode(other), ada, 303)
        (self.project / "revoked-Ada").touch()
        request(url, "/returns", urlencode(other), ada, 403)
        self.assertEqual(
            [
                json.loads(line)
                for line in self.log.read_text(encoding="utf-8").splitlines()
            ],
            [["Lin", "Desk & café", "Inspect"], ["Ada", "Desk & café", "Retire"]],
        )


if __name__ == "__main__":
    unittest.main()

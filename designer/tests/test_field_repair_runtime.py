"""Exercise explicit page field repairs through the installed editor."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, api, server

ORIGINAL = b"""from pathlib import Path
Path("imported").touch()

def send(subject: str, text: str):
    Path("called").touch()
    raise RuntimeError("private-canary")
"""
EDITED = ORIGINAL.replace(b"text: str", b'body: str, note: str = ""').replace(
    b'raise RuntimeError("private-canary")', b'return "private-canary" + body + note'
)
PAGE = """import hug
from posts import send

@hug.page("/")
def home():
    first = hug.form(
        send, key="top", button="text",
        clear_on_success=["subject", "text"],  # café, text
        focus_on_success='text',
    )
    last = hug.form(send, key="bottom", focus_on_success="subject")
    return hug.column(hug.heading("text"), first, last)

@hug.page("/about")
def about():
    return hug.text("About")
""".replace("\n", "\r\n").encode()
PROTECTED = PAGE.replace(
    b'@hug.page("/")\r\ndef home():',
    b'def member(request) -> str:\r\n    raise PermissionError("private-canary")\r\n'
    b'\r\n@hug.page("/", provide={"_actor": member})\r\ndef home(*, _actor):',
)


def expected(source):
    return source.replace(b'"subject", "text"', b'"subject", "body"').replace(
        b"focus_on_success='text'", b"focus_on_success='body'"
    )


class FieldRepairRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Page repair "))
        )
        self.page = self.root / "app.py"
        self.action = self.root / "posts.py"
        self.page.write_bytes(PAGE)
        self.action.write_bytes(ORIGINAL)
        self.side = self.root / "app.hug.toml"
        self.side.write_bytes(b"# private-canary\n")

    def editor(self):
        return server(self.root, HUG, "design", ".", "--no-open", python=sys.executable)

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def target(self, url, name):
        [index] = [
            i
            for i, item in enumerate(api(url, "project")["targets"])
            if item["name"] == name and not item["removed"]
        ]
        return index

    def rename(self, url, local=False):
        index = self.target(url, "home")
        before = api(url, "open", target=index)
        self.assertNotIn("field_repairs", before)
        if local:
            self.page.write_bytes(self.page.read_bytes().replace(ORIGINAL, EDITED))
        else:
            self.action.write_bytes(EDITED)
        current = api(url, "open", target=index)
        self.assertNotEqual(before["revision"], current["revision"])
        self.assertEqual(
            current["field_repairs"],
            [
                {
                    "binding": "first",
                    "function": "send",
                    "old": "text",
                    "choices": ["body", "note"],
                    "clear": True,
                    "focus": True,
                    "baseline": before["revision"],
                }
            ],
        )
        self.assertNotIn("private-canary", json.dumps([before, current]))
        return {
            "target": index,
            "revision": current["revision"],
            "operation": {
                "kind": "repair_field",
                "baseline": before["revision"],
                "binding": "first",
                "old": "text",
                "new": "body",
            },
        }

    def commit(self, url, draft):
        review = api(url, "manage", mode="review", **draft)
        return api(
            url,
            "manage",
            mode="save",
            digest=review["digest"],
            acknowledged=True,
            **draft,
        )

    def reverse(self, url, state):
        token = state["reverse"]
        review = api(url, "reverse", token=token)
        self.assertNotIn("private-canary", json.dumps(review))
        self.assertIn("clear_on_success", review["diff"])
        return api(
            url, "reverse", token=token, digest=review["digest"], acknowledged=True
        )

    def exercise(self, local):
        with self.editor() as url:
            draft = self.rename(url, local)
            original = self.files()
            preview = api(url, "manage", mode="preview", **draft)
            review = api(url, "manage", mode="review", **draft)
            self.assertEqual(review["page"], preview["page"])
            self.assertNotIn("private-canary", json.dumps([preview, review]))
            self.assertNotIn("def send", review["diff"])
            self.assertNotIn("hug.heading", review["diff"])
            _, first, last = review["page"]["root"]["children"]
            self.assertEqual(first["properties"]["focus_on_success"]["value"], "body")
            self.assertEqual(
                first["properties"]["clear_on_success"]["value"], "subject, body"
            )
            self.assertEqual(last["properties"]["focus_on_success"]["value"], "subject")
            self.assertEqual(first["properties"]["button"]["value"], "text")
            save = dict(draft, mode="save", digest=review["digest"])
            api(url, "manage", status=409, **save)
            self.assertEqual(self.files(), original)
            saved = api(url, "manage", acknowledged=True, **save)
            repaired = original | {"app.py": expected(original["app.py"])}
            self.assertEqual(self.files(), repaired)
            opened = api(url, "open", target=saved["target"])
            self.assertEqual(opened["html"], review["html"])
            self.assertNotIn("field_repairs", opened)
            undone = self.reverse(url, saved)
            self.assertEqual(self.files(), original)
            self.reverse(url, undone)
            self.assertEqual(self.files(), repaired)
        self.assertFalse((self.root / "called").exists())
        self.assertFalse((self.root / "imported").exists())

    def test_selected_binding_and_both_success_options_round_trip(self):
        self.exercise(False)

    def test_local_action_body_edits_and_unicode_comments_survive_undo(self):
        self.action.unlink()
        self.page.write_bytes(PAGE.replace(b"from posts import send", ORIGINAL))
        self.exercise(True)

    def test_guessed_binding_or_name_and_mismatched_baseline_are_denied(self):
        with self.editor() as url:
            draft = self.rename(url)
            original = self.files()
            for key, invalid in [
                ("binding", "last"),
                ("old", "subject"),
                ("new", "subject"),
                ("new", "_actor"),
                ("baseline", draft["revision"]),
            ]:
                operation = draft["operation"] | {key: invalid}
                error = api(
                    url,
                    "manage",
                    status=409,
                    mode="review",
                    **(draft | {"operation": operation}),
                )
                self.assertNotIn("private-canary", error)
            review = api(url, "manage", mode="review", **draft)
            different = draft | {"operation": draft["operation"] | {"new": "note"}}
            api(
                url,
                "manage",
                status=409,
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                **different,
            )
            self.assertEqual(self.files(), original)
        with self.editor() as url:
            opened = api(url, "open", target=draft["target"])
            self.assertNotIn("field_repairs", opened)
            api(url, "manage", mode="review", status=409, **draft)
            self.assertEqual(self.files(), original)

    def test_another_window_retires_the_old_review_even_at_identical_bytes(self):
        with self.editor() as url:
            draft = self.rename(url)
            original = self.files()
            first = api(url, "manage", mode="review", **draft)
            save = dict(draft, mode="save", digest=first["digest"], acknowledged=True)
            api(url, "open", target=self.target(url, "about"))
            api(url, "manage", status=409, **save)
            self.action.write_bytes(ORIGINAL)
            fresh = self.rename(url)
            self.assertEqual(draft, fresh)
            second = api(url, "manage", mode="review", **fresh)
            self.assertNotEqual(second["digest"], first["digest"])
            api(url, "manage", status=409, **save)
            third = api(url, "manage", mode="review", **fresh)
            self.assertNotEqual(second["digest"], third["digest"])
            api(url, "manage", status=409, **(save | {"digest": second["digest"]}))
            self.assertEqual(self.files(), original)

    def test_guarded_page_never_supplies_public_repair_evidence(self):
        self.page.write_bytes(PROTECTED)
        with self.editor() as url:
            index = self.target(url, "home")
            before = api(url, "open", target=index)
            self.assertEqual(before["actor"]["name"], "member")
            self.action.write_bytes(EDITED)
            original = self.files()
            current = api(url, "open", target=index)
            self.assertNotIn("field_repairs", current)
            api(
                url,
                "manage",
                status=409,
                mode="review",
                target=index,
                revision=current["revision"],
                operation={
                    "kind": "repair_field",
                    "baseline": before["revision"],
                    "binding": "first",
                    "old": "text",
                    "new": "body",
                },
            )
            self.assertEqual(self.files(), original)

    def test_shadow_import_and_concurrent_layout_edits_need_manual_review(self):
        with self.editor() as url:
            draft = self.rename(url)
            shadow = self.root / "posts.so"
            shadow.write_bytes(b"unloaded")
            before = self.files()
            api(url, "manage", mode="review", status=409, **draft)
            self.assertEqual(self.files(), before)
            shadow.unlink()
            self.page.write_bytes(
                PAGE.replace(b'heading("text")', b'heading("updated")')
            )
            current = api(url, "open", target=draft["target"])
            self.assertNotIn("field_repairs", current)
            before = self.files()
            api(
                url,
                "manage",
                mode="review",
                status=409,
                **(draft | {"revision": current["revision"]}),
            )
            self.assertEqual(self.files(), before)

    def test_reopening_the_saved_page_supports_a_second_explicit_rename(self):
        with self.editor() as url:
            draft = self.rename(url)
            saved = self.commit(url, draft)
            target = saved["target"]
            before = api(url, "open", target=target)
            changed = EDITED.replace(b"body", b"message")
            self.action.write_bytes(changed)
            current = api(url, "open", target=target)
            [repair] = current["field_repairs"]
            self.assertEqual(repair["baseline"], before["revision"])
            self.assertEqual(repair["old"], "body")
            self.assertEqual(repair["choices"], ["message"])
            second = {
                "target": target,
                "revision": current["revision"],
                "operation": {
                    "kind": "repair_field",
                    "baseline": repair["baseline"],
                    "binding": "first",
                    "old": "body",
                    "new": "message",
                },
            }
            change = self.commit(url, second)
            self.assertEqual(
                self.page.read_bytes(), expected(PAGE).replace(b"body", b"message")
            )
            self.reverse(url, change)
            self.assertEqual(self.page.read_bytes(), expected(PAGE))
            self.assertEqual(self.action.read_bytes(), changed)

    def test_external_changes_to_dependencies_block_save_and_undo(self):
        with self.editor() as url:
            draft = self.rename(url)
            review = api(url, "manage", mode="review", **draft)
            save = dict(draft, mode="save", digest=review["digest"], acknowledged=True)
            self.side.write_bytes(b"# external edit\n")
            current = self.files()
            api(url, "manage", status=409, **save)
            self.assertEqual(self.files(), current)
            # Independently reopen both revisions before a new review.
            self.action.write_bytes(ORIGINAL)
            fresh = self.rename(url)
            saved = self.commit(url, fresh)
            undo = api(url, "reverse", token=saved["reverse"])
            self.action.write_bytes(EDITED + b"# another edit\n")
            current = self.files()
            api(
                url,
                "reverse",
                token=saved["reverse"],
                digest=undo["digest"],
                acknowledged=True,
                status=409,
            )
            self.assertEqual(self.files(), current)

    def batch(self, url):
        draft = self.rename(url)
        stale = api(url, "open", target=draft["target"])
        batch = stale["field_batch"]
        top, other = batch["items"]
        for row in (top, other):
            self.assertEqual(row["choices"], ["body", "note"])
            self.assertEqual(row["old"], "text")
        self.assertEqual(top["file"], "app.py")
        self.assertEqual(other["file"], "reply.py")
        self.assertEqual(other["page"], "reply")
        self.assertNotIn("private-canary", json.dumps(batch))
        api(url, "manage", mode="review", status=409, **draft)
        return draft | {
            "operation": {
                "kind": "repair_fields",
                "baseline": batch["baseline"],
                "choices": [
                    {"id": top["id"], "new": "body"},
                    {"id": other["id"], "new": "note"},
                ],
            }
        }

    def sibling(self):
        unpublished = PROTECTED.replace(b"home(", b"guarded(").replace(
            b"about(", b"protected_info("
        )
        (self.root / "private.py").write_bytes(unpublished)
        source = (
            PAGE.replace(b"home(", b"reply(")
            .replace(b"about(", b"more(")
            .replace(b'heading("text")', b'heading("Reply")')
        )
        (self.root / "reply.py").write_bytes(source)
        return source

    def test_repair_two_modules_and_reverse_the_group_without_reverting_python(self):
        sibling = self.sibling()
        with self.editor() as url:
            draft = self.batch(url)
            hand_edited = self.files()
            preview = api(url, "manage", mode="preview", **draft)
            review = api(url, "manage", mode="review", **draft)
            self.assertEqual(preview["html"], review["html"])
            self.assertEqual(preview["affected"], review["affected"])
            [other] = review["affected"]
            self.assertEqual((other["file"], other["name"]), ("reply.py", "reply"))
            self.assertIn("Reply", other["html"])
            self.assertEqual(
                [row["path"] for row in review["files"]], ["app.py", "reply.py"]
            )
            self.assertIn("body", review["files"][0]["diff"])
            self.assertIn("note", review["files"][1]["diff"])
            self.assertNotIn("private-canary", json.dumps(review))
            self.assertEqual(self.files(), hand_edited)
            saved = api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                **draft,
            )
            repaired = hand_edited | {
                "app.py": expected(PAGE),
                "reply.py": expected(sibling).replace(b"body", b"note"),
            }
            self.assertEqual(self.files(), repaired)
            opened = api(url, "open", target=self.target(url, "reply"))
            self.assertEqual(opened["html"], other["html"])
            undo = api(url, "reverse", token=saved["reverse"])
            self.assertEqual(len(undo["files"]), 2)
            self.assertEqual(undo["settings"], "app.py")
            self.assertEqual(undo["name"], "home")
            self.assertEqual(undo["affected"][0]["file"], "reply.py")
            undone = self.reverse(url, saved)
            self.assertEqual(self.files(), hand_edited)
            self.reverse(url, undone)
            self.assertEqual(self.files(), repaired)
        self.assertEqual(self.action.read_bytes(), EDITED)
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / "called").exists())

    def test_incomplete_or_substituted_batch_and_newer_tab_cannot_save(self):
        self.sibling()
        with self.editor() as url:
            draft = self.batch(url)
            before = self.files()
            op = draft["operation"]
            first, last = op["choices"]
            for choices in (
                [first],
                [first, first],
                [first, last | {"id": 7}],
                [first, last | {"new": "_actor"}],
            ):
                bad = draft | {"operation": op | {"choices": choices}}
                api(url, "manage", mode="review", status=409, **bad)
            prior = api(url, "manage", mode="review", **draft)
            tab = api(url, "open", target=draft["target"])
            self.assertNotEqual(tab["field_batch"]["baseline"], op["baseline"])
            api(
                url,
                "manage",
                mode="save",
                digest=prior["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            self.assertEqual(self.files(), before)

    def test_appearance_of_sibling_companion_blocks_reviewed_group(self):
        self.sibling()
        with self.editor() as url:
            draft = self.batch(url)
            review = api(url, "manage", mode="review", **draft)
            (self.root / "reply.hug.toml").write_bytes(b"# Other editor\n")
            current = self.files()
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            self.assertEqual(self.files(), current)

    def test_repeated_forms_can_choose_different_replacements_on_one_page(self):
        source = PAGE.replace(b'focus_on_success="subject"', b'focus_on_success="text"')
        self.page.write_bytes(source)
        with self.editor() as url:
            target = self.target(url, "home")
            api(url, "open", target=target)
            self.action.write_bytes(EDITED)
            opened = api(url, "open", target=target)
            batch = opened["field_batch"]
            self.assertEqual(
                [row["binding"] for row in batch["items"]], ["first", "last"]
            )
            draft = {
                "target": target,
                "revision": opened["revision"],
                "operation": {
                    "kind": "repair_fields",
                    "baseline": batch["baseline"],
                    "choices": [{"id": 1, "new": "note"}, {"id": 0, "new": "body"}],
                },
            }
            saved = self.commit(url, draft)
            self.assertEqual(
                self.page.read_bytes(),
                expected(source).replace(
                    b'focus_on_success="text"', b'focus_on_success="note"'
                ),
            )
            self.reverse(url, saved)
            self.assertEqual(self.page.read_bytes(), source)


if __name__ == "__main__":
    unittest.main()

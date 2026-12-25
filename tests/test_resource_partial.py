"""Run the fixed two-book checks with one server-bound writer for every book."""

import shutil
import tempfile
from pathlib import Path

import test_resource_edit as fixed
from test_runtime import request, server

APP = """
from functools import partial
from pathlib import Path

import hug
from books import identify, lock, rename as commit, require_editor, titles
from hug import _native

prepare = _native.prepare_form
def observe(plan):
    with Path("plans").open("a") as log:
        print(plan[1], file=log)
    return prepare(plan)
_native.prepare_form = observe

def rename(title: str, *, _book_id, _actor):
    if Path("revoked").exists():
        raise PermissionError
    result = commit(_book_id, title, _actor=_actor)
    with Path("writes").open("a") as log:
        print(_actor, _book_id, file=log)
    return result

@hug.page("/books/{book_id}", provide={"_actor": identify})
def edit(book_id: int, *, _actor):
    with lock:
        require_editor(book_id, _actor)
        current = titles[book_id]
    selected = 8 if Path("remapped").exists() else book_id
    action = partial(rename, _book_id=selected)
    editor = hug.form(action, button="Save title")
    if Path("mutate").exists():
        action.keywords["_book_id"] = 8
    return hug.column(hug.text(f"Current title: {current}"), editor)

def record(title: str, *, _resource, _actor):
    if title == "fail":
        raise LookupError(_resource)
    with Path("writes").open("a") as log:
        print(_actor, type(_resource).__name__, _resource, file=log)

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    selected = "7" if Path("text").exists() else 7
    if Path("private").exists():
        selected = "resource-canary"
    return hug.form(partial(record, _resource=selected))

def defaults(title: str, *, _book_id=7):
    raise AssertionError("unsupported writer ran")

def positional(title: str, _book_id):
    raise AssertionError("unsupported writer ran")

@hug.page("/invalid/{mode}", provide={"_actor": identify})
def unsupported(mode: str, *, _actor):
    actions = {
        "actor": partial(rename, _actor="Ada", _book_id=7),
        "public": partial(rename, title="private-canary", _book_id=7),
        "positional": partial(rename, "private-canary", _book_id=7),
        "default": partial(defaults, _book_id=8),
        "nonkeyword": partial(positional, _book_id=8),
        "missing": partial(rename, _other=8),
        "bool": partial(rename, _book_id=True),
        "mutable": partial(rename, _book_id=[7]),
    }
    return hug.form(actions[mode], key="rename")
"""


class DynamicEdit(fixed.ResourceEdit):
    """Inherit the same cross-resource, stale token and authorization exercises."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(fixed.EXAMPLE, self.root)
        (self.root / "app.py").write_text(APP)
        self.writes = self.root / "writes"
        self.errors = self.root / "stderr"
        self.host = self.enterContext(
            server(self.root, "app.py", dev=True, stderr_path=self.errors)
        )

    def test_only_the_public_plan_is_shared_across_resources_and_actors(self):
        for path, actor, title in (
            (fixed.HISTORY, fixed.LIN, "Archive"),
            (fixed.GARDENS, fixed.ADA, "Greenhouses"),
            (fixed.HISTORY, fixed.ADA, "Atlas"),
        ):
            headers, page = self.load(path, actor)
            self.assertEqual(
                request(self.host, fixed.submission(page, title), path=path, **headers)[
                    0
                ],
                303,
            )
        self.titles("Atlas", "Greenhouses")
        self.assertEqual(
            self.writes.read_text().splitlines(), ["Lin 7", "Ada 8", "Ada 7"]
        )
        self.assertEqual((self.root / "plans").read_text().splitlines(), ["rename"])

    def test_copy_binding_and_reject_private_overrides(self):
        (self.root / "mutate").touch()
        headers, page = self.load(fixed.HISTORY, fixed.ADA)
        self.assertNotIn("_book_id", page)
        submitted = fixed.submission(page, "New title")
        status, _, _ = request(
            self.host, submitted | {"_book_id": "8"}, path=fixed.HISTORY, **headers
        )
        self.assertEqual(status, 400)
        self.assertFalse(self.writes.exists())
        self.assertEqual(
            request(self.host, submitted, path=fixed.HISTORY, **headers)[0], 303
        )
        self.assertEqual(self.writes.read_text(), "Ada 7\n")
        self.titles("New title", "Modern Gardens")

    def test_same_url_and_function_cannot_retarget_an_old_form(self):
        headers, page = self.load(fixed.HISTORY, fixed.ADA)
        submitted = fixed.submission(page, "Unwanted")
        changed = self.root / "remapped"
        changed.touch()
        self.assertEqual(
            request(self.host, submitted, path=fixed.HISTORY, **headers)[0], 409
        )
        self.assertFalse(self.writes.exists())
        self.load(fixed.HISTORY, headers)
        changed.unlink()
        self.assertEqual(
            request(self.host, submitted, path=fixed.HISTORY, **headers)[0], 403
        )
        self.titles("Local History", "Modern Gardens")

    def test_new_target_never_receives_old_feedback(self):
        headers, page = self.load(fixed.HISTORY, fixed.ADA)
        self.assertEqual(
            request(
                self.host,
                fixed.submission(page, "Atlas"),
                path=fixed.HISTORY,
                **headers,
            )[0],
            303,
        )
        (self.root / "remapped").touch()
        _, refreshed = self.load(fixed.HISTORY, headers)
        self.assertNotIn("Renamed book 7.", refreshed)
        self.assertNotIn('value="Atlas"', refreshed)
        self.assertEqual(self.writes.read_text(), "Ada 7\n")

    def test_bound_values_preserve_python_type_in_dispatch_identity(self):
        headers, page = self.load("/desk", fixed.ADA)
        values = fixed.submission(page, "Atlas") | {"_hug_form": "record"}
        (self.root / "text").touch()
        self.assertEqual(request(self.host, values, path="/desk", **headers)[0], 409)
        self.assertFalse(self.writes.exists())
        _, fresh = self.load("/desk", headers)
        current = fixed.submission(fresh, "Atlas") | {"_hug_form": "record"}
        self.assertEqual(request(self.host, current, path="/desk", **headers)[0], 303)
        self.assertEqual(self.writes.read_text(), "Ada str 7\n")

    def test_literal_page_keeps_bound_value_out_of_html_and_exceptions(self):
        (self.root / "private").touch()
        headers, page = self.load("/desk", fixed.ADA)
        current = fixed.submission(page, "fail") | {"_hug_form": "record"}
        status, _, body = request(self.host, current, path="/desk", **headers)
        self.assertEqual(status, 500)
        self.assertNotIn("resource-canary", page + body + self.errors.read_text())
        self.assertFalse(self.writes.exists())

    def test_writer_can_still_deny_after_render(self):
        headers, page = self.load(fixed.HISTORY, fixed.ADA)
        (self.root / "revoked").touch()
        status, _, body = request(
            self.host, fixed.submission(page, "Unwanted"), path=fixed.HISTORY, **headers
        )
        self.assertEqual(status, 403)
        self.assertNotIn("Unwanted", body)
        self.assertFalse(self.writes.exists())
        self.titles("Local History", "Modern Gardens")

    def test_invalid_partial_bindings_never_render_a_form(self):
        for mode in (
            "actor",
            "public",
            "positional",
            "default",
            "nonkeyword",
            "missing",
            "bool",
            "mutable",
        ):
            with self.subTest(mode=mode):
                status, _, body = request(
                    self.host, path=f"/invalid/{mode}", **fixed.LIN
                )
                self.assertEqual(status, 500)
                self.assertNotIn("_hug_csrf", body)
                self.assertNotIn("private-canary", body)
        self.assertFalse(self.writes.exists())

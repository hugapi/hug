"""A reference selects by identity and rechecks visibility on submit."""

import unittest
from dataclasses import dataclass
from typing import Annotated

import hug
from hug import _native, _worker


@dataclass
class Project:
    title: str
    _owner: str
    token: str = "internal"


class References(unittest.TestCase):
    def setUp(self):
        self.projects = hug.store.memory().collection("projects", Project)
        self.mine = self.projects.add(Project("Sketch", "A"))
        self.other = self.projects.add(Project("Sketch", "B"))

    def test_labels_and_scope(self):
        for label in ("token", "_owner", "unknown"):
            with self.assertRaises(ValueError):
                hug.Reference(self.projects, label=label)
        ref = hug.Reference(self.projects, label="title", owner="_owner")
        with self.assertRaises(PermissionError):
            ref.search()
        self.assertEqual(
            ref.search("ETC", actor="A").items,
            ({"id": str(self.mine), "label": "Sketch"},),
        )
        with self.assertRaises(hug.store.Conflict):
            ref.resolve(self.other, actor="A")

    def test_stale_submission(self):
        calls = []
        ref = hug.Reference(self.projects, label="title")

        def save(project: Annotated[int, ref]):
            calls.append(project)

        plan = _worker._handler(
            save, _worker.resolved_signature(save), "form", None, lambda x: x
        )
        self.assertEqual(plan[3].references, {"project": ref})
        form = _native.desktop_form(plan)
        self.assertEqual(form.submit({"project": str(self.mine)})["status"], "ok")
        self.projects.delete(self.mine, 1)
        refused = form.submit({"project": str(self.mine)})
        self.assertEqual(refused["status"], "invalid", refused)
        self.assertIn("project", refused["errors"])
        self.assertEqual(calls, [self.mine])


if __name__ == "__main__":
    unittest.main()

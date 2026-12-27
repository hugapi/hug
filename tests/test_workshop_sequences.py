"""Model two people editing a fictional session against independent handles."""

import runpy
import unittest
from contextlib import chdir
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import hug

APP = Path(__file__).resolve().parents[1] / "examples/workshop_team/app.py"


class WorkshopSequences(unittest.TestCase):
    def test_short_histories_preserve_identity_and_refuse_stale_or_invalid_edits(self):
        start = datetime(2026, 5, 1, tzinfo=UTC)
        finish = start + timedelta(minutes=10)
        changes = {
            "finish": finish,
            "early": start - timedelta(seconds=1),
            "reopen": None,
        }
        # Each history starts from its own database, with both clients at v1.
        for history in product(
            ("finish", "early", "reopen", "note", "reload"), repeat=3
        ):
            with (
                self.subTest(history=history),
                TemporaryDirectory() as folder,
                chdir(folder),
            ):
                workshop = runpy.run_path(str(APP))
                project = workshop["projects"].add(workshop["Project"]("Desk", "Kim"))
                record = workshop["Session"](project, "Cut", start, "Kim", "Kim")
                table = workshop["sessions"]
                key = table.add(record)
                other = table.add(record)
                untouched = table.get(other)
                observed = {"Kim": 1, "Jo": 1}
                version, end, note = 1, None, ""
                for i, action in enumerate(history):
                    actor = ("Kim", "Jo", "Kim")[i]
                    # Reopen even between adjacent actions. Each person retains
                    # only the revision they saw or successfully saved.
                    client = runpy.run_path(str(APP))["sessions"]
                    target = changes.get(action, end)
                    if action == "reload":
                        observed[actor] = client.get(key).revision
                    else:
                        save = partial(
                            client.update,
                            key,
                            observed[actor],
                            note=str(i),
                            completed=target,
                            edited_by=actor,
                        )

                        if observed[actor] != version:
                            with self.assertRaises(hug.store.Conflict):
                                save()
                        elif action == "early" or (
                            action == "reopen" and end is not None
                        ):
                            with self.assertRaises(hug.InputError):
                                save()
                        else:
                            saved = save()
                            version += 1
                            observed[actor] = saved.revision
                            end, note = target, str(i)

                    self.assertEqual(len(table.snapshots().items), 2)
                    self.assertEqual(table.get(other), untouched)
                    current = table.get(key)
                    self.assertEqual((current.id, current.revision), (key, version))
                    self.assertEqual(
                        (current.record.project, current.record.started),
                        (project, start),
                    )
                    self.assertEqual(
                        (current.record.completed, current.record.note), (end, note)
                    )

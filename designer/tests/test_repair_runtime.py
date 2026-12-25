"""Installed rename repair on temporary, intentionally unimportable projects."""

import json
import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, TRIPWIRE, Project, api, server

SAVED = b"""[calculate_shipping]
button = "Estimate"
order = ["international", "weight"]
[calculate_shipping.fields.weight]
label = "Mass (kg)"
hint = "Include packaging"
[sibling]
button = "sibling-canary"
"""
RENAMED = TRIPWIRE.replace(b"weight", b"mass")
REMAP = {"fields": {"weight": "mass"}, "order": "remap"}
DISCARD = {"fields": {"weight": None}, "order": "reset"}


class RepairRuntime(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(TRIPWIRE)
        self.settings.write_bytes(SAVED)

    def designer(self):
        return server(
            self.project, HUG, "design", NAME, "--no-open", python=sys.executable
        )

    def check_disk(self, settings=SAVED, source=RENAMED):
        self.assertEqual(self.settings.read_bytes(), settings)
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.settings, self.source])

    def rename(self, url):
        first = api(url, "open", target=0)
        self.assertIn("Mass (kg)", first["html"])
        self.source.write_bytes(RENAMED)
        opened = api(url, "open", target=0)
        self.assertNotEqual(opened["revision"], first["revision"])
        for text in ["canary", "_actor", "Mass (kg)", "Estimate", "Include packaging"]:
            self.assertNotIn(text, json.dumps(opened))
        self.assertEqual(
            opened["repair"],
            {
                "stale": {"weight": ["label", "hint", "order"]},
                "fields": ["mass", "international"],
                "candidates": ["mass"],
                "order": ["international", "weight"],
            },
        )
        self.check_disk()
        return {"target": 0, "revision": opened["revision"]}

    def test_repair_reviews_exact_remap_or_discard_and_preserves_behavior(self):
        for plan in (REMAP, DISCARD):
            self.source.write_bytes(TRIPWIRE)
            self.settings.write_bytes(SAVED)
            with self.subTest(plan=plan), self.designer() as url:
                draft = self.rename(url)
                review = api(url, "repair", mode="review", plan=plan, **draft)
                self.assertIn("weight", review["diff"])
                self.assertNotIn("sibling-canary", json.dumps(review))
                self.assertIn('name="mass"', review["html"])
                self.assertNotIn('name="weight"', review["html"])
                self.assertEqual("Mass (kg)" in review["html"], plan == REMAP)
                self.check_disk()
                other = DISCARD if plan == REMAP else REMAP
                save = dict(draft, digest=review["digest"], mode="save")
                api(url, "repair", plan=other, status=409, **save)
                self.check_disk()
                saved = api(url, "repair", plan=plan, **save)
                self.assertEqual(saved["html"], review["html"])
                for key, value in review["form"].items():
                    self.assertEqual(saved[key], value, key)
                api(url, "repair", plan=plan, status=409, **save)
            expected = tomllib.loads(SAVED.decode())
            entry = expected[NAME]
            if plan == REMAP:
                entry["order"][-1] = "mass"
                entry["fields"]["mass"] = entry["fields"].pop("weight")
            else:
                del entry["order"], entry["fields"]
            self.assertEqual(tomllib.loads(self.settings.read_text()), expected)
            self.assertEqual(self.preview(), saved["html"])
            self.check_disk(self.settings.read_bytes())

    def test_stale_revision_and_guessed_plans_do_not_write(self):
        with self.designer() as url:
            draft = self.rename(url)
            for op in ("review", "preview"):
                api(url, op, status=409, overrides={}, **draft)
            for fields in ({}, {"weight": "_actor"}, {"weight": "international"}):
                plan = dict(REMAP, fields=fields)
                api(url, "repair", mode="review", status=409, plan=plan, **draft)
            review = api(url, "repair", mode="review", plan=REMAP, **draft)
            self.check_disk()
            external = SAVED + b"# hand-edited\n"
            self.settings.write_bytes(external)
            api(
                url,
                "repair",
                plan=REMAP,
                mode="save",
                digest=review["digest"],
                status=409,
                **draft,
            )
            api(url, "open", target=0, status=409)
            current = api(url, "status", target=0)["revision"]
            api(
                url,
                "repair",
                plan=REMAP,
                mode="review",
                target=0,
                revision=current,
                status=409,
            )
            self.check_disk(external)

    def test_another_window_replacing_the_baseline_invalidates_old_reviews(self):
        with self.designer() as url:
            draft = self.rename(url)
            self.assertEqual(api(url, "open", target=0)["revision"], draft["revision"])
            self.assertEqual(
                api(url, "status", target=0)["revision"], draft["revision"]
            )
            reviewed = api(url, "repair", mode="review", plan=REMAP, **draft)
            for mode, extras in [
                ("save", {}),
                ("review", {"digest": reviewed["digest"]}),
                ("save", {"digest": "wrong"}),
            ]:
                api(url, "repair", mode=mode, plan=REMAP, **draft, **extras, status=409)
            self.check_disk()
            # A second window opens a valid form, then the files return to the
            # exact bytes seen by the first window.
            self.source.write_bytes(TRIPWIRE)
            fresh = self.rename(url)
            self.assertNotEqual(draft["revision"], fresh["revision"])
            for request in (draft, fresh):
                api(
                    url,
                    "repair",
                    mode="save",
                    digest=reviewed["digest"],
                    status=409,
                    plan=REMAP,
                    **request,
                )
            self.check_disk()

    def test_cold_invalid_files_do_not_expose_unknown_keys_or_values(self):
        self.source.write_bytes(RENAMED)
        with self.designer() as url:
            for invalid in (
                SAVED,
                b"[calculate_shipping.fields._canary]\nlabel = 'canary'\n",
                b"[calculate_shipping]\nhandler_canary = 'canary'\n",
                b"not = [ 'broken-canary'\n",
            ):
                self.settings.write_bytes(invalid)
                message = api(url, "open", target=0, status=409)
                self.assertNotIn("canary", message)
                revision = api(url, "status", target=0)["revision"]
                target = {"target": 0, "revision": revision, "status": 409}
                for op in ("preview", "review"):
                    self.assertNotIn("canary", api(url, op, overrides={}, **target))
                self.assertNotIn(
                    "canary", api(url, "repair", plan=REMAP, mode="review", **target)
                )
                self.check_disk(invalid)


if __name__ == "__main__":
    unittest.main()

"""Local sign-in stays explicit and rejects an incomplete roster."""

import os
import secrets
import unittest
from unittest.mock import patch

from hug._providers import Request, identify


class Members(unittest.TestCase):
    def setUp(self):
        self.first = secrets.token_hex(16)
        self.second = secrets.token_hex(32)
        self.members = {"A": "WORK_FIRST", "B": "WORK_SECOND"}
        self.enterContext(
            patch.dict(os.environ, WORK_FIRST=self.first, WORK_SECOND=self.second)
        )

    def actor(self, supplied):
        return identify(lambda request: request.member_from_env(self.members), supplied)

    def test_select_by_exact_token_and_recheck_current_roster(self):
        self.assertEqual(self.actor(self.first), "A")
        self.assertEqual(self.actor(self.second), "B")
        self.assertNotIn(self.first, repr(Request(self.first)))
        for supplied in (
            None,
            "",
            "A",
            "Bearer " + self.first,
            self.first + " ",
            "🐨",
            self.second[:-1],
        ):
            with self.assertRaises(PermissionError):
                self.actor(supplied)
        os.environ["WORK_FIRST"] = secrets.token_hex(32)
        with self.assertRaises(PermissionError):
            self.actor(self.first)
        self.assertEqual(self.actor(os.environ["WORK_FIRST"]), "A")

    def test_bad_roster_denies_every_member_even_after_a_match(self):
        del os.environ["WORK_SECOND"]
        with self.assertRaises(PermissionError):
            self.actor(self.first)
        for bad in ("", "short", self.first, "0" * 33, "z" * 32, "0" * 130):
            os.environ["WORK_SECOND"] = bad
            with self.assertRaises(PermissionError) as failure:
                self.actor(self.first)
            self.assertEqual(failure.exception.args, ())

    def test_refuse_a_secret_as_identity_and_malformed_declarations(self):
        for members in (
            {self.first: "WORK_FIRST"},
            {self.second: "WORK_FIRST", "B": "WORK_SECOND"},
            {"": "WORK_FIRST"},
            {"A": "bad=name"},
            {},
            None,
        ):
            with self.assertRaises(PermissionError):
                Request(self.first).member_from_env(members)

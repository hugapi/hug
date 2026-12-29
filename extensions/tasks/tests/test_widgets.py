import unittest

from hug_tasks.widgets import graphical, terminal


class Widgets(unittest.TestCase):
    def test_state_counts(self):
        for display in (graphical, terminal):
            display(states={"reconciled": 1, "failed": 2, "incompatible": 3})
            display(states={})
            for invalid in ({"private": 1}, {"queued": -2}, {"running": True}):
                with self.assertRaisesRegex(ValueError, "public task states"):
                    display(states=invalid)

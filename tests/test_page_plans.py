"""Only stable, unbound descriptions survive multiple requests."""

import re
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from pathlib import Path
import inspect
import hug
from hug import _native

def count(event):
    with Path("log").open("a") as log:
        print(event,file=log)

original = _native.prepare_form
def prepare(handler):
    count("compile")
    return original(handler)
_native.prepare_form = prepare

def identity(request):
    count("identify")
    return "Lin" if request.authorization else "Ada"

def send(note:str, *, _actor):
    count(_actor)
    if note == "large":
        return "oversized" * 20000
    return _actor

def recent():
    count("read")
    return [{"label":"One"}]

signature=inspect.signature
def trace(fn,*args,**kwargs):
    if fn is recent or fn is send:
        count(fn.__name__ + " signature")
    return signature(fn,*args,**kwargs)
inspect.signature=trace

@hug.page("/", provide={"_actor":identity})
def home(*, _actor):
    return hug.column(hug.form(send),hug.table(recent))
"""


class PagePlans(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        (self.root / "app.py").write_text(APP)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def events(self):
        return (self.root / "log").read_text().splitlines()

    def submit(self, headers, note):
        status, cookie, page = request(self.host, **headers)
        self.assertEqual(status, 200)
        form = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "_hug_form": "send",
            "note": note,
        }
        headers = headers | {"Cookie": cookie.split(";")[0]}
        self.assertEqual(request(self.host, form, **headers)[0], 303)
        return request(self.host, **headers)[2]

    def test_only_descriptions_are_reused(self):
        self.assertIn("Ada", self.submit({}, "hello"))
        self.assertIn("Lin", self.submit({"Authorization": "test"}, "hello"))
        self.assertEqual(request(self.host, **{"X-Hug-Table": "recent"})[0], 200)
        events = self.events()
        for event in ["recent signature", "send signature", "compile", "Ada", "Lin"]:
            self.assertEqual(events.count(event), 1, events)
        self.assertEqual(events.count("identify"), 7)
        self.assertEqual(events.count("read"), 5)

    def test_oversized_success_does_not_invite_replay(self):
        page = self.submit({}, "large")
        self.assertNotIn("oversized", page)
        self.assertIn("Saved. The result was too large", page)
        self.assertEqual(self.events().count("Ada"), 1)

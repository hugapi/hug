"""Exercise fresh, same-provider guarded views with an installed core."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path

from hug import _worker

runtime = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
SOURCE = """import hug
actor = "Ari"
target = "/history"
calls = []
access = []
hidden = False

def identify(request):
    access.append(request.authorization)
    if not actor:
        raise PermissionError
    return actor

def other(request):
    calls.append("other")
    return "Manager"

def save(note: str, *, _actor):
    calls.append(("save", _actor, note))
    return "Saved"

def recent(*, _actor):
    calls.append(("read", _actor))
    return [{"title": "Spare"}]

@hug.page("/manager", provide={"_actor": other})
def private(*, _actor):
    calls.append("manager")
    return hug.heading("Other department")

@hug.page("/plain")
def public():
    calls.append("public")
    return hug.heading("Unauthenticated")

@hug.page("/history", provide={"_actor": identify})
def history(*, _actor):
    if hidden:
        raise PermissionError("private detail")
    return hug.column(hug.heading("History"), hug.table(recent, key="items", columns=["title"]))

@hug.page("/team", provide={"_actor": identify})
def team(*, _actor):
    entry = hug.form(save)
    return hug.column(entry, hug.link("Inbox", "/"),
        hug.table(recent, key="items", columns=["title"], refresh_on=entry.success, notify_peers="team"))

@hug.page("/", provide={"_actor": identify})
def inbox(*, _actor):
    return hug.column(hug.heading("Desk"),
        hug.form(save, key="note"),
        hug.link("History", target), hug.link("Staff", "/manager"),
        hug.link("External", "/plain"))
"""


class ProtectedNavigation(unittest.TestCase):
    def start(self, *, web=True, route="/", source=SOURCE):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "example.py"
        path.write_text(source)
        self.module = _worker._load(path)
        app = runtime["Session"]()
        runtime["prepare"](
            app,
            self.module,
            path,
            None,
            lambda x: x,
            None,
            {"sign_in": True, "page": route},
        )
        if web:
            app = runtime["_WebAccounts"](app)
            self.addCleanup(app.close)
        self.send = app.respond
        self.assertEqual(self.send({"action": "open"}), {"sign_in": route})
        self.signed = self.send({"action": "sign_in", "authorization": "fictional"})
        self.access = self.signed["access"]

    @property
    def link(self):
        return self.signed["root"]["children"][2]["path"]

    def request(self, action, page, **fields):
        return self.send(
            {
                "action": action,
                "access": self.access,
                "view": page["navigation"]["view"],
                **fields,
            }
        )

    def test_fresh_back_and_per_view_operations(self):
        for web in (True, False):
            with self.subTest(web=web):
                self.start(web=web)
                origin = self.signed
                self.assertTrue(origin["navigation"]["protected"])
                self.assertFalse(origin["navigation"]["back"])
                for path in ("/manager", "/plain", "/team", "/history"):
                    self.assertNotIn(path, json.dumps(origin))
                    self.assertIn("error", self.request("navigate", origin, path=path))
                self.assertIn("error", self.request("back", origin))
                self.assertIn(
                    "error",
                    self.request("navigate", origin, path=self.link, note="private"),
                )
                history = self.request("navigate", origin, path=self.link)
                self.assertTrue(history["navigation"]["back"])
                self.assertEqual(history["navigation"]["route"], self.link)
                self.assertNotIn("/history", json.dumps(history))
                self.assertEqual(self.send({"action": "open"}), {"sign_in": "/"})
                self.assertFalse(self.module.calls)
                self.assertNotIn("access", history)
                self.assertNotIn("fictional", json.dumps(history))
                self.assertIn("error", self.request("read", origin, id="items"))
                self.assertIn("rows", self.request("read", history, id="items"))
                self.assertIn(
                    "error", self.request("navigate", history, path=self.link)
                )
                again = self.request("back", history)
                self.assertFalse(again["navigation"]["back"])
                self.assertNotEqual(
                    again["navigation"]["route"], origin["navigation"]["route"]
                )
                self.assertNotEqual(again["root"]["children"][2]["path"], self.link)
                self.assertIn("error", self.request("navigate", again, path=self.link))
                write = {"id": "note", "values": {"note": "Done"}}
                self.assertIn("error", self.request("submit", origin, **write))
                self.assertIn("error", self.request("submit", history, **write))
                self.assertIn(
                    "error",
                    self.send({"action": "submit", "access": self.access, **write}),
                )
                self.assertEqual(
                    self.request("submit", again, **write), {"result": "Saved"}
                )
                self.assertEqual(
                    self.module.calls, [("read", "Ari"), ("save", "Ari", "Done")]
                )
                self.assertEqual(set(self.module.access), {"fictional"})

    def test_recheck_source_and_target_before_showing_another_view(self):
        for field, value in (
            ("target", "/team"),
            ("actor", None),
            ("actor", "June"),
            ("hidden", True),
        ):
            with self.subTest(field=field, value=value):
                self.start()
                setattr(self.module, field, value)
                reply = self.request("navigate", self.signed, path=self.link)
                self.assertTrue(reply["denied"])
                self.assertNotIn("root", reply)
                self.assertNotIn("private detail", json.dumps(reply))
                self.assertNotIn("/history", json.dumps([self.signed, reply]))
                self.assertTrue(
                    self.request(
                        "submit", self.signed, id="note", values={"note": "Done"}
                    )["denied"]
                )
                self.assertFalse(self.module.calls)

    def test_back_rechecks_and_denial_does_not_affect_other_client(self):
        self.start()
        history = self.request("navigate", self.signed, path=self.link)
        self.module.actor = "June"
        second = self.send({"action": "sign_in", "authorization": "another"})
        self.assertTrue(self.request("back", history)["denied"])
        self.access = second["access"]
        self.assertIn("error", self.request("read", history, id="items"))
        self.assertEqual(
            self.request("submit", second, id="note", values={"note": "Current"}),
            {"result": "Saved"},
        )
        self.assertEqual(self.module.calls, [("save", "June", "Current")])

    def test_callable_link_and_factory_revocation(self):
        source = SOURCE.replace(
            'hug.link("History", target)', 'hug.link("History", history)'
        )
        self.start(source=source)
        self.assertNotIn("/history", json.dumps(self.signed))
        self.assertIn("root", self.request("navigate", self.signed, path=self.link))
        self.start(
            source=source.replace(
                "    if hidden:", "    global actor\n    actor = None\n    if hidden:"
            )
        )
        rejected = self.request("navigate", self.signed, path=self.link)
        self.assertTrue(rejected["denied"])
        self.assertNotIn("root", rejected)
        self.assertFalse(self.module.calls)

    def test_unsupported_signatures_do_not_expose_a_path(self):
        for params in ("_actor, /", "**_actor", "*, _actor, other=0"):
            with self.subTest(params=params):
                self.start(
                    source=SOURCE.replace("history(*, _actor)", f"history({params})")
                )
                self.assertNotIn("navigation", self.signed)
                self.assertNotIn("/history", json.dumps(self.signed))

    def test_peer_notices_require_their_own_session(self):
        self.start(source=SOURCE.replace('target = "/history"', 'target = "/team"'))
        reply = self.request("navigate", self.signed, path=self.link)
        self.assertIn("--sign-in", reply["error"])
        self.assertNotIn("root", reply)
        self.assertEqual(
            self.request("submit", self.signed, id="note", values={"note": "Kept"}),
            {"result": "Saved"},
        )
        self.start(route="/team")
        self.assertNotIn("navigation", self.signed)
        self.assertTrue(self.signed["wait_changes"])
        self.assertNotIn("path", self.signed["root"]["children"][1])


if __name__ == "__main__":
    unittest.main()

import json
import unittest

import hug
from hug import ui
from hug._ui_session import Windows
from hug.surface.extensions import Extension

meter = Extension(
    "test.meter",
    ("flutter",),
    {"level": "int"},
    "Level unavailable",
    change={"level": "int"},
)


class Model:
    level = 0
    closed = False

    def set(self, level):
        if level < 0:
            raise ValueError("private")
        self.level = level

    def dispose(self):
        self.closed = True


@ui.page("/test", state=Model)
def view(model):
    return ui.column(
        ui.custom(meter, {"level": model.level}, key="meter", on_change=model.set),
        ui.button("Reset", model.set, 0, key="clear", shortcuts=("Escape",)),
        ui.button("Unavailable", model.set, "private", key="disabled", disabled=True),
    )


def event(root, key="meter", **payload):
    return {
        "action": "change",
        "session": root["session"],
        "revision": root["revision"],
        "id": key,
        "payload": payload,
    }


class Boundary(unittest.TestCase):
    def test_isolation(self):
        windows = Windows(view)
        a, b = [windows.respond({"action": "open"})["root"] for _ in range(2)]
        self.assertNotEqual(a["session"], b["session"])
        self.assertNotIn("private", json.dumps(a))
        message = event(a, level=5)
        self.assertEqual(
            windows.clients[b["session"]].respond(message), {"denied": True}
        )
        for bad in (
            dict(message, extra=True),
            dict(message, revision=False),
            event(a, level=True),
            event(a, level=1, extra=2),
            event(a, "disabled"),
            event(a, "missing"),
            event(a, level="5"),
        ):
            self.assertEqual(windows.respond(bad), {"denied": True})
        new = windows.respond(message)["root"]
        self.assertEqual(windows.respond(message), {"denied": True})
        self.assertEqual(new["tree"]["children"][0]["props"]["values"], {"level": 5})
        self.assertEqual(windows.clients[b["session"]].state.level, 0)
        state = windows.clients[a["session"]].state
        windows.respond(event(new, "clear"))
        self.assertEqual(state.level, 0)
        windows.close()
        self.assertTrue(state.closed)

    def test_failure(self):
        session = ui.session(view)
        message = event(session.root, level=-1)
        reply = session.respond(message)
        self.assertIn("error", reply)
        self.assertNotIn("private", str(reply))
        self.assertTrue(session.state.closed)
        self.assertEqual(session.respond(message), {"denied": True})

    def test_props(self):
        with self.assertRaises(ValueError):
            ui.custom(meter, {"level": True}, key="level")
        self.assertIsInstance(view(Model()), ui.Node)
        self.assertIs(hug.ui, ui)

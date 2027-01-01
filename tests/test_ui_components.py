import json
import unittest

from hug._ui_session import Windows
from hug.surface.extensions import Extension

import hug
from hug import ui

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


class Lifecycle(unittest.TestCase):
    def test_open_does_not_block_other_tabs_or_outlive_shutdown(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        entered, release = Event(), Event()
        late = Model()

        def factory():
            entered.set()
            release.wait(5)
            return late

        windows = ui.windows(view, state=Model)
        root = windows.respond({"action": "open"})["root"]
        windows.factory = factory
        with ThreadPoolExecutor(2) as pool:
            pending = pool.submit(windows.respond, {"action": "open"})
            try:
                self.assertTrue(entered.wait(2))
                other = pool.submit(windows.respond, event(root, "clear"))
                self.assertIn("root", other.result(timeout=2))
                windows.close()
            finally:
                release.set()
            self.assertEqual(pending.result(), {"denied": True})
        self.assertTrue(late.closed)
        self.assertEqual(windows.clients, {})
        self.assertEqual(windows.respond({"action": "open"}), {"denied": True})

    def test_failed_open_releases_reservation(self):
        def broken():
            raise ValueError

        windows = ui.windows(view, state=broken)
        with self.assertRaises(ValueError):
            windows.respond({"action": "open"})
        self.assertEqual(windows.opening, 0)

    def test_private_arguments_rotate_binding_even_when_label_is_unchanged(self):
        def render(model):
            return ui.button("Next", model.set, model.level + 1, key="go")

        session = ui.session(render, state=Model)
        before = session.root["tree"]["binding"]
        after = session.respond(event(session.root, "go"))["root"]
        self.assertNotEqual(before, after["tree"]["binding"])
        self.assertNotIn("args", after["tree"])
        fixed = ui.session(view)
        self.assertEqual(
            fixed.respond(event(fixed.root, "clear"))["root"]["tree"]["children"][1][
                "binding"
            ],
            0,
        )

    def test_one_failure_does_not_keep_other_windows_alive(self):
        class Broken(Model):
            def dispose(self):
                self.closed = True
                raise ValueError("private")

        windows = ui.windows(view, state=Broken)
        first = windows.respond({"action": "open"})["root"]
        client = windows.clients[first["session"]]
        client.last_used -= 3601
        self.assertEqual(windows.respond(event(first, "clear")), {"denied": True})
        self.assertTrue(client.state.closed)
        for _ in range(3):
            windows.respond({"action": "open"})
        states = [c.state for c in windows.clients.values()]
        windows.close()
        self.assertTrue(all(s.closed for s in states))
        self.assertEqual(windows.clients, {})

    def test_browser_integral_float(self):
        spec = Extension(
            "gain", ("web",), {"level": "float"}, "Gain", change={"level": "float"}
        )

        def render(model):
            return ui.custom(
                spec, {"level": model.level}, key="gain", on_change=model.set
            )

        session = ui.session(render, state=Model)
        self.assertIs(type(session.root["tree"]["props"]["values"]["level"]), float)
        self.assertEqual(
            session.respond(event(session.root, "gain", level=True)), {"denied": True}
        )
        session.respond(event(session.root, "gain", level=2))
        self.assertIs(type(session.state.level), float)

    def test_indirect_async_is_not_success(self):
        async def work():
            pass

        def render(model):
            return ui.button("Run", lambda: work(), key="run")

        session = ui.session(render, state=Model)
        self.assertIn("error", session.respond(event(session.root, "run")))
        self.assertTrue(session.closed)

    def test_route_factories_do_not_overwrite_each_other(self):
        import sys

        from hug._registry import bindings

        @ui.page("/first", state=list)
        @ui.page("/second", state=dict)
        def both(model):
            return ui.display(type(model).__name__)

        with self.assertRaisesRegex(ValueError, "multiple factories"):
            ui.session(both)
        pages = {
            b.name: b.function
            for b in bindings(sys.modules[__name__])
            if b.name in ("/first", "/second")
        }
        self.assertIs(pages["/first"].__hug_state__, list)
        self.assertIs(pages["/second"].__hug_state__, dict)

"""Run against installed wheels. No event dispatch through the example's functions."""

import json
import runpy
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock

import hug
from hug import tui, ui
from test_ui_components import event


def save(quantity: int):
    if quantity < 1:
        raise hug.InputError("quantity", "Enter a positive quantity.")
    return "private receipt"


def approve():
    pass


def deferred(key):
    yield key


async def stream(key):
    yield key


def labels(reply):
    return [child["label"] for child in reply["root"]["tree"]["children"]]


class DisplayRefresh(unittest.TestCase):
    def test_group_selection_mapping_order_and_replay(self):
        calls = []

        def log(key):
            calls.append(key)
            return "private"

        def view(state):
            def read(key):
                calls.append("read")
                return {"a": "Apple"}.get(key)

            return ui.column(
                ui.display("-", key="fruit", refresh_on=("a", "b"), read=read),
                *ui.buttons("abc", log),
                ui.display(
                    "-",
                    key="status",
                    refresh_on="a",
                    read=lambda k: log("last") and "Done",
                ),
            )

        session = ui.session(view, state=dict)
        self.addCleanup(session.close)
        self.assertEqual(session.connections, {"fruit": ("a", "b"), "status": ("a",)})
        self.assertEqual(calls, [])
        request = event(session.root, "a")
        reply = session.respond(request)
        self.assertEqual(labels(reply), ["Apple", "a", "b", "c", "Done"])
        self.assertNotIn("private", json.dumps(reply))
        self.assertIn("denied", session.respond(request))
        for key in "bc":
            self.assertEqual(labels(session.respond(event(session.root, key)))[0], "-")
        self.assertEqual(calls, ["a", "read", "last", "b", "read", "c"])

    def test_form_errors_read_failure_and_recovery(self):
        read = Mock(side_effect=[RuntimeError("private"), "Updated"])

        def view(state):
            form = hug.form(save)
            return ui.column(
                form,
                ui.button("Retry read", state.append, "retry", key="retry"),
                ui.display(
                    "-", key="total", refresh_on=(form.success, "retry"), read=read
                ),
                ui.display(
                    "-", key="list", refresh_on=form.success, read=lambda k: "Listed"
                ),
            )

        session = ui.session(view, state=list)
        self.addCleanup(session.close)
        for value in ("bad", "0"):
            reply = session.respond(event(session.root, "save", quantity=value))
            self.assertIn("errors", reply["form"])
        read.assert_not_called()
        request = event(session.root, "save", quantity="2")
        reply = session.respond(request)
        self.assertEqual(reply["form"], {"result": "Saved"})
        self.assertNotIn("private", json.dumps(reply))
        self.assertEqual(
            labels(reply)[-2:], ["Action completed. Refresh unavailable.", "Listed"]
        )
        self.assertIn("denied", session.respond(request))
        self.assertEqual(
            labels(session.respond(event(session.root, "retry")))[-2:], ["Updated", "-"]
        )
        self.assertEqual([c.args for c in read.call_args_list], [("save",), ("retry",)])

    def test_invalid_edges_and_non_text(self):
        for source in ("out", "missing", ("go", "go"), hug.form(save).success):
            with self.subTest(source=source), self.assertRaises(ValueError):
                ui.session(
                    lambda _, source=source: ui.column(
                        ui.button("Go", save, 1, key="go"),
                        ui.display("-", key="out", refresh_on=source, read=str),
                    ),
                    state=dict,
                )
        session = ui.session(
            lambda _: ui.column(
                ui.button("Go", save, 1, key="go"),
                ui.display(
                    "-", key="out", refresh_on="go", read=lambda k: {"private": 1}
                ),
            ),
            state=dict,
        )
        self.addCleanup(session.close)
        reply = session.respond(event(session.root, "go"))
        self.assertNotIn("private", json.dumps(reply))
        self.assertIn("unavailable", labels(reply)[1])

    def test_revocation_disconnect_disposal_and_failed_action(self):
        read = Mock(return_value="Never")

        def view(state):
            return ui.column(
                ui.button("Revoke", state.clear, key="revoke"),
                ui.button("Go", state.clear, key="go", disabled=not state),
                ui.display("-", key="out", refresh_on=("go", "revoke"), read=read)
                if state
                else ui.display("-"),
            )

        session = ui.session(view, state=lambda: [1])
        session.respond(event(session.root, "revoke"))
        self.assertEqual(session.connections, {})
        self.assertIn("denied", session.respond(event(session.root, "go")))
        session.close()
        self.assertIn("denied", session.respond(event(session.root, "revoke")))
        bad = ui.session(
            lambda _: ui.column(
                ui.button("Go", Mock(side_effect=RuntimeError("private")), key="go"),
                ui.display("-", key="out", refresh_on="go", read=read),
            ),
            state=dict,
        )
        self.assertIn("unknown", bad.respond(event(bad.root, "go"))["error"])
        self.assertTrue(bad.closed)
        self.assertEqual(bad.connections, {})
        read.assert_not_called()

    def test_concurrent_windows_and_recursive_dispatch(self):
        gate = Barrier(2, timeout=5)

        def view(state):
            def read(key):
                gate.wait()
                nested = event(state.root, key)
                nested["revision"] += 1
                self.assertIn("denied", windows.respond(nested))
                return key

            return ui.column(
                *ui.buttons("ab", state.append),
                ui.display("-", key="out", refresh_on=("a", "b"), read=read),
            )

        class State(list):
            pass

        windows = ui.windows(view, state=State)
        self.addCleanup(windows.close)
        roots = [windows.respond({"action": "open"})["root"] for _ in "ab"]
        clients = [windows.clients[r["session"]] for r in roots]
        for client in clients:
            client.state.root = client.root
        with ThreadPoolExecutor(2) as pool:
            replies = pool.map(
                windows.respond, [event(roots[0], "a"), event(roots[1], "b")]
            )
            self.assertEqual([labels(r)[-1] for r in replies], ["a", "b"])
        self.assertEqual([c.state for c in clients], [["a"], ["b"]])
        windows.close()
        self.assertTrue(all(c.closed and not c.connections for c in clients))

    def test_replacement_form_does_not_inherit_success(self):
        read = Mock(return_value="Save succeeded")

        def view(state):
            form = hug.form(save if state else approve, key="decision")
            return ui.column(
                form, ui.display("-", key="notice", refresh_on=form.success, read=read)
            )

        session = ui.session(view, state=list)
        self.addCleanup(session.close)
        session.state.append("approved")
        reply = session.respond(event(session.root, "decision"))
        self.assertEqual(reply["form"], {"result": "Saved"})
        self.assertEqual(labels(reply)[1], "-")
        read.assert_not_called()

    def test_generator_actions_never_emit_success(self):
        read = Mock(return_value="Saved")

        def view(action):
            return ui.column(
                *ui.buttons("a", action),
                ui.display("-", key="notice", refresh_on="a", read=read),
            )

        for action in (deferred, stream):
            with self.subTest(action=action), self.assertRaises(ValueError):
                ui.session(view, state=lambda action=action: action)
            session = ui.session(
                view, state=lambda action=action: lambda key: action(key)
            )
            self.assertIn("unknown", session.respond(event(session.root, "a"))["error"])
            self.assertTrue(session.closed)
        read.assert_not_called()

    def test_checkbox_change_preserves_source_but_rebinding_does_not(self):
        class State:
            checked = False

            def mark(self, row, *, checked):
                self.checked = checked

        def view(state):
            return ui.column(
                ui.checkbox("Ready", state.checked, state.mark, "row", key="ready"),
                ui.display(
                    "-", key="status", refresh_on="ready", read=lambda key: "Done"
                ),
            )

        session = ui.session(view, state=State)
        self.addCleanup(session.close)
        reply = session.respond(event(session.root, "ready", checked=True))
        self.assertEqual(labels(reply)[1], "Done")
        session.state = State()
        reply = session.respond(event(session.root, "ready", checked=False))
        self.assertEqual(labels(reply)[1], "-")

    def test_close_inside_reader_abandons_projection(self):
        later = Mock(return_value="Never")

        def close(key):
            session.close()
            return "Never"

        def view(state):
            return ui.column(
                ui.button("Go", save, 1, key="go"),
                ui.display("-", key="first", refresh_on="go", read=close),
                ui.display("-", key="last", refresh_on="go", read=later),
            )

        session = ui.session(view, state=dict)
        reply = session.respond(event(session.root, "go"))
        self.assertTrue(session.closed)
        self.assertNotIn("root", reply)
        self.assertTrue(reply["completed"])
        self.assertFalse(session.actions or session.connections)
        later.assert_not_called()

    def test_terminal_order_trace(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "app.py"
        shutil.copy(
            Path(__file__).resolve().parents[1] / "examples/order_counter/app.py", path
        )
        app = runpy.run_path(str(path))
        view = tui.View(ui.session(app["counter"]))
        self.addCleanup(view.close)
        view.frame(80, 24)
        self.assertFalse(app["DATABASE"].exists())
        for key in ("Enter", "3", "Enter", "Enter"):
            view.key(key)
        for size in ((80, 24), (40, 16), (80, 24)):
            text = "".join(span.text for span in view.frame(*size))
            self.assertIn("Total bags: 3", text)
            self.assertIn("Latest orders: 3", text)
        view.key("F5")
        self.assertEqual(view.root["revision"], 2)
        self.assertIn(
            "Total bags: 3", "".join(span.text for span in view.frame(80, 24))
        )

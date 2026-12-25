"""Page dispatch checks against an installed development server."""

import re
import tempfile
import unittest
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from test_runtime import request, server

APP = r"""
from pathlib import Path

import hug

def record(event):
    with Path("events").open("a", encoding="utf-8") as log:
        log.write(event + "\n")

def send(amount: int):
    record(f"send:{amount}")

def alternate(amount: int):
    record(f"alternate:{amount}")

# Choosing the wrong callable is a bug even when their labels and arguments match.
alternate.__name__ = send.__name__

def history(channel, cursor, limit):
    record(f"{channel}:{cursor}:{limit}")
    if cursor not in (None, "older") or Path("offline").exists():
        raise ValueError("internal-only-read-error")
    name = channel + ("-old" if cursor else "-new")
    return hug.Page(
        [{"label":name, "other":"not-selected", "_owner":"private-row"}],
        next_cursor=None if cursor else "older",
    )

def orders(cursor=None, limit=1):
    return history("orders", cursor, limit)

def payments(cursor=None, limit=1):
    return history("payments", cursor, limit)

@hug.page("/")
def home():
    action = alternate if Path("changed").exists() else send
    warning = Path("warning")
    first = hug.form(
        action, key="first",
        button=warning.read_text() if warning.exists() else "Send order",
        destructive=warning.exists(),
    )
    second = hug.form(send, key="second", button="Send payment")
    return hug.column(
        hug.row(first, second),
        hug.table(orders, columns=["label"], page_size=1, refresh_on=first.success),
        hug.table(payments, columns=["label"], page_size=2, invalidate_on=first.success),
    )
"""


def section(html, tag, key):
    """Extract a leaf component from the baseline or partial response."""
    match = re.search(
        rf'<{tag}\b[^>]*data-hug-(?:form|table)="{key}"[^>]*>.*?</{tag}>',
        html,
        re.DOTALL,
    )
    if not match:
        raise AssertionError(f"Missing {tag} for {key}")
    return match[0]


def link(html, key, direction):
    table = section(html, "section", key)
    return unescape(re.search(rf'data-page="{direction}" href="([^"]+)"', table)[1])


class PageCases(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))
        status, cookie, self.initial = request(self.host)
        self.assertEqual(status, 200)
        self.cookie = cookie.split(";")[0]
        self.events = self.root / "events"
        self.assertEqual(self.history(), ["orders:None:1", "payments:None:2"])

    def history(self):
        return self.events.read_text(encoding="utf-8").splitlines()

    def submit(self, key, amount, **headers):
        form = section(self.initial, "form", key)
        hidden = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form)
        )
        self.assertEqual(hidden["_hug_form"], key)
        return request(
            self.host, hidden | {"amount": amount}, Cookie=self.cookie, **headers
        )

    def test_repeated_forms_isolate_ids_errors_and_success(self):
        first = section(self.initial, "form", "first")
        second = section(self.initial, "form", "second")

        def ids(markup):
            return set(re.findall(r'\bid="([^"]+)"', markup))

        self.assertTrue(ids(first) and ids(second))
        self.assertFalse(ids(first) & ids(second))
        status, _, page = self.submit("second", "invalid-payment")
        self.assertEqual(status, 400)
        self.assertIn('aria-invalid="true"', section(page, "form", "second"))
        self.assertIn("invalid-payment", section(page, "form", "second"))
        self.assertNotIn("invalid-payment", section(page, "form", "first"))
        self.assertNotIn('aria-invalid="true"', section(page, "form", "first"))
        self.assertEqual(self.submit("first", 17)[0], 303)
        page = request(self.host, Cookie=self.cookie)[2]
        self.assertIn("Saved.", section(page, "form", "first"))
        self.assertNotIn("Saved.", section(page, "form", "second"))
        self.assertNotIn(
            "Saved.", request(self.host, Cookie=self.cookie)[2].split("<script")[0]
        )
        self.assertEqual(
            [event for event in self.history() if event.startswith("send:")],
            ["send:17"],
        )

    def test_independent_table_cursors_and_projection(self):
        orders = link(self.initial, "orders", "older")
        _, _, page = request(self.host, path=orders, Cookie=self.cookie)
        self.assertIn("orders-old", page)
        self.assertIn("payments-new", page)
        both = link(page, "payments", "older")
        self.assertEqual(
            parse_qs(urlsplit(both).query),
            {"cursor.orders": ["older"], "cursor.payments": ["older"]},
        )
        _, _, page = request(self.host, path=both, Cookie=self.cookie)
        self.assertIn("orders-old", page)
        self.assertIn("payments-old", page)
        self.assertNotIn("private-row", page)
        self.assertNotIn("not-selected", page)
        newest = link(page, "orders", "newest")
        self.assertEqual(
            parse_qs(urlsplit(newest).query), {"cursor.payments": ["older"]}
        )
        _, _, page = request(self.host, path=newest, Cookie=self.cookie)
        self.assertIn("orders-new", page)
        self.assertIn("payments-old", page)
        self.assertEqual(self.history()[-2:], ["orders:None:1", "payments:older:2"])

    def test_second_tab_cannot_reauthorize_a_stale_submission(self):
        (self.root / "changed").touch()
        self.assertEqual(request(self.host, Cookie=self.cookie)[0], 200)
        self.assertEqual(self.submit("first", 9)[0], 403)
        self.assertFalse(any("alternate:" in event for event in self.history()))
        mixed = {"X-Hug-Form": "first", "X-Hug-Table": "orders"}
        self.assertEqual(request(self.host, Cookie=self.cookie, **mixed)[0], 400)
        self.assertEqual(
            request(self.host, Cookie=self.cookie, **{"X-Hug-Form": "missing"})[0], 404
        )

    def test_stale_form_cannot_skip_a_changed_destructive_warning(self):
        warning = self.root / "warning"
        warning.write_text("Remove order")
        self.assertEqual(self.submit("first", 12)[0], 409)
        _, _, self.initial = request(self.host, Cookie=self.cookie)
        self.assertIn("Remove order", self.initial)
        warning.write_text("Remove all orders")
        self.assertEqual(self.submit("first", 12)[0], 409)
        self.assertEqual(self.history(), ["orders:None:1", "payments:None:2"] * 2)

    def test_stale_target_rejected_even_when_callable_name_matches(self):
        (self.root / "changed").touch()
        self.assertEqual(self.submit("first", 12)[0], 409)
        self.assertEqual(self.history(), ["orders:None:1", "payments:None:2"])

    def test_success_notices_are_isolated_by_form_and_session(self):
        for key, amount in (("first", 7351), ("second", 9372)):
            self.assertEqual(self.submit(key, amount, **{"X-Hug-Form": key})[0], 303)
        # Neither a different session nor a table poll consumes either notice.
        self.assertNotIn("data-success", request(self.host)[2].split("<script")[0])
        request(self.host, Cookie=self.cookie, **{"X-Hug-Table": "payments"})
        for key, retained, absent in (("second", 9372, 7351), ("first", 7351, 9372)):
            _, _, body = request(self.host, Cookie=self.cookie, **{"X-Hug-Form": key})
            form = section(body, "form", key)
            self.assertIn("Saved.", form)
            self.assertIn(f'value="{retained}"', form)
            self.assertNotIn(f'value="{absent}"', body)
        _, _, again = request(self.host, Cookie=self.cookie)
        self.assertNotIn("data-success", again.split("<script")[0])

    def test_changed_target_never_receives_previous_feedback(self):
        self.assertEqual(self.submit("first", 73615)[0], 303)
        (self.root / "changed").touch()
        _, _, after = request(self.host, Cookie=self.cookie)
        self.assertNotIn('value="73615"', after)
        self.assertNotIn("Saved.", section(after, "form", "first"))

    def test_read_errors_never_replay_the_write(self):
        self.assertEqual(self.submit("first", 14)[0], 303)
        (self.root / "offline").touch()
        _, _, page = request(self.host, Cookie=self.cookie)
        self.assertIn("Saved.", page)
        self.assertIn("data-failed", section(page, "section", "orders"))
        self.assertNotIn("internal-only-read-error", page)
        (self.root / "offline").unlink()
        status, _, table = request(
            self.host,
            path=link(page, "orders", "refresh"),
            Cookie=self.cookie,
            **{"X-Hug-Table": "orders"},
        )
        self.assertEqual(status, 200)
        self.assertIn("orders-new", table)
        self.assertNotIn("payments-new", table)
        self.assertNotIn("<form", table)
        self.assertEqual(
            self.history(),
            [
                "orders:None:1",
                "payments:None:2",
                "send:14",
                "orders:None:1",
                "payments:None:2",
                "orders:None:1",
            ],
        )

    def test_unknown_table_or_invalid_cursor_is_not_dispatched_elsewhere(self):
        for target in ["first", "missing"]:
            self.assertEqual(
                request(self.host, Cookie=self.cookie, **{"X-Hug-Table": target})[0],
                404,
            )
        for path in [
            "/?cursor.missing=x",
            "/?cursor.orders=x&cursor.orders=y",
            "/?cursor.first=x",
        ]:
            self.assertEqual(request(self.host, path=path, Cookie=self.cookie)[0], 400)
        self.assertEqual(self.history(), ["orders:None:1", "payments:None:2"])
        _, _, table = request(
            self.host,
            path="/?cursor.orders=wrong",
            Cookie=self.cookie,
            **{"X-Hug-Table": "orders"},
        )
        self.assertIn("data-failed", table)
        self.assertNotIn("internal-only-read-error", table)
        self.assertNotIn("payments", table)
        self.assertEqual(self.history()[-1], "orders:wrong:1")

    def test_targeted_submission_reads_only_linked_tables_after_success(self):
        header = {"X-Hug-Form": "first"}
        self.assertEqual(self.submit("second", 7, **header)[0], 400)
        status, _, invalid = self.submit("first", "oops", **header)
        self.assertEqual(status, 400)
        self.assertIn('aria-invalid="true"', section(invalid, "form", "first"))
        self.assertNotIn('data-hug-form="second"', invalid)
        self.assertNotIn("data-hug-table=", invalid)
        self.assertEqual(self.history(), ["orders:None:1", "payments:None:2"])
        self.assertEqual(self.submit("first", 7, **header)[0], 303)
        status, _, updated = request(self.host, Cookie=self.cookie, **header)
        self.assertEqual(status, 200)
        self.assertIn("Saved.", section(updated, "form", "first"))
        self.assertIn("orders-new", updated)
        self.assertNotIn('data-hug-form="second"', updated)
        self.assertNotIn('data-hug-table="payments"', updated)
        self.assertEqual(
            self.history(),
            ["orders:None:1", "payments:None:2", "send:7", "orders:None:1"],
        )


if __name__ == "__main__":
    unittest.main()

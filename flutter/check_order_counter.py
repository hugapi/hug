"""Run the installed clients against a disposable copy of the bakery counter."""

import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import ExitStack, closing
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/order_counter/app.py"
EXPECTED = ("Total bags: 3", "Latest orders: 3")


UPDATED = ("Total bags: 5", "Latest orders: 2, 3")


def another_order(folder):
    with closing(sqlite3.connect(folder / "orders.sqlite3")) as db, db:
        assert db.execute("SELECT bags FROM orders").fetchall() == [(3,)]
        db.execute("INSERT INTO orders VALUES (2)")


def desktop(cli, folder, stack):
    from native_smoke import controls, isolate, running, wait

    isolate(folder, stack)
    os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
    ui = controls("org.hugapi.hug_flutter")
    with running(cli, "ui", "app.py", "--page", "/"):
        ui.enter("Bags", "3")
        ui.tap("button", "Place order")
        for label in EXPECTED:
            wait(
                lambda label=label: any(
                    label in (n.get_name() or "") for n in ui.nodes()
                ),
                label,
            )
        another_order(folder)
        ui.tap("button", "Refresh")
        for label in UPDATED:
            wait(
                lambda label=label: any(
                    label in (n.get_name() or "") for n in ui.nodes()
                ),
                label,
            )


def web(cli, folder, stack):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, session, type_in

    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        with session(
            browser, [cli, "web", "--page", "/"], folder, "app.py", width=900
        ) as (page, actions):
            type_in(page, "Bags", "3")
            click(page, "Place order")
            for label in EXPECTED:
                expect(page.locator("flt-semantics").get_by_text(label)).to_be_visible()
            another_order(folder)
            with page.expect_response(lambda r: r.request.method == "POST"):
                click(page, "Refresh")
            for label in UPDATED:
                expect(page.locator("flt-semantics").get_by_text(label)).to_be_visible()
            assert actions == ["open", "change", "change"], actions
        browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        folder = Path(temp)
        shutil.copy(EXAMPLE, folder)
        {"desktop": desktop, "web": web}[sys.argv[1]](
            Path(sys.argv[2]).absolute(), folder, stack
        )
        with closing(sqlite3.connect(folder / "orders.sqlite3")) as db:
            assert db.execute("SELECT bags FROM orders").fetchall() == [(3,), (2,)]
        print(
            sys.argv[1],
            "Place order(3)",
            *EXPECTED,
            "External order(2)",
            "Refresh",
            *UPDATED,
        )

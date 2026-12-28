"""Copy a saved form and automatic table into one separately runnable page.

Use a disposable installed studio launcher with an app-only sibling. Run once
with Playwright Chromium and again with --native for private KWin and AT-SPI.
"""

import argparse
import os
import socket
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SOURCE = b"""from dataclasses import dataclass
from pathlib import Path

import hug


def _log(event):
    with Path("trace").open("a") as stream:
        print(event, file=stream)


_log("import")


@dataclass
class Part:
    label: str


_current = "Hinge"


def store(label: str) -> str:
    global _current
    _log("write")
    _current = label
    return "Stored"


def stock() -> list[Part]:
    _log("read")
    return [Part(_current)]


hug.refresh(stock, after=store)
"""
LAYOUT = b"""# Keep this arrangement.
[visual."parts.py"]
version = 1
blocks = [
  {id="entry", kind="tool", target="parts.py:store"},
  {id="inventory", kind="tool", target="parts.py:stock"},
]
"""
ORIGINAL = {"parts.py": SOURCE, "hug.layout.toml": LAYOUT}
COPY = "Copy form and table to page"
REOPEN = "Open page home · app.py"
REVIEW = (
    "On / anyone can submit store_form to parts.py:store.",
    "Opening / automatically calls parts.py:stock for this public table.",
    "Anyone can see label. Read again after store_form succeeds.",
    'Read parts.stock on page load and refresh. Verify row access and columns ["label"].',
)


def unchanged(root, saved=None):
    # Also reject an unexpected import trace or newly written settings.
    expected = ORIGINAL if saved is None else {**ORIGINAL, "app.py": saved}
    assert {p.name: p.read_bytes() for p in root.iterdir()} == expected


def candidate(root):
    saved = (root / "app.py").read_bytes()
    for token in (
        b"@hug.page(",
        b"store_form = hug.form(store",
        b"hug.table(",
        b'columns=["label"]',
        b"page_size=20",
        b"refresh_on=store_form.success",
    ):
        assert saved.count(token) == 1, saved
    assert b"refresh_every" not in saved
    unchanged(root, saved)
    return saved


def trace(root, *, submitted=False):
    calls = (root / "trace").read_text().splitlines()
    assert calls == ["import", "read"] + (["write", "read"] if submitted else []), calls


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    root = Path("/projects")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)

        @contextmanager
        def window(*, app=False):
            args = (
                (launcher.with_name("app-only"), "hug", "ui", "app.py")
                if app
                else (launcher, "hug", "design", ".")
            )
            os.chdir(root)
            with running(*args) as child:
                os.chdir(tmp)
                ui = controls(
                    "org.hugapi.hug_flutter"
                    if app
                    else "com.example.hug_studio_flutter"
                )

                def labels():
                    return " ".join(
                        " ".join(n.get_name() or "" for n in ui.nodes()).split()
                    )

                try:
                    yield ui, labels
                    pid = next(ui.nodes()).get_process_id()
                    time.sleep(0.85)
                    close_window(pid)
                    assert child.wait(timeout=10) == 0
                except Exception:
                    print(labels()[-3200:], flush=True)
                    raise

        with window() as (ui, labels):

            def tap(label, role="button"):
                ui.tap(role, label)
                time.sleep(0.34)

            def approve(previous=None):
                wait(lambda: ui.find("check box", "I reviewed"), "Approval required")
                assert not ui.find("button", "Save changes").get_n_actions()
                unchanged(root, previous)
                tap("I reviewed", "check box")
                unchanged(root, previous)
                tap("Save changes")
                wait(lambda: not ui.find("button", "Save changes"), "Review closed")

            tap(COPY)
            tap("Set up page")
            tap("Review Python")
            wait(
                lambda: all(text in labels() for text in REVIEW),
                "Form, table and success event",
            )
            tap("Back")
            unchanged(root)
            tap("Review Python")
            approve()
            wait(lambda: REOPEN in labels(), "Created home page")
            saved = candidate(root)
            tap("Undo")
            approve(saved)
            wait(lambda: ui.find("button", "Redo"), "Removed home page")
            unchanged(root)
            tap("Redo")
            approve()
            wait(lambda: ui.find("button", "Undo"), "Restored home page")
            unchanged(root, saved)
        with window() as (ui, labels):
            wait(lambda: REOPEN in labels(), "Reopened home page")
            assert "Public columns · label" in labels()
            assert "Refresh after store_form.success" in labels()
        unchanged(root, saved)
        with window(app=True) as (ui, labels):
            wait(lambda: "Label Hinge" in labels(), "Initial table")
            trace(root)
            ui.enter("Label", "Bolt")
            ui.tap("button", "Store")
            wait(
                lambda: "Label Bolt" in labels() and "Stored" in labels(),
                "Updated table",
            )
            assert "Hinge" not in labels()
    return saved


def web(launcher, root):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, enter, visit
    from rehearse_promotion import approve
    from rehearse_visual import click, exchange

    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    with sync_playwright() as pw, pw.chromium.launch() as browser:
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1500, "height": 1580})
            click(page, COPY)
            click(page, "Set up page")
            with exchange(page, "op", "create") as draft:
                click(page, "Review Python")
            request = draft.value.request.post_data_json
            assert request["promotion"]["scope"] == "parts.py"
            assert request["promotion"]["revision"]
            review = draft.value.json()["result"]
            for message in REVIEW:
                assert message in str(review["review"]), review
            diff = review["diff"]
            assert (
                'columns=["label"]' in diff and "refresh_on=store_form.success" in diff
            )
            click(page, "Back")
            unchanged(root)
            with exchange(page, "op", "create") as repeated:
                click(page, "Review Python")
            assert repeated.value.json()["result"]["diff"] == diff
            with exchange(page, "op", "create") as committed:
                approve(page)
            assert (
                committed.value.request.post_data_json["digest"]
                == repeated.value.json()["result"]["digest"]
            )
            expect(button(page, REOPEN)).to_be_enabled()
            saved = candidate(root)
            additions = [
                line[1:]
                for line in diff.splitlines(keepends=True)
                if line.startswith("+") and not line.startswith("+++")
            ]
            assert "".join(additions).encode() == saved
            click(page, "Undo")
            approve(page)
            expect(button(page, "Redo")).to_be_enabled()
            unchanged(root)
            click(page, "Redo")
            approve(page)
            expect(button(page, "Undo")).to_be_enabled()
            unchanged(root, saved)
        with visit(browser, root, command) as page:
            expect(button(page, REOPEN)).to_be_enabled()
        unchanged(root, saved)
        app = launcher.with_name("app-only")
        with visit(browser, root, [app, "hug", "web", "--no-open", "app.py"]) as page:
            page.set_viewport_size({"width": 1320, "height": 1260})
            initial = page.get_by_role("group", name="Label Hinge")
            expect(initial).to_be_attached()
            trace(root)
            enter(page, "Label", "Bolt")
            with exchange(page, "action", "read"):
                button(page, "Store").click()
            expect(page.get_by_role("group", name="Label Bolt")).to_be_attached()
            expect(initial).to_have_count(0)
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions.")
    launcher = args.launcher.resolve(strict=True)
    if HERE == Path("/trial"):
        desktop(launcher)
        return
    with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
        root = Path(folder)
        for name, data in ORIGINAL.items():
            (root / name).write_bytes(data)
        if args.native:
            from rehearse_interrupt_native import sandbox

            sandbox(launcher, root, scenario="promote_pair")
            saved = (root / "app.py").read_bytes()
        else:
            saved = web(launcher, root)
        trace(root, submitted=True)
        for name, data in {**ORIGINAL, "app.py": saved}.items():
            assert (root / name).read_bytes() == data
    print(
        "Verified inert review, exact undo and redo, reopen, independent launch, one write and one refresh."
    )


if __name__ == "__main__":
    main()

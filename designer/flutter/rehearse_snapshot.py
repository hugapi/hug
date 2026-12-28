"""Check one public record page in two independently placed views."""

import argparse
import os
import socket
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def check(root, *, moved):
    layout = root / "hug.layout.toml"
    assert layout.read_bytes().startswith(b"# Keep my inventory note")
    visual = tomllib.loads(layout.read_text())["visual"]["parts.py"]
    blocks = visual["blocks"]
    if moved:
        assert blocks[0]["kind"] == "column"
        (extra,) = blocks[0]["children"]
    else:
        (extra,) = [b for b in blocks if b["kind"] == "snapshot"]
    assert extra == {
        "target": "parts.py:stock",
        "kind": "snapshot",
        "id": extra["id"],
        "view": "table",
    }, extra
    assert set(root.iterdir()) == {root / "parts.py", layout}


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        layout = root / "hug.layout.toml"
        before = layout.read_bytes()

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def finish():
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0

        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            try:
                ui.tap("button", "Select Stock result")
                ui.tap("button", "Add second view")
                option = wait(
                    lambda: next(
                        (n for n in ui.nodes() if n.get_name() == "Add table view"),
                        None,
                    ),
                    "Table option",
                )
                ui.tap(option.get_role_name(), "Add table view")
                wait(lambda: ui.find("button", "Show original result"), "Second view")
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                assert layout.read_bytes() == before and not (root / "trace").exists()
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_bytes() != before, "Save")
                wait(lambda: ui.find("button", "Select Snapshot"), "Saved preview")
                finish()
            except Exception:
                print(labels()[-1900:], flush=True)
                raise
        check(root, moved=False)
        os.chdir(root)
        with running(launcher.with_name("app-only"), "hug", "ui", "parts.py") as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            try:
                wait(lambda: labels().count("Label, Hinge Units, 7") == 2, "Both views")
                assert "Cabinet" not in labels()
                assert labels().count("Search this page") == 1
                ui.enter("Search this page", "missing")
                wait(
                    lambda: labels().count("Label, Hinge Units, 7") == 1, "Local search"
                )
                finish()
            except Exception:
                print(labels()[-1800:], flush=True)
                raise
        assert (root / "trace").read_text().splitlines() == ["import", "stock"]


def web(launcher, root):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, enter, visit
    from rehearse_share import open_editor
    from rehearse_visual import click, compare, exchange, safe

    layout = root / "hug.layout.toml"
    before = layout.read_bytes()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        with open_editor(root, browser, launcher) as page:
            compare(page)
            page.set_viewport_size({"width": 1550, "height": 1300})
            expect(button(page, "Close canvas")).to_be_attached()
            click(page, "Insert content")
            click(page, "Column")
            button(page, "Select Stock result").first.dispatch_event("click")
            click(page, "Add second view")
            page.get_by_text("Add table view", exact=True).first.dispatch_event("click")
            expect(button(page, "Show original result")).to_be_attached()
            extra = button(page, "Select Snapshot · Stock")
            expect(extra).to_have_count(2)
            click(page, "Undo")
            expect(extra).to_have_count(0)
            click(page, "Redo")
            expect(extra).to_have_count(2)
            extra.first.dispatch_event("click")
            for _ in range(3):
                if button(page, "Nest in previous container").count():
                    break
                click(page, "Move up")
                page.wait_for_timeout(350)
            click(page, "Nest in previous container")
            expect(button(page, "Move to top level")).to_be_enabled()
            with exchange(page, "op", "adaptive_layout") as draft:
                click(page, "Review changes")
            response = draft.value.json()["result"]
            assert "snapshot" in response["diff"] and "Hinge" not in safe(page)
            assert layout.read_bytes() == before and not (root / "trace").exists()
            with exchange(page, "op", "adaptive_layout") as saved:
                click(page, "Save changes")
            assert saved.value.json()["result"]["saved"]
            check(root, moved=True)
        with open_editor(root, browser, launcher) as page:
            compare(page)
            page.set_viewport_size({"width": 1550, "height": 1300})
            extra = button(page, "Select Snapshot · Stock")
            expect(extra).to_have_count(2)
            extra.first.dispatch_event("click")
            click(page, "Show original result")
            expect(button(page, "Add second view")).to_be_attached()
            assert not (root / "trace").exists()
        app = launcher.with_name("app-only")
        with visit(browser, root, [app, "hug", "web", "--no-open", "parts.py"]) as page:
            rows = page.get_by_role("row", name="Label, Hinge Units, 7")
            for width in [1300, 390, 1300]:
                page.set_viewport_size({"width": width, "height": 1580})
                expect(rows).to_have_count(2)
                assert "Cabinet" not in safe(page)
            query = page.get_by_role("textbox", name="Search this page")
            expect(query).to_have_count(1)
            query.click()
            query.fill("missing")
            expect(rows).to_have_count(1)
            click(page, "Clear search")
            expect(rows).to_have_count(2)
            assert (root / "trace").read_text().splitlines() == ["import", "stock"]
            enter(page, "Label (required)", "Bolt")
            with exchange(page, "action", "read"):
                click(page, "Store")
            expect(page.get_by_role("row", name="Label, Bolt Units, 7")).to_have_count(
                2
            )
            expect(rows).to_have_count(0)
        assert (root / "trace").read_text().splitlines() == [
            "import",
            "stock",
            "write",
            "stock",
        ]
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if HERE == Path("/trial"):
        desktop(launcher)
        return
    from rehearse_interrupt_native import sandbox
    from rehearse_share import LAYOUT, SOURCE

    data = (
        SOURCE.split(b"def reserved")[0]
        .replace(b"def store", b'_current = "Hinge"\n\ndef store')
        .replace(
            b'_log("write")',
            b'global _current\n    _current = label\n    _log("write")',
        )
        .replace(b'Part("Hinge"', b"Part(_current")
        + b"hug.refresh(stock, after=store)\n"
    )
    with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
        root = Path(folder)
        (root / "parts.py").write_bytes(data)
        (root / "hug.layout.toml").write_bytes(LAYOUT)
        if args.native:
            sandbox(launcher, root, scenario="snapshot")
        else:
            web(launcher, root)
        assert (root / "parts.py").read_bytes() == data
    print("Verified independent placement with one shared read and local search.")


if __name__ == "__main__":
    main()

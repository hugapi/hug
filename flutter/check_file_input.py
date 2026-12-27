"""Check actual file choosers against disposable local projects and tiny fixtures."""

import argparse
import re
import runpy
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = runpy.run_path(str(HERE / "test_file_input.py"))["UPLOAD"]


def native(folder, command):
    helper = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        helper["isolate"](folder, stack)
        nodes, find, tap, *_ = helper["controls"]("org.hugapi.hug_flutter")
        wait = helper["wait"]

        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Atspi, Gtk

        # Seed only the disposable desktop's recent files, then select the
        # synthetic fixture through the system chooser's accessibility tree.
        Gtk.init([])
        sample = folder / "example.png"
        sample.write_bytes(b"\x89PNG\r\n\x1a\nabc")
        manager = Gtk.RecentManager.get_default()
        manager.add_item(sample.as_uri())
        for _ in range(100):
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.01)

        def visible(text):
            return any(text in (n.get_name() or "") for n in nodes())

        with helper["running"](*command, "length"):
            tap("button", "Choose file")
            wait(lambda: find("table cell", sample.name), "Synthetic file in dialog")
            assert Atspi.Table.add_row_selection(find("table", "Files"), 0)
            choose = next(
                n
                for n in nodes()
                if n.get_role_name() == "button" and n.get_name() == "Choose"
            )
            assert choose.do_action(0)
            wait(lambda: visible("Selected 11 bytes"), "Selection")
            assert not visible(sample.name)
            assert not (folder / "calls").exists()
            tap("button", "Length")
            wait(lambda: (folder / "calls").exists(), "One submit")
            wait(lambda: visible("No file selected."), "Cleared")
            assert (folder / "calls").read_text() == "11\n"


def web(folder, command, binary):
    from playwright.sync_api import expect, sync_playwright

    helper = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=binary) as browser,
        helper["session"](browser, command, folder, "length") as (
            page,
            actions,
        ),
    ):

        def pick(data):
            button = page.get_by_role("button", name=re.compile("Choose file for Blob"))
            expect(button).to_be_visible()
            bounds = button.bounding_box()
            with page.expect_file_chooser(timeout=5000) as fc:
                page.mouse.click(bounds["x"] + 10, bounds["y"] + 15)
            fc.value.set_files(
                {"name": "private-canary.png", "mimeType": "image/png", "buffer": data}
            )

        pick(b"bad")
        expect(page.get_by_role("button", name="Clear file for Blob")).to_be_visible()
        assert actions == ["open"]
        assert "private-canary" not in page.locator("body").aria_snapshot()
        helper["click"](page, "Length")
        expect(
            page.get_by_role("button", name=re.compile("Choose a different file"))
        ).to_be_attached()
        pick(b"a" * 49152)
        expect(page.get_by_role("button", name="Clear file for Blob")).to_be_visible()
        helper["click"](page, "Length")
        expect(page.get_by_text("49152", exact=True)).to_be_attached()
        assert actions == ["open", "length", "length"]
        assert (folder / "calls").read_text() == "3\n49152\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("host", choices=["linux", "web"])
    parser.add_argument("python", type=Path, help="Python with matching installed hug")
    parser.add_argument(
        "--runtime",
        type=Path,
        help="Use a checkout runtime instead of the installed hug command",
    )
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    if args.runtime:
        command = [args.python.absolute(), "-IB", args.runtime.resolve(strict=True)]
        if args.host == "web":
            command.append("--web")
    else:
        command = [
            args.python.absolute().with_name("hug"),
            "web" if args.host == "web" else "ui",
        ]
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        (folder / "fixture.py").write_text(SOURCE)
        if args.host == "web":
            web(folder, command, args.chromium)
        else:
            native(folder, command)
    print(f"Verified {args.host} file selection and one-shot submission.")


if __name__ == "__main__":
    main()

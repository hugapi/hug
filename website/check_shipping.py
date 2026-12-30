"""Check the exact site files in isolated installed hosts. Run from a trusted checkout."""

import argparse
import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "website"
BASE = (SITE / "shipping.py").read_text()
CAPTURES = json.loads(
    (SITE / "assets/changes.js").read_text().split(" = ", 1)[1].strip()[:-1]
)
CHANGED = CAPTURES["express"]["source"]


def terminal():
    terminal = runpy.run_path(str(ROOT / "tests/test_tui_pty.py"))["Terminal"]()
    for source, keys, price in [
        (BASE, "\r", "5.0"),
        (CHANGED, "\t\r", "5.0"),
        (CHANGED, "\r\r", "15.0"),
    ]:
        with terminal.launch("shipping", source):
            terminal.expect("Weight")
            terminal.send("\t\r4\r" + keys)
            terminal.expect(price)
            terminal.send("q")
        print("Keyboard quote", price, flush=True)


def desktop(folder, hug, prices, capture):
    smoke = runpy.run_path(str(ROOT / "flutter/native_smoke.py"))
    with ExitStack() as stack:
        smoke["isolate"](folder, stack)
        os.environ["TMPDIR"] = str(folder)
        os.environ["PATH"] = str(hug.parent) + os.pathsep + os.environ["PATH"]
        nodes, _, tap, _, _, enter = smoke["controls"]("org.hugapi.hug_flutter")
        with smoke["running"](hug, "ui", "app.py"):
            tap("button", "Shipping")
            smoke["wait"](
                lambda: any(
                    "is required" in (n.get_name() or "").lower() for n in nodes()
                ),
                "Required weight",
            )
            print("Desktop refused missing weight.", flush=True)
            enter("Weight", "4")
            for price in prices:
                if price == "15.0":
                    tap("check box", "Express")
                tap("button", "Shipping")
                smoke["wait"](
                    lambda price=price: any(
                        price == (n.get_name() or "").strip() for n in nodes()
                    ),
                    price,
                )
                print("Desktop quote", price, flush=True)
                if capture:
                    time.sleep(0.6)
                    subprocess.run(
                        [
                            "spectacle",
                            "-b",
                            "-n",
                            "-f",
                            "-o",
                            capture / f"desktop-{price}.png",
                        ],
                        check=True,
                        timeout=15,
                    )


def browser(folder, hug, prices, capture):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for html in [False, True]:
            args = [hug, "web", "--no-open"]
            if html:
                args.insert(2, "--html")
            with subprocess.Popen(
                [*args, "app.py:shipping" if html else "app.py"],
                cwd=folder,
                stdout=subprocess.PIPE,
                text=True,
            ) as host:
                try:
                    url = host.stdout.readline().strip()
                    assert url.startswith("http://127.0.0.1:")
                    page = browser.new_page()
                    page.goto(url)
                    field = (
                        page.get_by_label("Weight").first
                        if html
                        else page.get_by_role("textbox", name="Weight")
                    )
                    if not html:
                        page.get_by_role(
                            "button", name="Shipping", exact=True
                        ).dispatch_event("click")
                        expect(
                            page.locator("flt-semantics")
                            .get_by_text("is required", exact=False)
                            .first
                        ).to_be_attached()
                        print("Flutter web refused missing weight.", flush=True)
                    field.click() if html else field.dispatch_event("click")
                    expect(field).to_be_focused()
                    page.keyboard.type("4", delay=60)
                    expect(field).to_have_value("4")
                    for price in prices:
                        if price == "15.0":
                            toggle = page.get_by_role("checkbox", name="Express")
                            toggle.click() if html else toggle.dispatch_event("click")
                        action = page.get_by_role("button", name="Shipping", exact=True)
                        action.click() if html else action.dispatch_event("click")
                        scope = page if html else page.locator("flt-semantics")
                        expect(scope.get_by_text(price, exact=True)).to_be_attached()
                        print("HTML" if html else "Flutter web", price, flush=True)
                        if capture:
                            page.wait_for_timeout(600)
                            page.screenshot(
                                path=capture
                                / f"{'html' if html else 'web'}-{price}.png"
                            )
                    page.close()
                finally:
                    host.terminate()
        browser.close()


def direct(folder, hug):
    app = folder / "app.py"
    assert BASE == CAPTURES[""]["source"]
    for source in (BASE, CHANGED, BASE, CHANGED):
        app.write_text(source)
        call = runpy.run_path(str(app))["shipping"]
        assert call(4) == 5
        if source == CHANGED:
            assert call(4, True) == 15
        for args, price in [
            (["oops"], None),
            (["4"], "5.0"),
            (["4", "--express"], "15.0" if source == CHANGED else None),
        ]:
            result = subprocess.run(
                [hug, "run", "app.py", "shipping", *args],
                check=False,
                cwd=folder,
                text=True,
                capture_output=True,
                timeout=15,
            )
            if price is None:
                assert result.returncode and result.stderr
            else:
                assert not result.returncode and result.stdout.strip() == price
    print("Direct calls, invalid input, CLI recovery, undo and reapply passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["desktop", "browser", "direct", "terminal"])
    parser.add_argument(
        "--hug", type=Path, default=Path(sys.executable).with_name("hug")
    )
    parser.add_argument(
        "--original",
        action="store_true",
        help="Use the original file for a rendered host.",
    )
    parser.add_argument(
        "--capture", type=Path, help="New directory for rendered screenshots."
    )
    args = parser.parse_args()
    if (args.original or args.capture) and args.mode not in ("desktop", "browser"):
        parser.error("Choose desktop or browser for rendered checks.")
    if args.capture:
        args.capture = args.capture.absolute()
        args.capture.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "app.py").write_text(BASE if args.original else CHANGED)
        if args.mode == "terminal":
            terminal()
        elif args.mode == "direct":
            direct(folder, args.hug.absolute())
        else:
            prices = ["5.0"] if args.original else ["5.0", "15.0"]
            {"desktop": desktop, "browser": browser}[args.mode](
                folder, args.hug.absolute(), prices, args.capture
            )

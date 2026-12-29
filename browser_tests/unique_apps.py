"""Run with an installed wheel and Playwright. Use a fresh evidence directory."""

import argparse
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

from hug.surface.web import build


def exercise(browser, server, profile, output, name, phone):
    size = {"width": 390, "height": 844} if phone else {"width": 1320, "height": 930}
    options = {
        "viewport": size,
        "reduced_motion": "reduce",
    }
    chromium = browser.name == "chromium"
    if chromium:
        options.update(has_touch=phone, is_mobile=phone)
    url = f"http://127.0.0.1:{server.server_port}/{name}/"
    context = browser.launch_persistent_context(profile, **options)
    page = context.pages[0]
    page.goto(url)
    page.wait_for_selector("h1")
    page.evaluate("navigator.serviceWorker.ready")
    page.wait_for_function("navigator.serviceWorker.controller !== null")
    # Remove the origin entirely, including for the second browser process.
    server.shutdown()
    server.server_close()
    context.set_offline(True)
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    if name == "canvas":
        card = page.locator(".board button").first
        before = card.bounding_box()
        x, y = before["x"] + 20, before["y"] + 20
        if phone and chromium:
            client = context.new_cdp_session(page)
            for kind, points in (
                ("touchStart", [{"x": x, "y": y}]),
                ("touchMove", [{"x": x + 60, "y": y + 30}]),
                ("touchEnd", []),
            ):
                client.send(
                    "Input.dispatchTouchEvent", {"type": kind, "touchPoints": points}
                )
        else:
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 60, y + 30, steps=30)
            page.mouse.up()
        page.wait_for_selector("output:not(:empty)")
        moved = card.bounding_box()
        assert moved["x"] > before["x"] + 50, (before, moved)
        page.get_by_text("Undo", exact=True).click()
        assert abs(card.bounding_box()["x"] - before["x"]) < 1
        page.get_by_text("Redo", exact=True).click()
        card.press("ArrowRight")
        assert card.evaluate("e=>e===document.activeElement")
        end = card.bounding_box()["x"]
        assert end > moved["x"]
    else:
        note = page.get_by_role("textbox", name="Note", exact=True)
        note.fill("alpha beta gamma")
        note.evaluate("e => e.setSelectionRange(5,5)")
        note.press("x")
        note.press("ControlOrMeta+z")
        assert note.evaluate("e => e.selectionStart") == 5
        note.press("ControlOrMeta+Shift+z")
        assert note.evaluate("e => e.selectionStart") == 6
        note.press("ControlOrMeta+z")
        note.press("y")
        assert note.input_value() == "alphay beta gamma"
        note.fill("Collect seed from the meadow.")
        note.select_text()
        page.get_by_text("Bold", exact=True).click()
        assert note.evaluate("e=>e===document.activeElement")
        search = page.get_by_role("searchbox")
        search.fill("meadow")
        assert page.locator("nav button").count() == 1
        search.clear()
        note.press("ControlOrMeta+b")
        assert note.input_value() == "Collect seed from the meadow."
        note.press("ControlOrMeta+b")
        assert note.input_value() == "**Collect seed from the meadow.**"
        assert page.locator(".notebook small").inner_text() == "5 words"
        title = page.get_by_label("Title", exact=True)
        search.fill("coastal")
        search.press("Enter")
        assert title.input_value() == "Reading list"
        assert note.evaluate("e=>e===document.activeElement")

        def click(label):
            page.get_by_role("button", name=label, exact=True).click()

        click("Delete note")
        assert page.evaluate("document.activeElement.textContent") == "Cancel"
        page.keyboard.press("Escape")
        assert title.input_value() == "Reading list"
        click("Delete note")
        click("Delete")
        assert title.input_value() == "The winter garden"
        note.press("End")
        note.press_sequentially("x" * 65)
        note.press("ControlOrMeta+z")
        assert note.input_value() == "**Collect seed from the meadow.**"
        if chromium:
            ime = context.new_cdp_session(page)
            for _ in range(8):
                for size in range(1, 9):
                    ime.send(
                        "Input.imeSetComposition",
                        {
                            "text": "x" * size,
                            "selectionStart": size,
                            "selectionEnd": size,
                        },
                    )
                ime.send("Input.insertText", {"text": "x" * 8})
            for _ in range(8):
                click("Undo")
            assert note.input_value() == "**Collect seed from the meadow.**"
        click("Undo")
        assert title.input_value() == "Reading list"
        click("Redo")
        assert title.input_value() == "The winter garden"
        click("Undo")
        click("+ New note")
        assert title.input_value() == ""
        click("Undo")
        assert title.input_value() == "Reading list"
        click("The winter garden")
        assert note.input_value() == "**Collect seed from the meadow.**"
    page.get_by_text("Saved on this device", exact=True).wait_for()
    assert not requests, requests
    context.close()
    context = browser.launch_persistent_context(profile, offline=True, **options)
    page = context.pages[0]
    page.goto(url)
    page.wait_for_selector("h1")
    if name == "canvas":
        assert abs(page.locator(".board button").first.bounding_box()["x"] - end) < 1
    else:
        page.get_by_text("Read", exact=True).click()
        assert (
            page.locator(".preview strong").inner_text()
            == "Collect seed from the meadow."
        )
        other = context.new_page()
        other.goto(url)
        stale = other.get_by_role("textbox", name="Note", exact=True)
        stale.wait_for()
        page.get_by_text("Write", exact=True).click()
        page.get_by_role("textbox", name="Note", exact=True).fill("First tab wins")
        other.get_by_text("Changed in another tab.", exact=False).wait_for()
        stale.fill("Stale edit")
        assert other.locator("nav button").last.is_disabled()
        assert stale.input_value() == "Stale edit"
        other.reload()
        assert stale.input_value() == "First tab wins"
        other.close()
        page.get_by_text("Undo", exact=True).click()
        page.get_by_text("Read", exact=True).click()
    label = name + ("-phone" if phone else "-desktop")
    if not chromium:
        label = "firefox-" + label.replace("-phone", "-narrow")
    page.screenshot(path=output / (label + ".png"), full_page=True)
    print(label, "offline restart passed", page.evaluate("performance.now()"), "ms")
    if name == "pocket":
        key = "hug.surface/1/pocket/notes"
        newer = '[{"title":"Other","body":"Version","attachments":[]}]'
        for damaged in ("null", "[]", newer):
            page.evaluate("([k,v]) => localStorage.setItem(k,v)", [key, damaged])
            page.reload()
            page.get_by_text("Cannot read device storage.", exact=False).wait_for()
            page.get_by_label("Note", exact=True).fill("Do not overwrite")
            assert page.evaluate("k => localStorage.getItem(k)", key) == damaged
    context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("examples", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--browser", choices=("chromium", "firefox"), default="chromium"
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as work, sync_playwright() as playwright:
        root = Path(work) / "site"
        handler = partial(SimpleHTTPRequestHandler, directory=root)
        for name in ("canvas", "pocket"):
            build(args.examples / name, root / name)
            for phone in (False, True):
                with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                    Thread(target=server.serve_forever, daemon=True).start()
                    exercise(
                        getattr(playwright, args.browser),
                        server,
                        Path(work) / f"{name}{phone}",
                        args.output,
                        name,
                        phone,
                    )


if __name__ == "__main__":
    main()

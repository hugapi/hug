"""Headless browser half of native_shipping.py, accepting only the test listener."""

import os
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def edit(page, express):
    preview = page.frame_locator("#preview")
    expect(page.locator("#prop-label")).to_have_value("Weight (kg)")
    expect(page.locator("#prop-hint")).to_have_value("Include packaging.")
    expect(preview.locator("h1")).to_have_text("Parcel costs")
    expect(preview.locator("form,script,button[type=submit]:enabled")).to_have_count(0)
    if express:
        expect(preview.locator('[name="speed"]')).to_have_value("standard")

    for layer, prop, text in (
        ("@button", "button", "Get quote"),
        ("@result", "result_label", "Quote <USD>"),
    ):
        page.locator(f'#tree [data-key="{layer}"]').press("Enter")
        control = page.locator("#prop-" + prop)
        control.press("Control+a")
        page.keyboard.type(text)
    expect(preview.locator(".result h2")).to_have_text("Quote <USD>")
    page.keyboard.press("Control+s")
    diff = page.locator("#body pre")
    expect(diff).to_contain_text('button = "Get quote"')
    expect(diff).to_contain_text('result_label = "Quote <USD>"')
    page.get_by_role("button", name="Save changes").press("Enter")
    expect(page.locator("#status")).to_have_text("Saved")


def calculate(page, express):
    expect(page).to_have_title("Parcel costs")
    weight = page.locator('input[name="weight"]')
    international = page.get_by_role("checkbox", name="International")
    speed = page.get_by_role("combobox", name="Speed")
    submit = page.get_by_role("button", name="Get quote")
    result = page.locator("#hug-result")
    expect(weight).to_have_accessible_name("Weight (kg)")
    expect(international).not_to_be_checked()
    expect(speed).to_have_count(int(express))
    if express:
        expect(speed).to_have_value("standard")

    def send(expected=None):
        with page.expect_response(lambda r: r.request.method == "POST") as response:
            submit.press("Space")
        assert response.value.status == (200 if expected else 400)
        # With scripting off each POST replaces the whole page. Wait for
        # native autofocus before sending the next sequence of keystrokes.
        page.wait_for_load_state("load")
        if expected is None:
            expect(result).to_have_count(0)
            expect(weight).to_have_attribute("aria-invalid", "true")
        else:
            expect(result).to_have_text(expected)
            expect(page.locator(".result h2")).to_have_text("Quote <USD>")
            expect(page.locator("[aria-invalid=true]")).to_have_count(0)

    send()
    expect(page.locator(".errors")).to_be_focused()
    page.locator(".errors a").press("Enter")
    expect(weight).to_be_focused()
    weight.fill("bad")
    expect(weight).to_have_value("bad")
    send()
    expect(weight).to_have_value("bad")
    expect(page.locator(".errors")).to_be_focused()
    page.locator(".errors a").press("Enter")
    expect(weight).to_be_focused()
    weight.fill("10")
    expect(weight).to_have_value("10")
    send("12.5")
    international.press("Space")
    expect(international).to_be_checked()
    send("45.0")
    if express:
        expect(speed).to_have_value("standard")
        speed.press("ArrowDown")
        expect(speed).to_have_value("express")
        expect(international).to_be_checked()
        send("53.0")
        expect(speed).to_have_value("express")
    weight.fill("")
    send()


if __name__ == "__main__":
    mode, example = sys.argv[1:]
    url = urlsplit(sys.stdin.read())
    if url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port:
        raise ValueError("Expected a test loopback listener.")
    with sync_playwright() as engine:
        browser = getattr(engine, os.getenv("GUIBUILDER_BROWSER", "chromium"))
        with (
            browser.launch() as driver,
            driver.new_page(java_script_enabled=mode == "edit") as page,
        ):
            page.set_default_timeout(5000)
            page.route(
                "**/*",
                lambda r: (
                    r.continue_()
                    if r.request.url.startswith(f"http://{url.netloc}/")
                    else r.abort()
                ),
            )
            page.goto(url.geturl())
            {"edit": edit, "live": calculate}[mode](page, example == "express")

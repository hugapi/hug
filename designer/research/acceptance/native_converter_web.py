"""Exercise the browser converter with the original offline fixtures."""

import json
import os
import sys
from base64 import b64decode
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

BAD_ROWS = '001;"Oak'
ROWS = '001;"Oak, Inc.";  paid \n002;"Birds\nand Bees";   =1+2'
FILE = "Orchard-private-canary.png"
BAD_PNG = b"private-image-bytes"
OVERSIZED = b"x" * 24001


def exercise(page, kind, icon):
    is_csv = kind == "csv"
    label = "Catalog rows" if is_csv else "Local icon"
    action = page.get_by_role(
        "button", name="Convert rows" if is_csv else "Send PNG and convert"
    )
    data = page.get_by_label(label)
    output = page.locator("#hug-result")
    expect(data).to_be_enabled()
    posts = []
    page.on("request", lambda r: posts.append(r.method) if r.method == "POST" else None)

    def submit(problem=None, *, code="input_error"):
        count = len(posts)
        with page.expect_response(lambda r: r.request.method == "POST") as sent:
            action.press("Enter")
        response = sent.value
        assert response.status == (400 if problem else 200), response.status
        assert len(posts) == count + 1
        if not is_csv:
            assert (
                FILE not in response.text() and BAD_PNG.decode() not in response.text()
            )
            expect(data).to_have_value("")
        if problem:
            field, reason = problem
            expect(output).to_have_count(0)
            expect(field).to_have_attribute("aria-invalid", "true")
            expect(field).to_have_attribute("data-code", code)
            error = field.get_attribute("aria-describedby").split()[0]
            expect(page.locator("#" + error)).to_contain_text(reason)
            if not is_csv:
                expect(page.locator(".errors")).to_contain_text("Select the file again")
            page.locator(".errors a").press("Enter")
            expect(field).to_be_focused()
            return
        expect(page.locator(".result h2")).to_have_text(
            "Converted catalog" if is_csv else "Printable icon"
        )
        expect(output).to_have_css("white-space", "pre")
        return output.text_content()

    if is_csv:
        source = page.get_by_label("Input delimiter")
        target = page.get_by_label("Output delimiter")
        trim = page.get_by_label("Trim outer spaces")
        expect(source).to_have_value("tab")
        expect(target).to_have_value("comma")
        data.fill(BAD_ROWS)
        source.select_option("semicolon")
        target.select_option("tab")
        trim.check()
        submit((data, "quotation marks"))
        expect(data).to_have_value(BAD_ROWS)
        expect(source).to_have_value("semicolon")
        expect(target).to_have_value("tab")
        expect(trim).to_be_checked()
        data.fill(ROWS)
        tab = submit()
        target.select_option("comma")
        return [tab, submit()]

    def pick(value):
        count = len(posts)
        data.set_input_files({"name": FILE, "mimeType": "image/png", "buffer": value})
        assert len(posts) == count

    expect(data).to_have_attribute("accept", "image/png")
    size = page.get_by_label("Maximum side")
    invert = page.locator('[name="invert"]')
    pick(OVERSIZED)
    submit((data, "24000"), code="file_too_large")
    pick(BAD_PNG)
    submit((data, "Choose a still PNG"))
    pick(icon)
    size.fill("81")
    invert.check()
    submit((size, "1 to 80"))
    expect(size).to_have_value("81")
    expect(invert).to_be_checked()
    size.fill("5")
    invert.uncheck()
    pick(icon)
    rendered = submit()
    pick(icon)
    invert.check()
    return [rendered, submit()]


def run(url, mode, kind, icon):
    if (
        not __debug__
        or urlsplit(url).hostname != "127.0.0.1"
        or urlsplit(url).scheme != "http"
    ):
        raise ValueError("Use local HTTP with assertions enabled.")
    with sync_playwright() as driver:
        browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        with browser.new_page(java_script_enabled=mode == "design") as page:
            page.set_default_timeout(6000)
            page.goto(url)
            if mode == "design":
                frame = page.frame_locator("#preview")
                if kind == "csv":
                    expect(frame.get_by_label("Catalog rows")).to_have_attribute(
                        "rows", "8"
                    )
                    expect(
                        frame.get_by_role("button", name="Convert rows")
                    ).to_be_disabled()
                    expect(frame.get_by_label("Input delimiter")).to_have_value("tab")
                    expect(frame.get_by_label("Output delimiter")).to_have_value(
                        "comma"
                    )
                else:
                    picker = frame.get_by_label("Local icon")
                    expect(picker).to_be_disabled()
                    expect(picker).to_have_attribute("accept", "image/png")
                    expect(frame.locator("body")).to_contain_text("24000 bytes")
                expect(frame.locator("form,script")).to_have_count(0)
                return []
            return exercise(page, kind, b64decode(icon, validate=True))


if __name__ == "__main__":
    print(json.dumps(run(**json.load(sys.stdin))))

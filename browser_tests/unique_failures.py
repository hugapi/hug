"""Run alongside unique_workflows.py in a disposable, built example copy."""

import json
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

from hug.surface import document, inferred, save
from hug.surface.web import build
from unique_workflows import serve


def verify(page, url):
    assert page.request.get(url + "/missing").status == 404
    assert page.request.post(url + "/login").status in (404, 405)
    assert (
        "frame-ancestors 'none'"
        in page.request.get(url).headers["content-security-policy"]
    )
    sent = []
    status = 200

    def handle(route):
        sent.append(route.request.post_data_json)
        route.fulfill(
            status=status,
            json={"label": "Check", "cents": 30, "session_secret": "PRIVATE"},
        )

    page.route("**/api/record", handle)
    page.goto(url + "/optional/")
    assert page.get_by_label("Quantity").get_attribute("placeholder") == "Default: 25"
    page.get_by_text("Quote", exact=True).click()
    page.get_by_text("Check", exact=False).wait_for()
    assert sent == [{}]
    page.goto(url)
    page.get_by_label("Description").fill("Check")
    page.get_by_label("Amount (USD)").fill("0.30")
    for status, expected in (
        (400, "Entry rejected."),
        (401, "Sign in"),
        (403, "Access denied"),
        (409, "Conflict."),
        (500, "Outcome unknown"),
        (503, "Outcome unknown"),
        (200, "Recorded"),
    ):
        with page.expect_response("**/api/record"):
            page.get_by_text("Record entry").click()
        page.get_by_text(expected, exact=False).wait_for()
        if status >= 500:
            count = len(sent)
            submit = page.get_by_text("Record entry")
            assert submit.is_disabled()
            page.locator("form").evaluate("form=>form.requestSubmit()")
            assert len(sent) == count
            page.get_by_role("button", name="I checked the outcome").click()
            assert submit.is_enabled() and len(sent) == count
        assert page.locator(".chart div").count() == (4 if status == 200 else 3)
    saved = page.evaluate("JSON.stringify(localStorage)")
    assert "Check" in saved and "PRIVATE" not in saved
    page.evaluate("() => { Storage.prototype.setItem=()=>{throw Error('quota')} }")
    page.get_by_label("Description").fill("Check")
    page.get_by_label("Amount (USD)").fill("0.30")
    count = len(sent)
    submit = page.get_by_text("Record entry")
    submit.click()
    page.get_by_text("Server accepted", exact=False).wait_for()
    assert submit.is_disabled()
    page.locator("form").evaluate("form=>form.requestSubmit()")
    assert len(sent) == count + 1


def insecure_notebook(page):
    # Fulfill a simulated plaintext LAN origin entirely in Chromium.
    site = Path("pocket/site")
    build(site.parent, site)

    story = False

    def respond(route):
        name = route.request.url.rsplit("/", 1)[-1] or "index.html"
        if name == "surface.json":
            model = json.loads((site / name).read_text())
            model["tokens"] = {
                "darkPaper": "#101215",
                "darkInk": "#f5f5f5",
                "hover": "#1b2a4a",
            }
            if story:
                planner = {
                    "kind": "calculation",
                    "title": "Estimate",
                    "inputs": {
                        "count": {
                            "label": "Count",
                            "min": -10,
                            "max": 10,
                            "initial": -2,
                        }
                    },
                    "outputs": {"Estimate": ["*", "count", 2]},
                    "children": [],
                }
                model["root"] = {
                    "kind": "story",
                    "children": [],
                    "items": [
                        {"title": "Reed", "paragraphs": ["One."], "alt": "Lines"}
                    ],
                }
                model["root"] = {
                    "kind": "column",
                    "children": [model["root"], planner, planner],
                }
            route.fulfill(json=model)
        elif name in (
            "index.html",
            "surface.css",
            "surface.js",
            "icon.png",
            "manifest.webmanifest",
        ):
            route.fulfill(path=site / name)
        else:
            route.abort()

    page.route("http://lan.test/**", respond)
    page.emulate_media(color_scheme="dark", reduced_motion="reduce")
    page.goto("http://lan.test/")
    assert not page.evaluate("isSecureContext")
    note = page.get_by_label("Note", exact=True)
    note.fill("Keeps a draft")
    page.get_by_text("Saved on this device").wait_for()
    page.reload()
    assert note.input_value() == "Keeps a draft"
    unselected = page.locator('nav button[aria-current="false"]').first
    assert unselected.evaluate("e=>getComputedStyle(e).color") == "rgb(245, 245, 245)"
    for button in (unselected, page.locator('nav button[aria-current="true"]').first):
        button.hover()
        assert (
            button.evaluate("e=>getComputedStyle(e).backgroundColor")
            == "rgb(27, 42, 74)"
        )
        assert button.evaluate("e=>getComputedStyle(e).color") == "rgb(255, 255, 255)"
    assert note.evaluate("e=>getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)"
    assert (
        page.locator("aside > button").evaluate(
            "e=>getComputedStyle(e).backgroundColor"
        )
        == "rgb(65, 64, 201)"
    )
    story = True
    page.reload()
    sliders = page.get_by_role("slider", name="Count")
    sliders.first.press("ArrowRight")
    assert page.locator(".calculation dd").all_text_contents() == ["-2", "-4"]
    reset = page.get_by_role("button", name="Reset inputs").first
    reset.hover()
    assert reset.evaluate("e=>getComputedStyle(e).color") == "rgb(255, 255, 255)"
    reset.click()
    assert page.locator(".calculation dd").all_text_contents() == ["-4", "-4"]
    assert (
        page.locator('.story [aria-current="true"]').evaluate(
            "e=>getComputedStyle(e).color"
        )
        == "rgb(245, 245, 245)"
    )


if __name__ == "__main__":
    root = Path("ledger")
    trial = root / "optional"
    trial.mkdir()
    (trial / "app.py").write_text(
        'def quote(quantity:int=25,note:str="standard"): return quantity\nraise AssertionError()\n'
    )
    facts = json.loads(
        subprocess.check_output(
            ["hug", "inspect", "app.py:quote", "--json", "--presentation"], cwd=trial
        )
    )
    save(
        document("quote", "Quote", inferred(facts, action="/api/record")),
        trial / "surface.json",
    )
    build(trial, root / "site/optional")
    with serve("ledger", 8731) as url, sync_playwright() as pw:
        page = pw.chromium.launch().new_page(service_workers="block")
        page.set_default_timeout(6000)
        verify(page, url)
        insecure_notebook(page)
    print(
        "Default omission, ASGI errors, rollback, unknown outcomes and storage projection passed"
    )

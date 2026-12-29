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
        assert page.locator(".chart div").count() == (4 if status == 200 else 3)
    saved = page.evaluate("JSON.stringify(localStorage)")
    assert "Check" in saved and "PRIVATE" not in saved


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
    print(
        "Default omission, ASGI errors, rollback, unknown outcomes and storage projection passed"
    )

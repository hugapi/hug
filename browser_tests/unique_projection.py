"""Bridge an import-free form and its explicitly bound ASGI application."""

import argparse
import json
import os
import re
import runpy
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

import hug
from hug.surface import from_inspection, save
from hug.surface.web import application, build

SOURCE = """from typing import Annotated, Literal
def estimate(note:str|None, memo: Annotated[str, hug.Length(min=2, max=12)], taxable: bool, price: Annotated[float, hug.Range(gt=-2,lt=100)], rush: bool=True, count: Annotated[int,hug.Range(ge=1,le=80)]=8, paper:Literal["Matte","Satin"]="Matte", stock:Literal["none","default"]|None="default", extra:Annotated[int,hug.Range(ge=1)]|None=5, proof:bool|None=True):
    if price == 0:
        return hug.Response(None, status=204)
    if price < 0:
        return hug.Response({"error":"Invalid price"}, status=400)
    return {"total": price * count,"note":note,"stock":stock,"extra":extra,"proof":proof, "rush": rush, "taxable":taxable,"memo":memo,"paper":paper}
"""
PRESENTATION = """[estimate]
title = "Print estimate"
button = "Calculate"
[estimate.fields.memo]
label="Project"
hint="Include the stock"
rows=3
"""


@contextmanager
def serve(routes, site):
    config = uvicorn.Config(
        application(routes, site, host="127.0.0.1:0"),
        host="127.0.0.1",
        port=0,
        log_level="error",
    )
    with config.bind_socket() as sock:
        host = f"127.0.0.1:{sock.getsockname()[1]}"
        config.app = application(routes, site, host=host)
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(150):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("ASGI server exited")
                time.sleep(0.03)
            assert server.started
            yield "http://" + host
        finally:
            server.should_exit = True
            thread.join(timeout=8)
            assert not thread.is_alive()


def exercise(root, output, engine="chromium"):
    app = root / "quote.py"
    app.write_text(
        'import hug\nfrom pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
        + SOURCE
    )
    (root / "quote.hug.toml").write_text(PRESENTATION)

    def inspect(*args):
        return json.loads(
            subprocess.check_output(
                ["hug", "inspect", "quote.py:estimate", *args],
                cwd=root,
                env={**os.environ, "HUG_PYTHON": str(root / "missing")},
            )
        )

    model = inspect("--surface")
    assert from_inspection(inspect("--json", "--presentation")) == model
    assert not (root / "imported").exists()
    doc = root / "surface.json"
    model["tokens"].update(
        gradient="linear-gradient(45deg, #ffffff, #ffeeee)",
        darkPaper="#111111",
        darkInk="#ffffff",
    )
    save(model, doc)
    site = root / "site"
    build(root, site)
    with sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, service_workers="block"
        )
        page.set_default_timeout(5000)
        posts = []
        page.on(
            "request",
            lambda req: (
                posts.append(req.post_data_json) if req.method == "POST" else None
            ),
        )
        with serve(hug.Group(), site) as url:
            page.goto(url)
            page.get_by_text("Preview only.", exact=False).wait_for()
            body = page.locator("body")
            page.emulate_media(color_scheme="dark")
            expect(body).to_have_css("background-image", "none")
            expect(body).to_have_css("background-color", "rgb(17, 17, 17)")
            page.emulate_media(color_scheme="light")
            expect(body).to_have_css(
                "background-image", re.compile(r"^linear-gradient")
            )
            assert page.get_by_role("button", name="Calculate").is_disabled()
            page.get_by_label("Project").fill("Paper")
            page.get_by_label("Price").fill("1.25")
            page.get_by_label("Price").press("Enter")
            assert not posts
            assert page.get_by_label("Project").get_attribute("rows") == "3"
            assert page.get_by_label("Project").bounding_box()["height"] < 140
            page.screenshot(path=output / "preview.png", full_page=True)
        # Only this explicit step binds the handler. The source function is unchanged.
        routes = hug.Group()
        namespace = runpy.run_path(str(app))
        assert (root / "imported").exists()
        routes.post("/api/estimate")(namespace["estimate"])
        model["root"]["children"][1]["action"] = "/api/estimate"
        save(model, doc)
        build(root, root / "connected")
        with serve(routes, root / "connected") as url:
            page.goto(url)
            page.get_by_label("Project").fill("Etching")
            page.get_by_label("Price").fill("1.25")
            button = page.get_by_role("button", name="Calculate")
            button.click()
            assert not posts
            page.get_by_label("Taxable").select_option("false")
            button.click()
            expect(page.get_by_label("Note mode")).to_be_focused()
            assert not posts
            page.get_by_label("Note mode").select_option("value")
            expect(
                page.get_by_label("Extra mode").locator("option:checked")
            ).to_have_text("Default: 5")
            count = page.get_by_label("Count")
            memo = page.get_by_label("Project")
            price = page.get_by_label("Price")
            for control, value, reason in [
                (memo, "🌿", "at least 2"),
                (memo, "abcdefghijkl🌿", "at most 12"),
                (price, "-2", "greater than -2"),
                (price, "100", "less than 100"),
                (count, "0", "at least 1"),
                (count, "81", "at most 80"),
            ]:
                previous = control.input_value()
                control.fill(value)
                button.click()
                expect(page.locator('div[role="status"]')).to_contain_text(reason)
                expect(control).to_be_focused()
                assert not posts
                control.fill(previous)
                expect(page.locator('div[role="status"]')).to_be_empty()
            # A separate client cannot evade Python validation by skipping these controls.
            response = page.request.post(
                url + "/api/estimate",
                data={"note": None, "memo": "🌿", "price": 1.25, "taxable": False},
                headers={"Origin": url},
            )
            assert response.status in (400, 422), response.status
            count.fill("9007199254740993")
            button.click()
            page.get_by_text("Enter a number within the supported range.").wait_for()
            assert not posts and count.evaluate("e=>document.activeElement===e")
            count.fill("")
            button.click()
            page.get_by_text('"total":10', exact=False).wait_for()
            assert posts == [
                {"note": "", "memo": "Etching", "taxable": False, "price": 1.25}
            ]
            assert '"rush":true' in page.locator('div[role="status"]').inner_text()
            assert '"paper":"Matte"' in page.locator('div[role="status"]').inner_text()
            status = page.locator('div[role="status"]')
            assert json.loads(status.inner_text())["stock"] == "default"
            note = page.get_by_label("Note", exact=True)
            note.fill("Draft")
            page.get_by_label("Note mode").select_option("none")
            expect(note).to_be_hidden()
            page.get_by_label("Stock mode").select_option("value")
            page.get_by_role("combobox", name="Stock", exact=True).select_option("none")
            page.get_by_label("Extra mode").select_option("value")
            extra = page.get_by_label("Extra", exact=True)
            extra.fill("0")
            button.click()
            expect(status).to_contain_text("at least 1")
            assert len(posts) == 1
            page.get_by_label("Extra mode").select_option("none")
            page.get_by_label("Proof mode").select_option("value")
            page.get_by_role("combobox", name="Proof", exact=True).select_option(
                "false"
            )
            button.click()
            expect(status).to_contain_text('"stock":"none"')
            assert posts[-1] == {
                "memo": "Etching",
                "price": 1.25,
                "taxable": False,
                "note": None,
                "stock": "none",
                "extra": None,
                "proof": False,
            }
            actual = json.loads(status.inner_text())
            assert actual["extra"] is None and actual["proof"] is False
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=output / "nullable.png", full_page=True)
            page.get_by_label("Note mode").select_option("value")
            expect(note).to_have_value("Draft")
            page.get_by_label("Stock mode").select_option("none")
            page.get_by_label("Extra mode").select_option("default")
            page.get_by_label("Proof mode").select_option("default")
            page.get_by_label("Paper").select_option("Satin")
            button.click()
            page.get_by_text('"paper":"Satin"', exact=False).wait_for()
            assert posts[-1]["paper"] == "Satin"
            assert posts[-1]["stock"] is None and posts[-1]["note"] == "Draft"
            assert not {"extra", "proof"}.intersection(posts[-1])
            actual = json.loads(status.inner_text())
            assert actual["extra"] == 5 and actual["proof"] is True
            page.get_by_label("Rush").select_option("false")
            page.get_by_label("Price").fill("-1")
            button.click()
            page.get_by_text("Entry rejected.").wait_for()
            assert posts[-1]["rush"] is False
            page.screenshot(path=output / "denied.png", full_page=True)
            page.get_by_label("Price").fill("0")
            button.click()
            page.get_by_text("Submitted.", exact=True).wait_for()
            assert button.is_enabled()
            page.route("**/api/estimate", lambda route: route.abort())
            button.click()
            page.get_by_text("Outcome unknown", exact=False).wait_for()
            assert button.is_disabled()
            count.fill("3")
            page.get_by_text("Outcome unknown", exact=False).wait_for()
            assert button.is_disabled()
            attempts = len(posts)
            page.locator("form").evaluate("form=>form.requestSubmit()")
            page.get_by_role("button", name="I checked the outcome").click()
            assert button.is_enabled() and len(posts) == attempts
        browser.close()
    print(
        "Source-only inference, disconnected form, typed submissions, default omission, explicit nulls and Python rejection passed"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--browser", choices=("chromium", "firefox"), default="chromium"
    )
    args = parser.parse_args()
    args.output.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), args.output, args.browser)

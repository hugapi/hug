"""Check the exported review in Chromium, including touch and history."""

import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def check(root, proof):
    proof.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(SimpleHTTPRequestHandler, directory=root)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        browser = pw.chromium.launch()
        for w in (1440, 390, 320):
            page = browser.new_page(
                viewport={"width": w, "height": 980},
                has_touch=w < 500,
                reduced_motion="reduce" if w < 500 else "no-preference",
                permissions=["clipboard-read", "clipboard-write"],
            )
            errors = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.goto(origin + ("/es" if w == 390 else "") + "/?kg=9&view=mcp")
            loc = page.locator
            modes = loc(".keys [data-mode]").evaluate_all(
                "nodes=>nodes.map(b=>b.dataset.mode)"
            )
            loc(".ask-change").first.click()
            assert (
                loc("[data-view]").evaluate_all("nodes=>nodes.map(b=>b.dataset.view)")
                == modes
            )
            expect(loc(".strands a")).to_have_attribute("href", "/extend/")
            expect(loc("#mass")).to_have_value("9")
            expect(loc("[data-view=mcp]")).to_have_attribute("aria-pressed", "true")
            expect(loc("#why")).to_be_hidden()
            loc("#guess").select_option("same")
            loc("#inspect").press("Enter")
            expect(loc("#why")).to_be_visible()
            expect(loc("#feedback")).to_contain_text("11.25")
            loc("#approve").tap() if w < 500 else loc("#approve").press("Enter")
            expect(loc("#decision")).to_contain_text("$11.25")
            expect(loc("#decision")).to_contain_text("$21.25")
            expect(loc("#line")).to_contain_text("21.25")
            expect(loc("#schema pre")).to_contain_text('"type": "boolean"')
            expect(loc("#schema pre")).to_contain_text('"default": false')
            expect(loc("#undo")).to_be_focused()
            if w < 500:
                expect(loc(".spark")).to_have_count(0)
            page.evaluate("document.fonts.ready")
            page.screenshot(path=proof / f"review-{w}.png", full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            saved = page.url
            loc("#share").click()
            expect(loc("#share")).to_have_text("¡Copiado!" if w == 390 else "Copied!")
            assert page.evaluate("navigator.clipboard.readText()") == saved
            loc("#toggle").uncheck()
            expect(loc("#amount")).to_have_text("$11.25")
            page.go_back()
            expect(loc("#amount")).to_have_text("$21.25")
            page.goto(saved)
            page.reload()
            expect(loc("#amount")).to_have_text("$21.25")
            loc("#language").click()
            expect(loc("#amount")).to_have_text("$21.25")
            for button in loc("[data-view]").all():
                button.click()
                mode = button.get_attribute("data-view")
                if mode == "http":
                    expect(loc("#line")).to_contain_text('{"weight":9,"express":true}')
                if mode == "cli":
                    expect(loc("#line")).to_contain_text("shipping 9 --express")
                if mode == "phone":
                    expect(loc("#extra")).to_be_hidden()
                expect(loc("#amount")).to_have_text(
                    "1125 ¢"
                    if button.get_attribute("data-view") == "phone"
                    else "$21.25"
                )
            page.context.set_offline(True)
            loc("#undo").click()
            loc("#decline").click()
            expect(loc("#amount")).to_have_text("$11.25")
            loc("#request").select_option("buy")
            expect(loc("#approve")).to_be_hidden()
            loc("#request").select_option("international")
            loc("#approve").click()
            expect(loc("#amount")).to_have_text("$29.25")
            loc("#request").select_option("limit")
            loc("#mass").select_option("16")
            loc("#approve").click()
            expect(loc("#amount")).to_have_text("Maximum 15 kg")
            loc("#mass").select_option("15")
            expect(loc("#amount")).to_have_text("$18.75")
            loc("#mass").select_option("16")
            loc("#reset").click()
            expect(loc("#amount")).to_have_text("$20.00")
            page.context.set_offline(False)
            page.goto(origin + "/change/?view=unknown&kg=0&request=buy&stage=approved")
            expect(loc("#amount")).to_have_text("$5.00")
            expect(loc("#approve")).to_be_hidden()
            assert not errors, errors
            page.close()
        page = browser.new_page(java_script_enabled=False)
        page.goto(origin + "/change/")
        expect(page.locator("noscript p")).to_contain_text("15.0")
        page.goto(origin + "/records/")
        source = Path(__file__).resolve().parents[1] / "ai/ribbon/runs.jsonl"
        assert page.locator("pre code").last.text_content() == source.read_text()
        for route in ("evidence", "film"):
            page.goto(origin + "/" + route + "/")
            page.screenshot(path=proof / f"{route}-desktop.png", full_page=True)
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))

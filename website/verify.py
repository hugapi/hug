"""Build twice, check the export, and drive offline-capable Chromium journeys."""

import ast
import calendar
import functools
import math
import statistics
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from PIL import Image, ImageChops
from playwright.sync_api import expect, sync_playwright

from hug.library import forms

ROOT = Path(__file__).resolve().parent
PROOF = ROOT.parent / "target" / "canopy-proof"
MODES = ["cli", "http", "desktop", "web", "tui", "phone", "mcp"]


def build(dest):
    subprocess.run(["hug", "build", ROOT, "--static", "--output", dest], check=True)
    return {
        file.relative_to(dest): file.read_bytes()
        for file in dest.rglob("*")
        if file.is_file()
    }


def check_files(root):
    original = Image.open(ROOT / "assets/everything.png").convert("RGBA")
    exported = Image.open(root / "assets/everything.png").convert("RGBA")
    assert original.size == exported.size
    assert ImageChops.difference(original, exported).getbbox(alpha_only=False) is None
    for page in root.rglob("*.html"):
        soup = BeautifulSoup(page.read_text(), "html.parser")
        for tag in soup.select("[href], [src]"):
            link = tag.get("href") or tag.get("src")
            target = urlsplit(urljoin("/" + page.relative_to(root).as_posix(), link))
            if target.netloc or target.scheme:
                continue
            file = root / unquote(target.path).lstrip("/")
            if file.is_dir():
                file /= "index.html"
            assert file.is_file(), (page, link)
    soup = BeautifulSoup((root / "stdlib/index.html").read_text(), "html.parser")
    for entry in soup.select(".index li"):
        name = entry.h2.text
        module, op = name.split(".")
        assert not forms(name)["symbols"][0]["reason"]
        operation = getattr(
            {"calendar": calendar, "statistics": statistics, "math": math}[module], op
        )
        for option in entry.select("option"):
            try:
                result = str(operation(ast.literal_eval(option.text)))
            except ValueError as exc:
                result = type(exc).__name__
            assert result == option["value"], (name, result)
    print("Banner pixels, local links and standard library examples passed")


def fit(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
    assert page.evaluate("[...document.images].every(i=>i.hasAttribute('alt'))")


def journey(browser, base, width, spanish=False):
    errors = []
    context = browser.new_context(
        viewport={"width": width, "height": 844 if width < 700 else 900},
        has_touch=width < 700,
        reduced_motion="reduce",
        permissions=["clipboard-read", "clipboard-write"],
    )
    page = context.new_page()
    page.set_default_timeout(3500)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda msg: errors.append(msg.text) if msg.type == "error" else None
    )
    page.on(
        "request",
        lambda req: errors.append(req.url) if not req.url.startswith(base) else None,
    )
    page.goto(base + ("es/" if spanish else ""))
    page.evaluate("document.fonts.ready")
    lang = "es" if spanish else "en"
    loc = page.locator
    fit(page)
    assert page.evaluate("document.getAnimations().length === 0")
    expect(loc("#motion")).to_be_hidden()
    assert loc(".intro img").evaluate(
        "i=>i.naturalWidth===1344 && Math.abs(i.width/i.height-1344/624)<0.05"
    )
    page.screenshot(path=PROOF / f"{lang}-{width}.png")
    print(
        lang,
        width,
        page.evaluate(
            "({ms:performance.getEntriesByType('navigation')[0].loadEventEnd,bytes:performance.getEntriesByType('resource').reduce((sum,r)=>sum+r.transferSize,0)})"
        ),
    )
    page.keyboard.press("Tab")
    expect(loc(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(loc("main")).to_be_focused()
    loc(".source pre button").click()
    assert (
        page.evaluate("navigator.clipboard.readText()").strip()
        == (ROOT / "shipping.py").read_text().strip()
    )
    loc("#kg").fill("9")
    code = loc(".source code").inner_text()
    assert code.strip() == (ROOT / "shipping.py").read_text().strip()
    for mode in MODES:
        key = loc(f'[data-mode="{mode}"]')
        if width < 700:
            key.tap()
        else:
            key.focus()
            page.keyboard.press("Enter")
        expect(key).to_have_attribute("aria-pressed", "true")
        expect(loc(".lane.lit")).to_have_attribute("data-stripe", mode)
        assert loc("#kg").input_value() == "9"
        expect(loc("[data-next]:visible")).to_have_attribute("data-next", mode)
        assert key.evaluate("""key => getComputedStyle(key).backgroundColor ===
            getComputedStyle(document.querySelector('.stage')).backgroundColor""")
        if mode == "desktop":
            assert loc("#answer").evaluate(
                "el => getComputedStyle(el).color === 'rgb(34, 55, 79)'"
            )
        assert loc(".source code").inner_text() == code
        assert "11.25" not in loc("#answer").inner_text()
        if mode == "mcp":
            loc("summary").first.click()
            assert "double" in loc("details").first.inner_text()
            loc("#plus").click()
            assert loc("details").first.evaluate("e=>e.open")
            loc("#minus").click()
        if mode != "cli":
            assert loc("#command").evaluate("""el => {
                const text = el.querySelector('code').getBoundingClientRect();
                const button = el.querySelector('button').getBoundingClientRect();
                return text.right <= button.left && button.right <= el.getBoundingClientRect().right + 1;
            }"""), mode
        if mode == "phone":
            loc(".handset input").press("ArrowRight")
            expect(loc("#answer")).to_contain_text("1250")
            loc(".handset input").press("ArrowLeft")
        elif mode == "tui":
            loc("#edit").press("Enter")
            loc("#controls input").fill("9")
            page.keyboard.press("Enter")
            expect(loc("#go")).to_be_focused()
            page.keyboard.press("ArrowUp")
            expect(loc("#edit")).to_be_focused()
            page.keyboard.press("ArrowDown")
            page.keyboard.press("Enter")
        else:
            loc("#go").click()
        expect(loc("#answer")).to_contain_text("1125" if mode == "phone" else "11.25")
        fit(page)
        if width in (390, 1280) and not spanish:
            loc(".stage").screenshot(path=PROOF / f"{mode}-{width}.png")
        loc("#copyPrompt" if mode == "cli" else "#command button").click()
        copied = page.evaluate("navigator.clipboard.readText()")
        assert (
            copied
            == {
                "cli": "hug run app.py shipping 9",
                "http": "hug serve app.py",
                "desktop": "hug ui app.py",
                "web": "hug web app.py",
                "tui": "hug tui app.py",
                "mcp": "hug mcp app.py",
                "phone": "hug build . --platform android --android-arch android-x64 --unsigned --output phone-build",
            }[mode]
        )
        loc("#share").click()
        shared = page.evaluate("navigator.clipboard.readText()")
        assert shared == page.url and f"view={mode}" in shared and "kg=9" in shared
        page.goto(shared)
        page.reload()
        expect(loc("#kg")).to_have_value("9")
        expect(key).to_have_attribute("aria-pressed", "true")
    loc("[data-mode=desktop]").click()
    loc("#controls input").fill("13")
    loc("[data-mode=web]").click()
    expect(loc("#controls input")).to_have_value("13")
    loc("#language").click()
    expect(loc("#kg")).to_have_value("13")
    loc("[data-mode=cli]").click()
    loc("#controls input").fill("hug run app.py shipping 7.5")
    loc("#go").click()
    expect(loc("#controls input")).to_have_attribute("aria-invalid", "true")
    loc("#controls input").fill("hug run app.py shipping 8")
    loc("#controls input").press("Enter")
    expect(loc("#answer")).to_contain_text("10.0")
    loc("#kg").fill("2")
    loc("#minus").focus()
    page.keyboard.press("Enter")
    expect(loc("#minus")).to_be_focused()
    loc(".yours").click()
    expect(loc("h1")).to_contain_text("plug")
    for route in (
        "start",
        "mcp",
        "migration",
        "roadmap",
        "built",
        "showcase",
        "phone",
        "stdlib",
    ):
        page.goto(base + route + "/")
        fit(page)
        if route == "showcase":
            loc("summary").first.click()
            expect(loc("details code").first).to_contain_text("import hug")
        if route == "roadmap":
            loc("input").fill("336")
            assert loc(".index li:visible").count() == 1
    loc("input").fill("sqrt")
    loc("select").first.select_option(index=1)
    expect(loc("output").first).to_contain_text("ValueError")
    loc("input").fill("nothingmatches")
    expect(loc("[role=status]")).to_contain_text("No matches")
    page.goto(base + "handbook/")
    fit(page)
    context.set_offline(True)
    search = page.get_by_role("searchbox")
    search.fill("shipping")
    expect(loc("#matches a").first).to_be_visible()
    chapter = loc("#matches a").first.get_attribute("href")
    assert chapter.startswith(base + "manual/")
    search.fill("nonexistentguide")
    expect(loc("#count")).to_contain_text("No chapters")
    search.fill("")
    shipping = loc("#shipping")
    shipping.locator("[name=international]").check()
    shipping.get_by_role("button", name="Calculate", exact=True).click()
    expect(shipping.locator("output")).to_have_text("45.0")
    expect(shipping.locator("pre").last).to_contain_text("--international")
    shipping.locator("[name=weight]").fill("0")
    expect(shipping.locator("output")).to_contain_text("whole numbers")
    shipping.locator("[name=weight]").fill("3")
    shipping.locator("[name=international]").uncheck()
    shipping.get_by_role("button", name="Calculate", exact=True).click()
    expect(shipping.locator("output")).to_have_text("3.75")
    loc("#calculator select").select_option("subtract")
    loc("#calculator [name=b]").press("Enter")
    expect(loc("#calculator output")).to_have_text("7")
    if width in (1280, 390) and not spanish:
        page.screenshot(path=PROOF / f"handbook-{width}.png", full_page=True)
    context.set_offline(False)
    page.goto(chapter)
    expect(loc("h1").first).to_be_visible()
    for route in ("search.html", "manual/"):
        page.goto(base + route)
        context.set_offline(True)
        page.get_by_role("searchbox").fill("shipping")
        expect(
            loc("#hug-matches a" if route == "manual/" else "li a").first
        ).to_be_visible()
        context.set_offline(False)
        result = loc("#hug-matches a" if route == "manual/" else "li a").first
        result.click()
        assert page.url.startswith(base) and page.url != base + route
    assert not errors, errors
    context.close()


def verify():
    PROOF.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        root = Path(temp) / "one"
        first = build(root)
        second = build(Path(temp) / "two")
        assert first == second, [str(k) for k in first if first[k] != second.get(k)]
        print("Identical exports", len(first))
        check_files(root)
        handler = functools.partial(SimpleHTTPRequestHandler, directory=root)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}/"
            browser = pw.chromium.launch()
            for width in (390, 1440):
                page = browser.new_page(
                    viewport={"width": width, "height": 900},
                    reduced_motion="no-preference",
                )
                page.goto(base)
                page.evaluate("document.fonts.ready")
                fit(page)
                page.wait_for_function(
                    "document.getAnimations().some(a=>a.animationName==='refraction' && a.currentTime>50)"
                )
                expect(page.locator(".lane.lit")).to_have_attribute(
                    "data-stripe", "cli"
                )
                expect(page.locator(".spectrum")).to_be_visible()
                assert page.evaluate("""() => {
                    const keys = [...document.querySelectorAll('.keys > *')];
                    return keys.every((key, i) => {
                        const band = document.querySelectorAll('.lane')[i];
                        const box = key.getBoundingClientRect();
                        const stripe = band.getBoundingClientRect();
                        return getComputedStyle(key).backgroundColor === getComputedStyle(band).backgroundColor
                            && (innerWidth < 851 || (box.left === stripe.left && box.width === stripe.width))
                            && key.scrollWidth <= key.clientWidth;
                    });
                }""")
                frame = "document.querySelector('.spectrum canvas').toDataURL()"
                page.wait_for_function(
                    f"prev => {frame} !== prev", arg=page.evaluate(frame)
                )
                assert page.evaluate("""() => {
                    const canvas = document.querySelector('.spectrum canvas');
                    const ctx = canvas.getContext('2d');
                    return [...document.querySelectorAll('.keys > *')].every((key, i) => {
                        const x = (i + 0.5) * canvas.width / 8;
                        const pixel = ctx.getImageData(x, canvas.height - 1, 1, 1).data;
                        return getComputedStyle(key).backgroundColor ===
                            'rgb(' + pixel.slice(0, 3).join(', ') + ')';
                    });
                }""")
                page.screenshot(path=PROOF / f"light-{width}.png")
                page.locator("#motion").click()
                page.wait_for_function(
                    "document.getAnimations().every(a=>a.playState==='paused')"
                )
                page.evaluate("scrollTo(0,0)")
                still = page.evaluate(frame)
                page.wait_for_timeout(160)
                assert page.evaluate(frame) == still
                page.locator("#motion").click()
                page.wait_for_function(
                    "document.getAnimations().some(a=>a.animationName==='refraction' && a.playState==='running')"
                )
                page.evaluate("scrollTo(0,0)")
                page.wait_for_function(
                    f"prev => {frame} !== prev", arg=page.evaluate(frame)
                )
                page.emulate_media(reduced_motion="reduce")
                page.wait_for_timeout(100)
                still = page.evaluate(frame)
                page.wait_for_timeout(160)
                assert page.evaluate(frame) == still
                page.close()
            for width in (390, 1280, 320, 768):
                journey(browser, base, width)
                journey(browser, base, width, True)
            for width, height in ((320, 568), (390, 664)):
                page = browser.new_page(
                    viewport={"width": width, "height": height}, has_touch=True
                )
                page.goto(base)
                page.evaluate("document.fonts.ready")
                fit(page)
                assert page.locator(".intro img").bounding_box()["width"] >= 220
                expect(page.locator(".intro p")).to_be_visible()
                expect(page.locator("#plus")).to_be_in_viewport()
                page.screenshot(path=PROOF / f"compact-{width}.png")
                page.locator("#plus").tap()
                expect(page.locator("#answer")).to_contain_text("6.25")
                expect(page.locator("#answer")).to_be_in_viewport()
                page.close()
            for width in (320, 1280):
                page = browser.new_page(
                    java_script_enabled=False, viewport={"width": width, "height": 800}
                )
                page.goto(base)
                fit(page)
                expect(page.locator("#screen")).to_contain_text("5.0")
                page.screenshot(path=PROOF / f"no-js-{width}.png")
                page.locator(".under a").last.click()
                expect(page.locator("h1")).to_have_text("Your first page")
            browser.close()
            server.shutdown()
    print("Browser journeys passed")


if __name__ == "__main__":
    verify()

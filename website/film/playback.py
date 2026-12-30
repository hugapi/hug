"""Check the assembled, no-autoplay player in local Chrome, including captions."""

import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from story import EDITS


def check(site, proof):
    handler = functools.partial(SimpleHTTPRequestHandler, directory=site)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), handler) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(
            channel="chrome", args=["--disable-background-networking"]
        )
        base = f"http://127.0.0.1:{server.server_port}"
        page = browser.new_page(viewport={"width": 1280, "height": 920})
        page.goto(base + "/film/")
        movies = page.locator("video")
        names = [*EDITS, "silent"]
        if (site / "media/now-hug-it.mp4").is_file():
            names.insert(1, "now-hug-it")
        assert movies.count() == len(names)
        page.screenshot(path=proof / "film.png")
        for movie, name in zip(movies.all(), names, strict=True):
            assert movie.evaluate(
                "v=>v.controls && v.paused && !v.autoplay && v.currentTime===0"
            )
            if name != "launch":
                movie.evaluate("v=>v.parentElement.open=true")
            movie.evaluate("""async v => {
              v.muted=true;
              v.textTracks[0].mode='showing';
              await v.play();
            }""")
            page.wait_for_function(
                """v=>v.currentTime>0 && v.textTracks[0].activeCues?.length>0""",
                arg=movie.element_handle(),
                timeout=15000,
            )
            assert movie.evaluate("v=>v.videoWidth===1920 && v.videoHeight===1080")
            duration = (
                56
                if name == "now-hug-it"
                else sum(x[0] for _, x in EDITS["launch" if name == "silent" else name])
            )
            assert movie.evaluate("v=>Math.round(v.duration)") == duration
            movie.evaluate("v=>v.pause()")
            print(name, "playing with captions", flush=True)
        page.set_viewport_size({"width": 320, "height": 720})
        for route in ("film", "change", "es/change", "evidence", "records"):
            page.goto(base + "/" + route + "/")
            expect(page.locator("h1")).to_be_visible()
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                route
            )
            page.screenshot(path=proof / (route.replace("/", "-") + "-small.png"))
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))

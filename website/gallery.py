"""Capture real applications and bundle their Python entry points for offline reading."""

import functools
import subprocess
import tempfile
import threading
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT.parent / "examples"


def capture(page, name, path, url):
    page.goto(url)
    page.screenshot(path=ROOT / "assets" / f"{name}.png")
    source = escape((EXAMPLES / name / path).read_text())
    (ROOT / "templates" / f"{name}.html").write_text(
        f"<pre><code>{source}</code></pre>\n"
    )


with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 800, "height": 540})
    for name, file, suffix in [
        ("blog", "blog.py", ""),
        ("field_notes", "app.py", "posts/tides/"),
    ]:
        destination = Path(temp) / name
        subprocess.run(
            ["hug", "build", EXAMPLES / name, "--static", "--output", destination],
            check=True,
        )
        handler = functools.partial(SimpleHTTPRequestHandler, directory=destination)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            capture(page, name, file, f"http://127.0.0.1:{server.server_port}/{suffix}")
            server.shutdown()
    with subprocess.Popen(
        ["hug", "serve", "timer.py"],
        cwd=EXAMPLES / "timer",
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            url = next(
                line.strip()
                for line in process.stdout
                if line.startswith("http://127.0.0.1:")
            )
            capture(page, "timer", "timer.py", url + "timer")
        finally:
            process.terminate()
    browser.close()

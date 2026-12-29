"""Run on a writable disposable copy of examples/unique, outside the checkout."""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import Request, urlopen

import pexpect
from playwright.sync_api import sync_playwright


@contextmanager
def serve(folder, port):
    url = f"http://127.0.0.1:{port}"
    args = (
        ["app.py"]
        if folder in ("ledger", "pulse")
        else [
            "-m",
            "http.server",
            str(port),
            "--bind",
            "127.0.0.1",
            "--directory",
            "site",
        ]
    )
    with subprocess.Popen([sys.executable, "-I", *args], cwd=folder) as proc:
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError(f"Could not run {folder}")
                try:
                    with urlopen(url, timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("No local response")
            yield url
        finally:
            if proc.poll() is None:
                proc.terminate()


def terminal(output):
    def queue(*args):
        return subprocess.run(
            [sys.executable, "-I", "app.py", "queue", *args],
            cwd="dispatch",
            capture_output=True,
            text=True,
            check=True,
        )

    assert len(json.loads(queue("list").stdout)) == 2
    first = queue("pack", "--limit", "1")
    assert "[1/1]" in first.stderr and json.loads(first.stdout) == ["P-76"]
    assert json.loads(queue("list").stdout) == ["P-82"]
    env = {**os.environ, "TERM": "xterm-256color"}
    session = pexpect.spawn(
        sys.executable, ["-I", "app.py"], cwd="orbit", env=env, timeout=5
    )
    with (output / "orbit.pty").open("wb") as log:
        session.logfile = log
        session.expect("1/3 complete")
        session.send(b"j q")
        session.expect(pexpect.EOF)
    session.close()
    assert session.exitstatus == 0
    assert json.loads(Path("orbit/missions.json").read_text())[1]["done"]


def workflows(page, output):
    with serve("ledger", 8731) as url:
        request = Request(
            url + "/api/record",
            json.dumps({"label": " Print ", "cents": 123}).encode(),
            {"Content-Type": "application/json"},
        )
        with urlopen(request) as response:
            assert json.load(response) == {"label": "Print", "cents": 123}
        page.goto(url)
        copies = page.get_by_role("slider", name="Copies")
        copies.wait_for()
        calls = []
        page.on(
            "request",
            lambda request: (
                calls.append(request.url) if "/api/" in request.url else None
            ),
        )
        margin = page.locator(".calculation dd").last
        assert margin.inner_text() == "720"
        copies.press("ArrowRight")
        assert margin.inner_text() == "738" and copies.evaluate(
            "e=>e===document.activeElement"
        )
        page.get_by_text("Reset inputs", exact=True).click()
        assert margin.inner_text() == "720" and not calls
        page.get_by_label("Description").fill("Print")
        amount = page.get_by_label("Amount (USD)")
        amount.fill("1000000.01")
        page.get_by_text("Record entry").click()
        page.locator('div[role="status"]').filter(
            has_text="Enter -1,000,000.00 to 1,000,000.00."
        ).wait_for()
        assert not calls and amount.evaluate("e=>e===document.activeElement")
        amount.fill("1.25")
        page.get_by_text("Record entry").click()
        page.get_by_text("Recorded", exact=True).wait_for()
        page.get_by_role("searchbox").fill("Print")
        assert page.locator(".register strong").inner_text() == "$1.25"
        page.get_by_role("searchbox").clear()
        page.get_by_label("Description").fill("Decline")
        amount.fill("0")
        page.get_by_text("Record entry").click()
        page.get_by_text("Entry rejected.", exact=False).wait_for()
        assert page.locator(".chart div").count() == 4
        page.screenshot(path=output / "ledger.png", full_page=True)
    with serve("pulse", 8732) as url:
        page.goto(url)
        page.locator(".feed i").nth(2).wait_for()
    page.get_by_text("Reconnecting…").wait_for()
    with serve("pulse", 8732):
        page.get_by_text("● Live").wait_for()
        page.screenshot(path=output / "pulse.png", full_page=True)
        pause = page.get_by_role("button", name="Pause", exact=True)
        pause.click()
        bars = page.locator(".feed i")
        prior = bars.count()
        page.wait_for_timeout(1300)
        assert bars.count() == prior
        sample_calls = []

        def respond(route):
            sample_calls.append(route.request.url)
            status, body = [
                (403, '{"message":"not public"}'),
                (307, "{}"),
                (429, "{}"),
                (200, '{"value":2,"other":"' + "x" * 16384 + '"}'),
                (200, '{"value":250,"cpus":4,"other":"not public"}'),
            ][min(4, len(sample_calls) - 1)]
            route.fulfill(
                status=status,
                body=body,
                content_type="application/json",
                headers={"Location": url + "/api/elsewhere"} if status == 307 else {},
            )

        page.route("**/api/*", respond)
        page.get_by_role("button", name="Resume").click()
        for i, text in enumerate(
            ("Access denied", "Check endpoint", "Rate limited", "Invalid sample"), 1
        ):
            page.get_by_text(text, exact=True).wait_for()
            assert "not public" not in page.locator("body").inner_text()
            assert sample_calls == [url + "/api/sample"] * i
            page.get_by_role("button", name="Try again").click()
        page.get_by_text("● Live").wait_for()
        assert "not public" not in page.locator("body").inner_text()
        assert "Scale 0–320" in page.locator(".feed small").inner_text()
        page.unroute("**/api/*", respond)
    with serve("ink", 8733) as url:
        page.goto(url)
        page.get_by_text("A pocket of weather", exact=True).first.click()
        assert page.locator("h2").inner_text() == "A pocket of weather"
        assert page.locator("meta[name=description]").get_attribute("content")
        page.screenshot(path=output / "ink.png", full_page=True)
    with serve("bloom", 8734) as url:
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(url)
        page.get_by_label("Next care date").fill("2028-04-11")
        page.get_by_label("Plant name").fill("Archive")
        page.get_by_label("Plant photograph").set_input_files("bloom/leaf.jpg")
        page.get_by_text("Add plant").click()
        page.get_by_text("Archive").wait_for()
        page.reload()
        page.get_by_text("Archive").wait_for()
        assert page.get_by_label("Next care date").first.input_value() == "2028-04-11"
        assert page.locator("img").first.evaluate("e=>e.naturalWidth>0")
        page.screenshot(path=output / "bloom.png", full_page=True)


if __name__ == "__main__":
    output = Path(sys.argv[1]).absolute()
    output.mkdir(parents=True, exist_ok=True)
    if not Path("orbit/missions.json").exists() or Path(".git").exists():
        sys.exit("Run in a disposable copy of examples/unique")
    terminal(output)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda err: print(err))
        workflows(page, output)
        browser.close()
    print("Six workflows passed")

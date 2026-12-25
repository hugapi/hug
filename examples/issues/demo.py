"""Open two isolated issue trackers with disposable local accounts."""

import argparse
import os
import re
import secrets
import subprocess
import sys
import sysconfig
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin

__all__ = []


@contextmanager
def _tracker(ada, lin):
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug.exe" if os.name == "nt" else "hug"
    )
    if not binary.is_file():
        raise SystemExit("Install the Hug wheel into this Python environment.")
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "address"
        with output.open("wb") as stream:
            child = subprocess.Popen(
                [binary, "dev", "tracker.py"],
                cwd=Path(__file__).resolve().parent,
                stdout=stream,
                stderr=subprocess.DEVNULL,
                env=dict(
                    os.environ,
                    HUG_PYTHON=sys.executable,
                    ISSUES_ADA_TOKEN=ada,
                    ISSUES_LIN_TOKEN=lin,
                ),
            )
        try:
            deadline = time.monotonic() + 15
            while child.poll() is None and time.monotonic() < deadline:
                line, end, _ = output.read_bytes().partition(b"\n")
                if end:
                    if re.fullmatch(
                        rb"http://127\.0\.0\.1:[0-9]{1,5}/", line.rstrip(b"\r")
                    ):
                        yield line.strip().decode()
                        return
                    break
                time.sleep(0.05)
            raise SystemExit(
                "Could not start the local tracker. Check that issues.py and tracker.py are beside demo.py."
            )
        finally:
            if child.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(child.pid)],
                        check=False,
                        capture_output=True,
                    )
                else:
                    child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def _open(browser, url, token):
    from playwright.sync_api import Error

    context = browser.new_context(service_workers="block")

    def authorize(route):
        try:
            forward(route)
        except Error:
            # A transport traceback can include the Authorization header.
            route.abort()

    def forward(route):
        if not route.request.url.startswith(url):
            return route.abort()
        auth = {"Authorization": f"Bearer {token}"}
        response = route.fetch(
            headers={**route.request.headers, **auth}, max_redirects=0
        )
        # Browser redirects bypass Playwright's route filter. Follow only
        # Hug's local confirmation GET, never forwarding a token elsewhere.
        if response.status == 303:
            location = urljoin(url, response.headers.get("location", ""))
            if not location.startswith(url):
                return route.abort()
            response = context.request.get(location, headers=auth, max_redirects=0)
        if 300 <= response.status < 400:
            return route.abort()
        route.fulfill(response=response)

    context.route("**/*", authorize)
    page = context.new_page()
    page.goto(url)
    page.get_by_role("textbox", name="Title").wait_for(timeout=5000)
    return page


def _check(ada, lin):
    ada.get_by_label("Title").fill("Review receipts")
    ada.get_by_role("button", name="Open issue").click()
    ada.get_by_role("cell", name="Review receipts").wait_for(timeout=5000)
    lin.reload()
    lin.get_by_text("No entries yet.").wait_for(timeout=5000)
    print("Ada saved one issue. Lin's list is empty.")


def _main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser", choices=["chromium", "firefox", "webkit"], default="chromium"
    )
    parser.add_argument(
        "--check", action="store_true", help="Verify isolation headlessly and exit."
    )
    args = parser.parse_args()
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise SystemExit(
            "Install Playwright with python -m pip install playwright."
        ) from None

    # The Playwright transport can log complete request headers in debug mode.
    for name in ("DEBUG", "PWDEBUG"):
        os.environ.pop(name, None)
    ada, lin = secrets.token_hex(32), secrets.token_hex(32)
    try:
        with sync_playwright() as playwright, _tracker(ada, lin) as url:
            engine = getattr(playwright, args.browser)
            try:
                launched = engine.launch(headless=args.check)
            except Error:
                raise SystemExit(
                    f"Could not start {args.browser}. Check your display and run "
                    f"python -m playwright install {args.browser}."
                ) from None
            with launched as browser:
                first = _open(browser, url, ada)
                second = _open(browser, url, lin)
                if args.check:
                    _check(first, second)
                else:
                    print(
                        "Ada and Lin have separate windows. Close Lin's window to stop."
                    )
                    second.wait_for_event("close", timeout=0)
    except KeyboardInterrupt:
        pass
    except Error:
        raise SystemExit(
            "Could not reach the local tracker. Check the example files and the installed Hug wheel."
        ) from None


if __name__ == "__main__":
    _main()

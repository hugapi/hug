"""Exercise built Flutter clients against synthetic replies, without a Hug server."""

import argparse
import json
import re
import select
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

BUILD = Path(__file__).resolve().parent / "build"
OPEN = {"action": "open"}
READ = {"action": "read", "id": "recent"}
MODEL = {
    "root": {
        "kind": "table",
        "id": "recent",
        "title": "Recent quotes",
        "columns": ["Cost"],
    }
}
ROWS = {"rows": [["12.50"]]}


def desktop(binary):
    # Run on an isolated display. A read proves the app built its first table.
    with subprocess.Popen(
        [binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as app:
        try:
            for expected, reply in ((OPEN, MODEL), (READ, ROWS)):
                if not select.select([app.stdout], [], [], 15)[0]:
                    raise TimeoutError("Flutter did not request the fixture")
                line = app.stdout.readline()
                if not line.startswith("hug:1 ") or json.loads(line[6:]) != expected:
                    raise RuntimeError("Unexpected Flutter request")
                print(json.dumps(reply), file=app.stdin, flush=True)
        finally:
            app.kill()


def web():
    from playwright.sync_api import expect, sync_playwright

    root = (BUILD / "web").resolve()
    origin = "http://127.0.0.1:8765"
    requests = []
    unexpected = []

    def reply(route):
        request = route.request
        path = urlsplit(request.url).path
        asset = (root / (path[1:] or "index.html")).resolve()
        if request.url.startswith(origin + "/"):
            if path == "/session" and request.method == "POST":
                requests.append(request.post_data_json)
                if request.headers.get("x-hug-session") == "fixture":
                    route.fulfill(json=MODEL if requests == [OPEN] else ROWS)
                    return
            elif (
                request.method == "GET"
                and asset.is_relative_to(root)
                and asset.is_file()
            ):
                route.fulfill(path=asset)
                return
        unexpected.append(path)
        route.abort()

    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(service_workers="block")
        page.route("**/*", reply)
        page.goto(origin + "/#fixture")
        expect(
            page.get_by_role("group", name=re.compile(r"Recent quotes\s+Cost\s+12\.50"))
        ).to_be_attached()
        browser.close()
    if requests != [OPEN, READ] or unexpected:
        raise RuntimeError(f"Unexpected requests at {unexpected} or wrong action order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--linux", type=Path, metavar="BINARY")
    mode.add_argument("--web", action="store_true")
    args = parser.parse_args()
    if args.web:
        web()
    else:
        desktop(args.linux.resolve())
    print("Flutter opened the fixture and requested the table once.")

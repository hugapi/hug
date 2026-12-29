"""Exercise Pocket across a mixed web release, full upgrade and rollback."""

import argparse
import json
import shutil
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from hug.surface.web import build


class Host(SimpleHTTPRequestHandler):
    def __init__(self, request, client_address, server):
        super().__init__(request, client_address, server, directory=server.directory)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def release(root, source, version):
    project = root / f"source-{version}"
    shutil.copytree(source, project)
    path = project / "surface.json"
    document = json.loads(path.read_text())
    document["root"]["children"][0]["value"] = f"Pocket {version}"
    path.write_text(json.dumps(document))
    directory = root / version
    directory.mkdir()
    (directory / "outside.html").write_text("<title>Outside the app</title>")
    build(project, directory / "pocket")
    return directory


def exercise(browser, server, root, output, first, second, mixed):
    origin = f"http://127.0.0.1:{server.server_port}"
    app = origin + "/pocket/"
    profile = root / "profile"
    options = {"viewport": {"width": 390, "height": 844}, "reduced_motion": "reduce"}
    context = browser.launch_persistent_context(profile, **options)
    page = context.pages[0]
    page.set_default_timeout(8000)
    note = page.get_by_role("textbox", name="Note", exact=True)

    def edit(body):
        note.fill(body)
        page.get_by_text("Saved on this device", exact=True).wait_for()

    def open_app(version):
        page.goto(app)
        expect(page.locator("h1")).to_have_text(f"Pocket {version}")
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        page.evaluate("navigator.serviceWorker.ready")

    def update(directory):
        server.directory = directory
        return page.evaluate("""async () => {
          const reg = await navigator.serviceWorker.ready;
          const state = new Promise(resolve => {
            reg.addEventListener('updatefound', () => {
              const worker = reg.installing;
              const check = () => {
                if (['installed','redundant'].includes(worker.state)) resolve(worker.state);
              };
              worker.addEventListener('statechange',check);
              check();
            }, {once:true});
          });
          await reg.update();
          return Promise.race([state,new Promise(resolve=>setTimeout(()=>resolve('timeout'),10000))]);
        }""")

    def activate():
        # Let the old app close normally. Never force a reload during typing.
        page.goto(origin + "/outside.html")
        page.wait_for_function("""async () => {
          const reg = await navigator.serviceWorker.getRegistration('/pocket/');
          return reg && !reg.waiting && reg.active?.state === 'activated';
        }""")

    open_app("A")
    # A real nested registration shares our cache prefix, but owns its assets.
    neighbor = context.new_page()
    neighbor.goto(app + "surface/")
    expect(neighbor.locator("h1")).to_have_text("Pocket Neighbor")
    neighbor.wait_for_function(
        "navigator.serviceWorker.controller?.scriptURL.endsWith('/surface/offline.js')"
    )
    neighbor.close()
    edit("Before update")
    state = update(mixed)
    print("Mixed release", state, flush=True)
    assert state == "redundant"
    expect(note).to_have_value("Before update")
    context.set_offline(True)
    open_app("A")
    expect(note).to_have_value("Before update")
    edit("Edited offline")
    page.screenshot(path=output / "retained.png", full_page=True)
    context.set_offline(False)
    assert update(second) == "installed"
    edit("While waiting")
    # The browser compares this worker to waiting B. An attempted reinstall
    # of A must not drop A's still-active cache when the assets are mixed.
    reverting = root / "reverting"
    shutil.copytree(first, reverting)
    shutil.copyfile(second / "pocket/surface.json", reverting / "pocket/surface.json")
    state = update(reverting)
    print("Mixed rollback while B waits", state, flush=True)
    assert state == "redundant"
    assert page.evaluate("navigator.serviceWorker.ready.then(reg => !!reg.waiting)")
    context.set_offline(True)
    open_app("A")
    expect(note).to_have_value("While waiting")
    page.screenshot(path=output / "waiting.png", full_page=True)
    context.set_offline(False)
    server.directory = second
    activate()
    open_app("B")
    expect(note).to_have_value("While waiting")
    edit("Preserved across rollback")
    page.screenshot(path=output / "upgraded.png", full_page=True)
    assert update(first) == "installed"
    activate()
    open_app("A")
    expect(note).to_have_value("Preserved across rollback")
    remaining = page.evaluate("caches.keys()")
    assert any(key.startswith(app + "surface/surface/") for key in remaining), remaining
    assert len(remaining) == 2, remaining
    context.close()
    server.shutdown()
    server.server_close()
    context = browser.launch_persistent_context(profile, offline=True, **options)
    page = context.pages[0]
    open_app("A")
    expect(page.get_by_role("textbox", name="Note", exact=True)).to_have_value(
        "Preserved across rollback"
    )
    page.screenshot(path=output / "rollback.png", full_page=True)
    page.goto(app + "surface/")
    expect(page.locator("h1")).to_have_text("Pocket Neighbor")
    context.close()
    print(browser.name, "verified upgrade, rollback and offline restart passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--browser", choices=("chromium", "firefox"), default="chromium"
    )
    args = parser.parse_args()
    args.output.mkdir()
    with tempfile.TemporaryDirectory() as work, sync_playwright() as p:
        root = Path(work)
        first = release(root, args.source, "A")
        second = release(root, args.source, "B")
        neighbor = release(root, args.source, "Neighbor")
        for directory in (first, second):
            shutil.copytree(neighbor / "pocket", directory / "pocket/surface")
        mixed = root / "mixed"
        shutil.copytree(second, mixed)
        shutil.copyfile(first / "pocket/surface.json", mixed / "pocket/surface.json")
        with ThreadingHTTPServer(("127.0.0.1", 0), Host) as server:
            server.directory = first
            Thread(target=server.serve_forever, daemon=True).start()
            exercise(
                getattr(p, args.browser),
                server,
                root,
                args.output,
                first,
                second,
                mixed,
            )


if __name__ == "__main__":
    main()

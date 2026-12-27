"""Check deliberate Run from a manual list reader in installed Flutter web."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_focus import review, stop, verify
from rehearse_visual import MODULE, canvas, click, exchange, fixture, safe


def prepare(root):
    # Keep the passive activities() reader and its visible writer. Replace
    # the third tool with a zero-input list reader with observable effects.
    prefix, marker, _ = fixture(root).partition(b"def export_activity(")
    assert marker
    code = (
        prefix
        + b"""def export_activity() -> list[Activity]:
    with _Path("exports").open("a") as log:
        print("export", file=log)
    return [Activity("Workshop roster", "Robin")]
"""
    )
    (root / MODULE).write_bytes(code)
    return code


def run_app(browser, root, active, focus):
    url = active["url"]
    origin = urlsplit(url)
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    requests = []
    app = browser.new_page()
    try:
        app.route(
            "**/*",
            lambda route: (
                route.continue_()
                if urlsplit(route.request.url).netloc == origin.netloc
                else route.abort()
            ),
        )
        app.on(
            "request",
            lambda req: (
                requests.append(req.post_data_json["action"])
                if req.method == "POST"
                else None
            ),
        )
        app.goto(url)
        submit = button(app, "Export Activity")
        expect(submit).to_be_enabled(timeout=10000)
        expect(button(app, "Refresh")).to_be_enabled()
        expect(
            app.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        verify(app, focus)
        assert "Workshop roster" not in safe(app)
        assert requests == ["open", "read"], requests
        assert not (root / "exports").exists()
        with exchange(app, "action", "submit"):
            submit.click()
        expect(app.get_by_role("row", name="Title, Workshop roster")).to_be_attached()
        assert "Robin" in safe(app)
        assert requests == ["open", "read", "submit"], requests
    finally:
        app.close()


def trial(browser, root, launcher, kind):
    original = prepare(root)
    focus = {"kind": kind, "name": "export_activity"}
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        canvas(page)
        click(page, "Activities Result")
        expect(button(page, "Run from result activities")).to_be_enabled()
        expect(button(page, "Run from action activities")).to_have_count(0)
        click(page, "Export Activity Result")
        expect(button(page, "Run from result export_activity")).to_be_enabled()
        approval = review(page, focus)
        assert not (root / "imported").exists()
        assert not (root / "exports").exists()
        with exchange(page, "op", "adaptive_run") as event:
            click(page, "Trust and run")
        sent = event.value.request.post_data_json
        assert sent["trust"] is True and sent["approval"] == approval
        active = event.value.json()["result"]
        assert active["running"] and active["kind"] == "flutter_web"
        run_app(browser, root, active, focus)
        stop(page, active, dirty=False)
    assert (root / "imported").exists()
    assert (root / "exports").read_text().splitlines() == ["export"]
    assert not (root / "calls").exists()
    assert (root / MODULE).read_bytes() == original


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for kind in ("action", "tool"):
                with tempfile.TemporaryDirectory() as directory:
                    trial(browser, Path(directory), Path(sys.argv[1]).resolve(), kind)
        finally:
            browser.close()
    print("Verified inert action and tool focus, then one deliberate export per app.")

"""Check managed focus on one of two groups with identical child headings."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, visit
from rehearse_focus import prepare, review, stop
from rehearse_visual import MODULE, canvas, click, exchange


def verify(browser, url, name, root):
    app = browser.new_page()
    try:
        origin = urlsplit(url)
        assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
        app.route(
            "**/*",
            lambda r: (
                r.continue_()
                if urlsplit(r.request.url).netloc == origin.netloc
                else r.abort()
            ),
        )
        actions = []
        app.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        app.goto(url)
        expect(
            app.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached(timeout=10000)
        if name is None:
            for title in ("Create Activity", "Export Activity", "Refresh"):
                expect(button(app, title)).to_be_enabled()
            for label in ("Shelves", "Returns"):
                expect(
                    app.get_by_role("heading", name=label, exact=True)
                ).to_have_count(2)
        else:
            group = app.get_by_role("group", name=name, exact=True)
            expect(group).to_be_focused()
            expect(group.get_by_role("button")).to_have_count(0)
            expect(group.get_by_role("heading")).to_have_count(2)
            for label in ("Shelves", "Returns"):
                entries = app.get_by_role("heading", name=label, exact=True)
                expect(entries).to_have_count(2)
                assert entries.nth(int(name == "Annex")).evaluate(
                    "el=>document.activeElement.contains(el)"
                )
        author = app.get_by_role(
            "textbox", name="Activity · Author (required)", exact=True
        )
        author.click()
        app.keyboard.type("Morgan")
        for width in (390, 1100):
            app.set_viewport_size({"width": width, "height": 980})
            app.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            expect(author).to_be_focused()
            expect(author).to_have_value("Morgan")
        assert actions == ["open", "read"]
        assert not (root / "submitted").exists()
    finally:
        app.close()


def check(browser, launcher, root):
    prepare(root)
    layout = root / "hug.layout.toml"
    source = (HERE / "fixtures" / "linked_style.toml").read_bytes()
    layout.write_bytes(source)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        canvas(page)
        for name in ("Annex", "Main", None):
            if name is None:
                # Run app must ignore the selection left by Run from.
                click(page, "Run app")
                with exchange(page, "op", "adaptive_run_review") as reviewed:
                    click(page, "Browser")
                details = reviewed.value.json()["result"]
                assert details["file"] == MODULE and not details.get("focus")
                approval = details["approval"]
            else:
                button(page, "Select " + name).first.dispatch_event("click")
                focus = {"kind": "block", "name": name.lower()}
                approval = review(page, focus)
            if name == "Annex":
                changed = source.replace(b'label="Annex"', b'label="Gallery"')
                assert changed != source
                layout.write_bytes(changed)
                with exchange(page, "op", "adaptive_run") as stale:
                    click(page, "Trust and run")
                assert stale.value.status == 409 and not stale.value.json()["ok"]
                assert not (root / "imported").exists()
                assert layout.read_bytes() == changed
                layout.write_bytes(source)
                click(page, "Close")
                approval = review(page, focus)
            with exchange(page, "op", "adaptive_run") as launch:
                click(page, "Trust and run")
            assert launch.value.request.post_data_json["approval"] == approval
            active = launch.value.json()["result"]
            try:
                verify(browser, active["url"], name, root)
                assert layout.read_bytes() == source
            finally:
                stop(page, active, dirty=False)


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        check(browser, Path(sys.argv[1]).resolve(), Path(folder))

    print("Verified both group placements, stale refusal and focus after resize.")

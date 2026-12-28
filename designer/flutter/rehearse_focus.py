"""Review, explicitly start, verify and stop managed Flutter web apps."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_reuse import save
from rehearse_visual import MODULE, canvas, click, exchange, fixture, safe

HEADING = "Directions to the workshop"
RESULT = "Exported title"
HINT = "In uppercase letters"


def prepare(root):
    # Keep the passive reader intact. Even a rejected attempt at either
    # action must be observable independently of the browser traffic.
    code = fixture(root).decode()
    for line in (
        "def create_activity(activity: Activity):",
        "def export_activity(title: str) -> str:",
    ):
        assert code.count(line) == 1
        code = code.replace(line, line + '\n    _Path("submitted").touch()')
    (root / MODULE).write_text(code, encoding="utf-8")
    settings = f'[export_activity]\nresult_label = "{RESULT}"\nresult_hint = "{HINT}"\n'
    (root / "activities.hug.toml").write_text(settings, encoding="utf-8")
    return code, settings


def review(page, focus):
    suffix = "." + focus["field"] if "field" in focus else ""
    click(page, f"Run from {focus['kind']} {focus['name']}{suffix}")
    with exchange(page, "op", "adaptive_run_review") as event:
        click(page, "Browser")
    requested = event.value.request.post_data_json
    actual = event.value.json()["result"]
    assert requested["focus"] == actual["focus"] == focus
    assert actual["visual_revision"] == requested["visual_revision"]
    assert actual["file"] == MODULE and actual["kind"] == "flutter_web"
    assert set(actual["functions"]) == {
        "create_activity",
        "activities",
        "export_activity",
    }
    expect(button(page, "Trust and run")).to_be_enabled()
    return actual["approval"]


def verify(app, focus):
    kind = focus["kind"]
    active = app.locator(":focus")
    if kind == "field":
        expect(
            app.get_by_role("textbox", name="Activity · Author (required)", exact=True)
        ).to_be_focused()
    elif kind == "action":
        expect(button(app, "Export Activity")).to_be_focused()
    elif kind == "tool":
        expect(button(active, "Export Activity")).to_be_attached()
    elif kind == "block":
        # A banner for the enclosing card is a different destination.
        heading = app.get_by_role("heading", name=HEADING, exact=True, level=1)
        expect(heading).to_be_focused()
        author = app.get_by_role(
            "textbox", name="Activity · Author (required)", exact=True
        )
        author.click()
        app.keyboard.type("Fictional author")
        for width in (390, 1280):
            app.set_viewport_size({"width": width, "height": 980})
            app.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            expect(author).to_be_focused()
            expect(author).to_have_value("Fictional author")
            expect(heading).not_to_be_focused()
    elif focus["name"] == "activities":
        expect(button(active, "Refresh")).to_be_attached()
    else:
        result = app.get_by_role(
            "heading", name=f"{RESULT} Submit to see a result.", exact=True
        )
        expect(result).to_be_focused()
        # A merged accessibility target can include the entire form, putting
        # the center of the focused result directly over the submit button.
        expect(result.get_by_role("textbox")).to_have_count(0)
        expect(result.get_by_role("button")).to_have_count(0)
        heading = result.bounding_box()
        submit = button(app, "Export Activity").bounding_box()
        assert heading["y"] >= submit["y"] + submit["height"], (heading, submit)


def running(browser, active, focus):
    address = active["url"]
    origin = urlsplit(address)
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    requests = []
    app = browser.new_page()
    try:
        app.route(
            "**/*",
            lambda r: (
                r.continue_()
                if urlsplit(r.request.url).netloc == origin.netloc
                else r.abort()
            ),
        )
        app.on(
            "request",
            lambda r: (
                requests.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        app.goto(address)
        expect(button(app, "Export Activity")).to_be_enabled(timeout=10000)
        expect(
            app.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        verify(app, focus)
        safe(app)
        assert requests == ["open", "read"]
    finally:
        app.close()


def stop(page, active, *, dirty):
    # Closing the app's browser tab is not a request to end the Python worker.
    click(page, "Close")
    expect(button(page, "Running app")).to_have_count(1)
    expect(button(page, "Run app")).to_have_count(0)
    if dirty:
        # The contextual action is now gone. Stop through the primary control
        # after changing selection and starting a draft in the same canvas.
        click(page, "Activities Result")
        expect(page.get_by_role("checkbox", name="Shared", exact=True)).to_be_checked()
        expect(button(page, "Move up")).to_be_enabled()
        click(page, "Move up")
        expect(button(page, "Review changes")).to_be_enabled()
        expect(button(page, "Running app")).to_be_enabled()
    with exchange(page, "op", "runstatus") as checked:
        click(page, "Running app")
    assert checked.value.json()["result"]["id"] == active["id"]
    with exchange(page, "op", "stop") as stopped:
        click(page, "Stop app")
    assert stopped.value.request.post_data_json == {"op": "stop", "id": active["id"]}
    assert stopped.value.json()["result"] == {"running": False}
    if dirty:
        expect(
            page.get_by_text("Review and save your changes", exact=False)
        ).to_be_attached()
        expect(button(page, "Browser")).to_have_count(0)
    else:
        expect(button(page, "Browser")).to_be_enabled()
    click(page, "Close")
    expect(button(page, "Running app")).to_have_count(0)
    expect(button(page, "Run app")).to_be_enabled()
    if dirty:
        click(page, "Undo")
        expect(button(page, "Review changes")).to_be_disabled()


def managed(browser, root, start):
    original, settings = prepare(root)
    imported = root / "imported"
    layout = root / "hug.layout.toml"
    with visit(
        browser, root, [start, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        canvas(page)
        click(page, "Insert content")
        click(page, "Card")
        enter(page, "Label (optional)", "Workshop")
        click(page, "Add inside Workshop")
        page.get_by_role("menuitem", name="Heading", exact=True).dispatch_event("click")
        enter(page, "Heading text", HEADING)
        (card,) = save(page, layout)
        (child,) = card["children"]
        assert child["text"] == HEADING and child["kind"] == "heading"
        saved = layout.read_bytes()
        outputs = button(page, "Select Export Activity result")
        expect(outputs).to_have_count(2)
        for output in outputs.all():
            assert RESULT in output.aria_snapshot() and HINT in output.aria_snapshot()
        assert not imported.exists()

        cases = [
            (
                "Select Field activity.author",
                {
                    "kind": "field",
                    "name": "create_activity",
                    "field": "activity.author",
                },
            ),
            ("Export Activity Form", {"kind": "tool", "name": "export_activity"}),
            ("Export Activity Form", {"kind": "action", "name": "export_activity"}),
            ("Activities Result", {"kind": "result", "name": "activities"}),
            (HEADING + " heading", {"kind": "block", "name": child["id"]}),
            (
                "Select Export Activity result",
                {"kind": "result", "name": "export_activity"},
            ),
        ]
        for label, focus in cases:
            button(page, label).first.dispatch_event("click")
            previous = imported.stat().st_mtime_ns if imported.exists() else None
            if focus["kind"] == "field":
                review(page, focus)
                click(page, "Cancel")
            approval = review(page, focus)
            assert (
                imported.stat().st_mtime_ns if imported.exists() else None
            ) == previous
            with exchange(page, "op", "adaptive_run") as event:
                click(page, "Trust and run")
            sent = event.value.request.post_data_json
            assert (
                "focus" not in sent
                and sent["trust"] is True
                and sent["approval"] == approval
            )
            active = event.value.json()["result"]
            assert active["running"] and active["kind"] == "flutter_web"
            running(browser, active, focus)
            assert imported.stat().st_mtime_ns != previous
            assert not (root / "submitted").exists() and not (root / "calls").exists()
            stop(page, active, dirty=focus["kind"] == "action")
        assert (root / MODULE).read_text() == original
        assert (root / "activities.hug.toml").read_text() == settings
        assert layout.read_bytes() == saved

        # The companion's descriptive label does not create a result when the
        # return annotation disappears. Refresh must retire this selection.
        marker = imported.stat().st_mtime_ns
        review(page, {"kind": "result", "name": "export_activity"})
        (root / MODULE).write_text(original.replace(" -> str:", ":"), encoding="utf-8")
        with exchange(page, "op", "adaptive_run") as stale:
            click(page, "Trust and run")
        assert stale.value.status == 409 and stale.value.json()["ok"] is False
        expect(button(page, "Trust and run")).to_have_count(0)
        with exchange(page, "op", "runstatus") as checked:
            click(page, "Check status")
        assert checked.value.json()["result"] == {"running": False}
        click(page, "Close")
        with exchange(page, "op", "rescan"):
            click(page, "Refresh from disk")
        expect(outputs).to_have_count(0)
        expect(button(page, "Run from result export_activity")).to_have_count(0)
        assert "@result" not in safe(page)
        assert imported.stat().st_mtime_ns == marker
        assert not (root / "submitted").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            managed(browser, Path(directory), Path(sys.argv[1]).resolve())
        finally:
            browser.close()
    print(
        "Verified cancellation, tool, action, field, table, scalar result and nested heading. "
        "No submissions on launch, stale result cleared and explicit stop worked from a dirty canvas."
    )

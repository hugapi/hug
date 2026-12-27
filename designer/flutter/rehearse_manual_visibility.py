"""Exercise manual form visibility through installed studio and app-only launchers.

Everything runs in a disposable directory. A held browser response makes the
resize race reproducible without waiting for a real service or delaying Python.
"""

import argparse
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_focus import review, stop
from rehearse_reuse import save
from rehearse_visibility import RESET, narrow, protected, visibility
from rehearse_visual import EXPORT, MODULE, canvas, click, exchange, fixture, safe

FORM = "Export Activity"
FIELD = "Phrase (required)"
DRAFT = "Make cards"
FINISHED = "Hide form and keep draft"


def project(root):
    code = fixture(root).decode()
    assert code.count("return title.upper()") == 1
    code = code.replace("export_activity(title:", "export_activity(phrase:")
    code = code.replace(
        "return title.upper()",
        """with _Path("exports").open("a") as log:
        log.write("sent\\n")
    return phrase.upper()""",
    )
    (root / MODULE).write_text(code, encoding="utf-8")
    return code.encode()


def previews(page, count):
    expect(button(page, "Select " + FORM)).to_have_count(count)
    fields = page.get_by_role("textbox", name=FIELD, exact=True)
    expect(fields).to_have_count(count)
    for index in range(count):
        expect(fields.nth(index)).to_be_disabled()
    expect(button(page, "Select Create Activity")).to_have_count(2)
    expect(button(page, "Select Activities result")).to_have_count(2)


def design(page, layout):
    canvas(page)
    previews(page, 2)
    # Changing the visibility of the linked writer could strand a reader.
    click(page, "Create Activity Form")
    protected(page, "tool")
    click(page, FORM + " Form")
    # Both layers expose the same Style and Target filters controls. Wait for
    # the previous writer's expanded inspector to leave the semantics tree.
    expect(button(page, "Style target Narrow")).to_have_count(0)
    narrow(page, "tool")
    expect(visibility(page)).to_be_checked()
    assert "Access stays the same" in safe(page)
    visibility(page).dispatch_event("click")
    expect(visibility(page, hidden=True)).not_to_be_checked()
    previews(page, 1)
    click(page, "Undo")
    previews(page, 2)
    click(page, "Redo")
    previews(page, 1)
    with exchange(page, "op", "adaptive_layout") as reviewed:
        click(page, "Review changes")
    change = reviewed.value.json()["result"]
    assert "visible = false" in change["diff"] and EXPORT in change["diff"]
    expect(button(page, "Save changes")).to_be_enabled()
    click(page, "Cancel")
    expect(button(page, "Review changes")).to_be_enabled()
    assert not layout.exists()
    blocks = save(page, layout)
    (custom,) = [block for block in blocks if "variants" in block]
    assert custom["target"] == EXPORT
    assert custom["variants"] == {"narrow": {"visible": False}}
    return layout.read_bytes()


def reset(page, layout):
    canvas(page)
    previews(page, 1)
    click(page, FORM + " Form")
    narrow(page, "tool")
    expect(visibility(page, hidden=True)).not_to_be_checked()
    click(page, RESET)
    previews(page, 2)
    expect(visibility(page)).to_be_checked()
    assert all("variants" not in item for item in save(page, layout))


def resize(page, width):
    page.set_viewport_size({"width": width, "height": 1500})
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
    )


def submit(page, root):
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    requests = []
    held = []

    def hold_reply(route):
        # Only this launcher's loopback submit may bypass visit's origin guard.
        request = route.request
        if request.method != "POST" or request.post_data_json.get("action") != "submit":
            route.fallback()
            return
        held.append((route, route.fetch(max_redirects=0)))

    page.on(
        "request",
        lambda r: (
            requests.append(r.post_data_json["action"]) if r.method == "POST" else None
        ),
    )
    page.route(urljoin(page.url, "/session"), hold_reply)
    phrase = page.get_by_role("textbox", name=FIELD, exact=True)
    resize(page, 1100)
    enter(page, "Author (required)", "Ari")
    enter(page, FIELD, DRAFT)
    resize(page, 599)
    expect(phrase).to_have_count(0)
    expect(button(page, FORM)).to_have_count(0)
    author = page.get_by_role("textbox", name="Author (required)")
    author.click()
    expect(author).to_have_value("Ari")
    resize(page, 600)
    phrase.click()
    expect(phrase).to_have_value(DRAFT)
    assert requests == [] and not (root / "exports").exists()
    button(page, FORM).click()
    expect(button(page, "Submitting…")).to_be_disabled()
    resize(page, 390)
    expect(button(page, "Submitting…")).to_be_disabled()
    expect(button(page, FINISHED)).to_have_count(0)
    assert requests == ["submit"]
    ((route, reply),) = held
    assert route.request.post_data_json["values"] == {"phrase": DRAFT}
    assert route.request.post_data_json["id"] == "export_activity"
    assert reply.ok and (root / "exports").read_text() == "sent\n"
    route.fulfill(response=reply)
    result = page.locator("flt-semantics").get_by_text(DRAFT.upper(), exact=True)
    expect(result).to_be_attached()
    button(page, FINISHED).click()
    expect(phrase).to_have_count(0)
    expect(result).to_have_count(0)
    resize(page, 1040)
    expect(result).to_be_attached()
    # Click the restored input at the center of its accessible rectangle.
    # A merged result once made this point land on Submit instead.
    field = phrase.bounding_box()
    submit = button(page, FORM).bounding_box()
    assert field["y"] + field["height"] <= submit["y"], (field, submit)
    page.mouse.click(field["x"] + field["width"] / 2, field["y"] + field["height"] / 2)
    expect(phrase).to_be_focused()
    expect(phrase).to_have_value(DRAFT)
    expect(result).to_be_attached()
    assert requests == ["submit"] and (root / "exports").read_text() == "sent\n"
    assert not (root / "calls").exists()


def focused(browser, root, studio):
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        canvas(page)
        click(page, FORM + " Form")
        focus = {"kind": "action", "name": "export_activity"}
        approval = review(page, focus)
        assert not (root / "imported").exists()
        with exchange(page, "op", "adaptive_run") as event:
            click(page, "Trust and run")
        assert event.value.request.post_data_json["approval"] == approval
        active = event.value.json()["result"]
        app = browser.new_page(viewport={"width": 390, "height": 920})
        effects = []
        app.on(
            "request",
            lambda r: (
                effects.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        try:
            app.goto(active["url"])
            notice = app.locator("flt-semantics").get_by_text(
                "The requested item is hidden in this layout.", exact=True
            )
            expect(notice).to_be_attached(timeout=10000)
            expect(button(app, FORM)).to_have_count(0)
            expect(
                app.get_by_role("group", name="Activities No entries yet.")
            ).to_be_attached()
            resize(app, 1200)
            expect(notice).to_have_count(0)
            enter(app, FIELD, DRAFT)
            resize(app, 390)
            expect(notice).to_be_attached()
            resize(app, 1200)
            app.get_by_role("textbox", name=FIELD).click()
            expect(app.get_by_role("textbox", name=FIELD)).to_have_value(DRAFT)
            assert effects == ["open", "read"]
        finally:
            app.close()
            stop(page, active, dirty=False)
        assert not (root / "exports").exists()


def trial(browser, root, studio, app):
    source = project(root)
    layout = root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open"]
    run = [app, "hug", "web", "--no-open", MODULE]
    with visit(browser, root, [*command, "."]) as page:
        saved = design(page, layout)
    assert set(root.iterdir()) == {root / MODULE, layout}
    focused(browser, root, studio)
    with visit(browser, root, run) as page:
        submit(page, root)
    assert layout.read_bytes() == saved
    stamp = (root / "imported").stat().st_mtime_ns
    with visit(browser, root, [*command, MODULE]) as page:
        reset(page, layout)
    assert (root / "imported").stat().st_mtime_ns == stamp
    after = layout.read_bytes()
    assert b"variants" not in after
    with visit(browser, root, run) as page:
        resize(page, 390)
        expect(button(page, FORM)).to_be_enabled()
        expect(button(page, FINISHED)).to_have_count(0)
    assert layout.read_bytes() == after and (root / MODULE).read_bytes() == source
    assert (root / "exports").read_text() == "sent\n"
    assert not (root / "calls").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(directory),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified manual form visibility, draft retention, reviewed pending result, one submission and reset."
    )

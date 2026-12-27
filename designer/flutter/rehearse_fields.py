"""Review a record input, undo and redo its companion edit, then use the app.

Pass two private launcher wrappers as in rehearse_visual.py. All edits,
including one deliberate external change, stay in the disposable project.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, canvas, click, exchange, fixture, pick, safe

FIELD = "activity.title"
LABEL = "Job name"
HINT = "Use the work order"
SAVED = {"fields": {FIELD: {"label": LABEL, "hint": HINT, "rows": 3}}}
OTHER = b'# Keep the export button\n[export_activity]\nbutton = "Export report"\n'
SETTINGS = "activities.hug.toml"


def selected(page, caption):
    expect(
        button(page, "Run from field create_activity.activity.title")
    ).to_be_attached()
    expect(
        page.get_by_role("textbox", name=caption + " (required)", exact=True)
    ).to_have_count(2)


def review(page, expected):
    with exchange(page, "op", "review") as before:
        click(page, "Review field change")
    change = before.value.request.post_data_json
    reply = before.value.json()["result"]
    assert set(change) == {"op", "target", "revision", "overrides"}
    assert change["overrides"] == expected
    expect(button(page, "Save field change")).to_be_enabled()
    shown = safe(page)
    assert SETTINGS in shown and LABEL in shown and HINT in shown
    assert FIELD in reply["diff"] and "export_activity" not in reply["diff"]
    return {**change, "op": "save", "digest": reply["digest"]}


def save(page, payload, again):
    with exchange(page, "op", "rescan"), exchange(page, "op", "save") as after:
        click(page, "Save field change")
    assert after.value.request.post_data_json == payload
    assert after.value.json()["result"]["overrides"] == payload["overrides"]
    expect(button(page, again)).to_be_enabled()


def edit(page, root):
    settings = root / SETTINGS
    canvas(page)
    button(page, "Select Field " + FIELD).first.dispatch_event("click")
    selected(page, "Activity · Title")
    with exchange(page, "op", "open") as opened:
        click(page, "Edit field")
    actual = opened.value.json()["result"]
    assert actual["name"] == "create_activity" and actual["overrides"] == {}
    expect(button(page, "Run from field create_activity.activity.title")).to_have_count(
        0
    )
    enter(page, "Field label", LABEL)
    enter(page, "Field hint", HINT)
    pick(page, "Text rows", "3")
    expect(button(page, "Text rows 3")).to_be_attached()
    expect(page.get_by_role("textbox", name=LABEL + " (required)")).to_have_count(2)
    payload = review(page, SAVED)
    assert payload["target"] == opened.value.request.post_data_json["target"]
    assert payload["revision"] == actual["revision"]
    click(page, "Cancel")
    # Flutter attaches the current text to the browser input on focus.
    label = page.get_by_role("textbox", name="Field label")
    label.click()
    expect(label).to_be_focused()
    expect(label).to_have_value(LABEL)
    assert settings.read_bytes() == OTHER
    save(page, review(page, SAVED), "Undo field change")
    selected(page, LABEL)
    content = tomllib.loads(settings.read_text(encoding="utf-8"))
    assert content == {**tomllib.loads(OTHER.decode()), "create_activity": SAVED}
    assert settings.read_bytes().startswith(OTHER)
    with exchange(page, "op", "open"):
        click(page, "Undo field change")
    inverse = review(page, {})
    assert inverse["revision"] != payload["revision"]
    assert settings.read_bytes().startswith(OTHER)
    save(page, inverse, "Redo field change")
    selected(page, "Activity · Title")
    assert settings.read_bytes() == OTHER
    click(page, "Redo field change")
    save(page, review(page, SAVED), "Undo field change")
    selected(page, LABEL)
    assert tomllib.loads(settings.read_text(encoding="utf-8")) == content
    click(page, "Undo field change")
    inverse = review(page, {})
    external = b"# Different editor\n" + settings.read_bytes()
    settings.write_bytes(external)
    with exchange(page, "op", "save") as refused:
        click(page, "Save field change")
    assert refused.value.request.post_data_json == inverse
    assert refused.value.status == 409
    error = refused.value.json()
    assert error["ok"] is False and "changed" in error["error"]
    expect(
        page.locator("flt-semantics").get_by_text(error["error"], exact=True)
    ).to_be_attached()
    expect(button(page, "Review field change")).to_be_enabled()
    assert settings.read_bytes() == external
    return external


def submit(page, root):
    submit = button(page, "Create Activity")
    expect(submit).to_be_enabled()
    assert HINT in safe(page)
    expect(button(page, "Export report")).to_be_enabled()
    calls = root / "calls"
    assert (root / "imported").exists() and not calls.exists()
    enter(page, LABEL + " (required)", "Repair gate")
    enter(page, "Author (required)", "Maya")
    with exchange(page, "action", "read") as read:
        submit.click()
    rows = read.value.json()["rows"]
    assert len(rows) == 1 and rows[0][:2] == ["Repair gate", "Maya"]
    assert calls.read_text() == "saved\n"
    safe(page)


def trial(browser, root, studio, app):
    original = fixture(root)
    settings = root / SETTINGS
    settings.write_bytes(OTHER)
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        saved = edit(page, root)
    with visit(browser, root, [*command, MODULE]) as page:
        canvas(page)
        button(page, "Select Field " + FIELD).last.dispatch_event("click")
        selected(page, LABEL)
        expect(button(page, "Undo field change")).to_have_count(0)
    assert set(root.iterdir()) == {root / MODULE, settings}
    assert settings.read_bytes() == saved
    with visit(
        browser, root, [app, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        submit(page, root)
    assert (root / MODULE).read_bytes() == original
    assert settings.read_bytes() == saved and not (root / "hug.layout.toml").exists()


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
        "Verified companion-only edits, undo, redo, stale reversal refusal, reopen and one independent app submission."
    )

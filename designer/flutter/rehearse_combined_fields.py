"""Review an authored heading and a shared record label in one saved change.

Use isolated launcher wrappers as in rehearse_visual.py. All files, including
the intentional external edit, belong to a temporary fictional project.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_fields import FIELD, HINT, LABEL, SAVED, SETTINGS
from rehearse_visual import (
    EXPORT,
    HEADING,
    MODULE,
    canvas,
    click,
    exchange,
    fixture,
    pick,
    safe,
)

LAYOUT = "hug.layout.toml"
CANARY = "unrelated-comment-canary"
ORIGINAL = f"[export_activity]\r\nbutton = 'Export report' # {CANARY}\r\n".encode()
DEFAULT = "Activity · Title"


def previews(page, label):
    expect(button(page, "Select " + HEADING)).to_have_count(2)
    expect(button(page, "Select Export Activity")).to_have_count(0)
    fields = page.get_by_role("textbox", name=label + " (required)", exact=True)
    expect(fields).to_have_count(2)
    expect(fields.first).to_be_disabled()
    expect(fields.last).to_be_disabled()
    assert CANARY not in safe(page)


def stage(page, root):
    click(page, "Exclude Export Activity")
    click(page, "Add heading")
    enter(page, "Heading text", HEADING)
    button(page, "Select Field " + FIELD).first.dispatch_event("click")
    previews(page, DEFAULT)
    with exchange(page, "op", "open") as opened:
        click(page, "Edit field")
    doc = opened.value.json()["result"]
    assert doc["overrides"] == {}
    assert CANARY not in opened.value.text()
    enter(page, "Field label", LABEL)
    pick(page, "Text rows", "3")
    click(page, "Apply to draft")
    previews(page, LABEL)
    # This undo affects the unsaved field, leaving the heading in place.
    click(page, "Undo")
    previews(page, DEFAULT)
    click(page, "Redo")
    previews(page, LABEL)
    # Resume the staged values, retaining the label and row count.
    click(page, "Edit field")
    expect(button(page, "Text rows 3")).to_be_attached()
    expect(button(page, "Apply to draft")).to_be_disabled()
    enter(page, "Field hint", HINT)
    click(page, "Apply to draft")
    previews(page, LABEL)
    assert (root / SETTINGS).read_bytes() == ORIGINAL
    assert set(root.iterdir()) == {root / MODULE, root / SETTINGS}
    return {
        "target": opened.value.request.post_data_json["target"],
        "name": FIELD,
        "control": "text",
        "values": SAVED["fields"][FIELD],
        "revision": doc["revision"],
    }


def review(page, action, patch=None):
    op = "adaptive_layout" if patch else "adaptive_undo"
    with exchange(page, "op", op) as response:
        click(page, action)
    request = response.value.request.post_data_json
    reply = response.value.json()["result"]
    if patch:
        assert request["organization"]["hidden"] == [EXPORT]
        assert request["shared_fields"] == [patch]
        assert "digest" not in request and "_fields" not in request
        assert HEADING in str(request["visual"]["blocks"])
    else:
        assert request == {"op": op}
    assert reply["shared_fields"] and reply["review"]
    assert reply["scope"] == MODULE and reply["layout_changed"] is True
    confirm = "Save changes" if patch else action + " layout and fields"
    expect(button(page, confirm)).to_be_enabled()
    shown = safe(page)
    assert f"Module · {MODULE}" in shown
    for item in (SETTINGS, LAYOUT, LABEL, HINT, HEADING):
        assert item in reply["diff"] and item in shown, item
    assert CANARY not in response.value.text() and CANARY not in shown
    assert "private-example" not in reply["diff"] and "_internal" not in reply["diff"]
    return confirm, {**request, "digest": reply["digest"]}


def apply(page, confirm, payload, stale=False):
    with exchange(page, "op", payload["op"]) as response:
        click(page, confirm)
    assert response.value.request.post_data_json == payload
    reply = response.value.json()
    if stale:
        assert response.value.status == 409 and not reply["ok"]
        assert "changed" in reply["error"]
        expect(
            page.locator("flt-semantics").get_by_text(reply["error"], exact=True)
        ).to_be_attached()
        return
    assert reply["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()


def submit(page, root):
    expect(button(page, "Create Activity")).to_be_enabled()
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    initial = safe(page)
    assert HEADING in initial and HINT in initial
    assert "Export report" not in initial and CANARY not in initial
    calls = root / "calls"
    assert (root / "imported").exists() and not calls.exists()
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    enter(page, LABEL + " (required)", "Restore gate")
    enter(page, "Author (required)", "Maya")
    with exchange(page, "action", "read") as refreshed:
        button(page, "Create Activity").click()
    (row,) = refreshed.value.json()["rows"]
    assert row[:2] == ["Restore gate", "Maya"]
    expect(
        page.locator("flt-semantics").get_by_text("Saved.", exact=True)
    ).to_be_attached()
    assert actions == ["submit", "read"] and calls.read_text() == "saved\n"
    safe(page)


def trial(browser, root, studio, app):
    source = fixture(root)
    settings = root / SETTINGS
    settings.write_bytes(ORIGINAL)
    layout = root / LAYOUT
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        canvas(page)
        patch = stage(page, root)
        review(page, "Review changes", patch)
        click(page, "Cancel")
        previews(page, LABEL)
        assert not layout.exists() and settings.read_bytes() == ORIGINAL
        apply(page, *review(page, "Review changes", patch))
        previews(page, LABEL)
        saved = settings.read_bytes()
        arrangement = layout.read_bytes()
        assert saved.startswith(ORIGINAL)
        assert tomllib.loads(saved.decode()) == {
            **tomllib.loads(ORIGINAL.decode()),
            "create_activity": SAVED,
        }
        assert tomllib.loads(arrangement.decode())["modules"][MODULE]["hidden"] == [
            EXPORT
        ]
        apply(page, *review(page, "Undo"))
        expect(button(page, "Select " + HEADING)).to_have_count(0)
        expect(button(page, "Select Export Activity")).to_have_count(2)
        assert not layout.exists() and settings.read_bytes() == ORIGINAL
        apply(page, *review(page, "Redo"))
        previews(page, LABEL)
        assert layout.read_bytes() == arrangement and settings.read_bytes() == saved
        inverse = review(page, "Undo")
        external = b"# Another editor\r\n" + saved
        settings.write_bytes(external)
        apply(page, *inverse, stale=True)
        assert layout.read_bytes() == arrangement and settings.read_bytes() == external
    with visit(browser, root, [*command, MODULE]) as page:
        canvas(page)
        previews(page, LABEL)
        expect(button(page, "Undo")).to_be_disabled()
    assert set(root.iterdir()) == {root / MODULE, layout, settings}
    assert (root / MODULE).read_bytes() == source
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        submit(page, root)
    # The direct function shares the field but does not inherit page content.
    with visit(
        browser, root, [app, "hug", "web", "--no-open", MODULE + ":create_activity"]
    ) as page:
        expect(
            page.get_by_role("textbox", name=LABEL + " (required)", exact=True)
        ).to_be_enabled()
        shown = safe(page)
        assert HINT in shown and HEADING not in shown
    assert (root / "calls").read_text() == "saved\n"
    assert (root / MODULE).read_bytes() == source
    assert layout.read_bytes() == arrangement and settings.read_bytes() == external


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
        "Verified combined review, cancellation, exact undo/redo, stale refusal, reopen and one independent write and refresh."
    )

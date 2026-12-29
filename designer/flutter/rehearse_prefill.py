"""Connect a public record selection to a draft in a disposable app.

Run with separate local --app-launcher and studio wrappers as in
rehearse_views.py. Only one deliberate submission may append a record.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import MODULE, READER, click, exchange, pick, safe

SOURCE = HERE / "fixtures" / MODULE
WRITER = f"{MODULE}:create_activity"
PREFILL = {READER: {"target": WRITER, "fields": {"activity.title": "title"}}}
VIEW = {READER: {"shared": {"kind": "selection", "search": True, "title": "title"}}}
TITLE = "Activity · Title (required)"
AUTHOR = "Activity · Author (required)"
SAVED = "Carve handle"
DRAFT = "Keep until confirmed"
OTHER = "Sam"


def fixture(root):
    # Keep the passive reader identical. Count imports and actual appends
    # independently of browser traffic in this disposable project only.
    text = SOURCE.read_text(encoding="utf-8")
    assert text.count("_activities.append(activity)") == 1
    text = text.replace(
        "from datetime import datetime",
        "from datetime import datetime\nfrom pathlib import Path as _Path\n"
        'with _Path("imports").open("a") as stream:\n    print("opened", file=stream)',
    ).replace(
        "_activities.append(activity)",
        '_activities.append(activity)\n    with _Path("appends").open("a") as stream:'
        "\n        print(activity.title, activity.author, file=stream)",
    )
    path = root / MODULE
    path.write_text(text, encoding="utf-8")
    return path.read_bytes()


def snapshot(layout):
    return layout.read_bytes() if layout.is_file() else None


def review(page, layout, mapping, *, cancel=False):
    previous = snapshot(layout)
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Review changes")
    request = event.value.request.post_data_json
    assert "digest" not in request and request["visual"]["results"] == VIEW
    assert request["visual"].get("prefills", {}) == mapping
    reply = event.value.json()["result"]
    assert reply["digest"] and "activity.title" in reply["diff"]
    assert "private-example" not in reply["diff"] and "_internal" not in reply["diff"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert snapshot(layout) == previous
    if cancel:
        click(page, "Cancel")
        expect(button(page, "Review changes")).to_be_enabled()
        assert snapshot(layout) == previous
        return
    with (
        exchange(page, "op", "rescan"),
        exchange(page, "op", "adaptive_layout") as saved,
    ):
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**request, "digest": reply["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    design = tomllib.loads(layout.read_text(encoding="utf-8"))["visual"][MODULE]
    assert design["results"] == VIEW
    assert design.get("prefills", {}) == mapping


def configure(page, root):
    page.set_viewport_size({"width": 1520, "height": 1900})
    expect(button(page, "Review changes")).to_be_disabled()
    click(page, "Activities Result")
    click(page, "Selection")
    click(page, "title")
    page.get_by_role("switch", name="Search this page").dispatch_event("click")
    expect(button(page, "Title field title")).to_be_attached()
    click(page, "Prefill a form")
    pick(page, "Destination form", "create_activity")
    expect(button(page, "Apply mapping")).to_be_disabled()
    expect(button(page, "activity.author Do not copy")).to_be_attached()
    button(page, "activity.title Do not copy").click()
    expect(page.get_by_role("menuitem", name="title", exact=True)).to_be_attached()
    expect(page.get_by_role("menuitem", name="timestamp")).to_have_count(0)
    safe(page)
    page.get_by_role("menuitem", name="title", exact=True).click()
    click(page, "Apply mapping")
    expect(button(page, "Edit prefill")).to_be_enabled()
    assert "title → activity.title" in safe(page)
    click(page, "Prefill create_activity")
    expect(button(page, "Edit prefill from activities")).to_be_enabled()
    text = safe(page)
    assert "title → activity.title" in text
    assert "Asks before replacing the mapped inputs. Does not submit." in text
    click(page, "Edit prefill from activities")
    expect(button(page, "Edit prefill")).to_be_enabled()
    layout = root / "hug.layout.toml"
    review(page, layout, PREFILL, cancel=True)
    assert set(root.iterdir()) == {root / MODULE}
    review(page, layout, PREFILL)
    assert set(root.iterdir()) == {root / MODULE, layout}
    return layout.read_bytes()


def disconnect(page, root):
    page.set_viewport_size({"width": 1520, "height": 1900})
    click(page, "Activities Result")
    expect(button(page, "Edit prefill")).to_be_enabled()
    click(page, "Disconnect")
    expect(button(page, "Prefill a form")).to_be_enabled()
    review(page, root / "hug.layout.toml", {})


def draft(page, title):
    # Flutter web attaches the current text to the focused editing element.
    for name, value in ((TITLE, title), (AUTHOR, OTHER)):
        field = page.get_by_role("textbox", name=name, exact=True)
        field.click()
        expect(field).to_be_focused()
        expect(field).to_have_value(value)


def copy_selection(page, root):
    page.set_viewport_size({"width": 1420, "height": 1540})
    submit = button(page, "Create Activity")
    expect(submit).to_be_enabled()
    expect(
        page.get_by_role("group", name="Activities No entries yet.")
    ).to_be_attached()
    expect(button(page, "Prefill form")).to_have_count(0)
    actions = []
    page.on(
        "request",
        lambda request: (
            actions.append(request.post_data_json["action"])
            if request.method == "POST"
            else None
        ),
    )
    enter(page, TITLE, SAVED)
    enter(page, AUTHOR, "Maya")
    with exchange(page, "action", "read") as refreshed:
        submit.click()
    rows = refreshed.value.json()["rows"]
    assert len(rows) == 1 and rows[0][:2] == [SAVED, "Maya"] and len(rows[0]) == 3
    assert actions == ["submit", "read"]
    enter(page, TITLE, DRAFT)
    enter(page, AUTHOR, OTHER)
    pick(page, "Choose a record", f"1 · {SAVED}")
    expect(button(page, "Prefill form")).to_be_enabled()
    draft(page, DRAFT)
    enter(page, "Search this page", "unmatched")
    expect(button(page, "Prefill form")).to_have_count(0)
    draft(page, DRAFT)
    enter(page, "Search this page", "maya")
    expect(button(page, "Prefill form")).to_have_count(0)
    pick(page, "Choose a record", f"1 · {SAVED}")
    for decision in ("Cancel", "Replace fields"):
        button(page, "Prefill form").click()
        expect(button(page, "Replace fields")).to_be_enabled()
        prompt = safe(page)
        assert "Replace draft fields?" in prompt and "activity.title" in prompt
        assert f'"{SAVED}"' in prompt and "activity.author" not in prompt
        assert "Nothing will be submitted." in prompt
        button(page, decision).click()
        expect(button(page, "Replace fields")).to_have_count(0)
        if decision == "Cancel":
            draft(page, DRAFT)
        else:
            expect(page.get_by_role("textbox", name=TITLE, exact=True)).to_be_focused()
            draft(page, SAVED)
        assert actions == ["submit", "read"]
    # Use pointer input here too. Flutter can ignore a synthetic semantic
    # click immediately after the previous textbox receives pointer focus.
    button(page, "Clear selection").click()
    expect(button(page, "Prefill form")).to_have_count(0)
    draft(page, SAVED)
    assert actions == ["submit", "read"]
    assert (root / "appends").read_text().splitlines() == [f"{SAVED} Maya"]


def trial(browser, launcher, app_launcher):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        original = fixture(root)
        studio = [launcher, "hug", "design", "--web", "--no-open", MODULE]
        app = [app_launcher, "hug", "web", "--flutter", "--no-open", MODULE]
        with visit(browser, root, studio) as page:
            saved = configure(page, root)
        assert (root / MODULE).read_bytes() == original
        with visit(browser, root, app) as page:
            copy_selection(page, root)
        assert (root / "hug.layout.toml").read_bytes() == saved
        with visit(browser, root, studio) as page:
            disconnect(page, root)
        assert (root / MODULE).read_bytes() == original
        assert (root / "imports").read_text().splitlines() == ["opened"]
        assert (root / "appends").read_text().splitlines() == [f"{SAVED} Maya"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        try:
            trial(chromium, args.launcher.resolve(), args.app_launcher.resolve())
        finally:
            chromium.close()
    print(
        "Verified reviewed prefill, cancellation, explicit copy, retained author, one append and disconnect."
    )

"""Sketch a fictional SQLite journal in studio and restart the standalone app.

Use isolated studio and app-only launchers as in rehearse_blank.py. All files
including the database live in a fresh disposable directory.
"""

import argparse
import ast
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_blank import save
from rehearse_visual import click, exchange

MODULE = "activities.py"
DATABASE = "activities.sqlite3"
HEADING = "Workshop activity journal"
TITLE = "Assemble a birdhouse"


def review(page):
    with exchange(page, "op", "sketch") as reviewed:
        click(page, "Review changes")
    change = reviewed.value.request.post_data_json
    assert change["mode"] == "review"
    assert "acknowledged" not in change and "digest" not in change
    info = reviewed.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert DATABASE in info["diff"] and "hug.layout.toml" in info["diff"]
    disclosure = page.locator("body").aria_snapshot()
    assert DATABASE in disclosure and "No sign-in or synchronization" in disclosure
    assert "UTC" in disclosure
    return change, info


def sketch(page, root, *, collision=False, unique=None):
    page.set_viewport_size({"width": 1470, "height": 1170})
    button(page, "Blank canvas").first.dispatch_event("click")
    click(page, "Add heading")
    enter(page, "Heading text", HEADING)
    click(page, "Add collection")
    enter(page, "Record name", "Activity")
    expect(page.get_by_role("checkbox", name="Generated timestamp")).to_be_checked()
    persist = page.get_by_role("checkbox", name="Keep records in SQLite")
    expect(persist).not_to_be_checked()
    persist.dispatch_event("click")
    expect(persist).to_be_checked()
    if unique:
        for label in ["Unique field 1"] + (
            ["Ignore case for field 1"] if unique == "folded" else []
        ):
            flag = page.get_by_role("checkbox", name=label)
            flag.dispatch_event("click")
            expect(flag).to_be_checked()
    with exchange(page, "op", "sketch") as preview:
        click(page, "Open canvas")
    assert preview.value.request.post_data_json["mode"] == "preview"
    source = preview.value.json()["result"]["source"]
    # Normalize quoting without importing the generated module.
    code = ast.unparse(ast.parse(source))
    annotation = {
        None: "str",
        "exact": "Annotated[str, hug.Unique()]",
        "folded": "Annotated[str, hug.Unique(case_sensitive=False)]",
    }[unique]
    for fragment in (
        "class Activity:",
        f"title: {annotation}",
        "timestamp: datetime = field(default_factory=lambda: datetime.now(UTC),",
        "init=False",
        "hug.store.sqlite('activities.sqlite3').collection('items', Activity)",
        "_items.add(activity)",
        "_items.recent(",
        "hug.refresh(activities, after=create_activity)",
    ):
        assert fragment in code, fragment
    assert "NotImplementedError" not in code
    expect(button(page, "Edit collection")).to_be_attached()
    assert not list(root.iterdir())
    click(page, "Activities Result")
    click(page, "Table")
    _, first = review(page)
    assert first["source"] == source
    assert not list(root.iterdir())
    click(page, "Cancel")
    expect(button(page, "Review changes")).to_be_enabled()
    assert not list(root.iterdir())
    change, info = review(page)
    assert first["diff"] == info["diff"] and info["source"] == source
    assert not list(root.iterdir())
    if collision:
        # Another program creates a database after review. Do not attach to
        # it, parse it, replace it, or install part of the Python proposal.
        path = root / DATABASE
        path.write_bytes(b"unrelated database")
        refused = save(page, change, info)
        assert not refused["ok"] and "SQLite database" in refused["error"], refused
        expect(
            page.get_by_text("Existing data stays untouched.", exact=False).first
        ).to_be_attached()
        assert (
            list(root.iterdir()) == [path]
            and path.read_bytes() == b"unrelated database"
        )
        return
    assert save(page, change, info)["result"]["saved"]
    expect(button(page, "Run app")).to_be_enabled()
    assert (root / MODULE).read_bytes() == source.encode()
    assert {p.name for p in root.iterdir()} == {MODULE, "hug.layout.toml"}


def inspect_storage(page):
    expect(button(page, "Close canvas")).to_be_enabled()
    click(page, "Data and sync")
    expect(page.get_by_text("Local SQLite", exact=False).first).to_be_attached()
    tree = page.locator("body").aria_snapshot()
    assert ".add" in tree and ".recent" in tree
    assert DATABASE not in tree


def journal(root):
    # This check runs after the standalone app closes, never during discovery.
    uri = (root / DATABASE).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        (record,) = db.execute(
            "SELECT id, revision, payload FROM hug_records WHERE collection = ?",
            ("items",),
        ).fetchall()
    assert record[1] == 1
    return record


def trial(browser, root, studio, app):
    editor = [studio, "hug", "design", "--web", "--no-open", "."]
    with (
        tempfile.TemporaryDirectory() as collision,
        visit(browser, Path(collision), editor) as page,
    ):
        sketch(page, Path(collision), collision=True)
    with visit(browser, root, editor) as page:
        sketch(page, root)
    files = {p.name: p.read_bytes() for p in root.iterdir()}
    with visit(browser, root, editor) as reopened:
        inspect_storage(reopened)
    assert files == {p.name: p.read_bytes() for p in root.iterdir()}

    # SQLite can open lazily. Check a second, instrumented copy for accidental
    # import without changing the exact generated module that we launch below.
    with tempfile.TemporaryDirectory() as probe:
        copy = Path(probe)
        module = copy / MODULE
        module.write_bytes(
            b'from pathlib import Path as _Path\n_Path("imported").touch()\n'
            + files[MODULE]
        )
        (copy / "hug.layout.toml").write_bytes(files["hug.layout.toml"])
        with visit(browser, copy, editor) as inert:
            inspect_storage(inert)
        assert {p.name for p in copy.iterdir()} == set(files)

    command = [app, "hug", "web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1390, "height": 1060})
        expect(page.get_by_role("heading", name=HEADING)).to_be_attached()
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        expect(page.get_by_role("textbox")).to_have_count(1)
        actions = []
        page.on(
            "request",
            lambda req: (
                actions.append(req.post_data_json["action"])
                if req.method == "POST"
                else None
            ),
        )
        enter(page, "Title (required)", TITLE)
        with exchange(page, "action", "read") as refreshed:
            button(page, "Create Activity").click()
        assert refreshed.value.request.post_data_json["id"] == "activities"
        ((title, timestamp),) = refreshed.value.json()["rows"]
        assert title == TITLE and timestamp
        row = f"Title, {title} Timestamp, {timestamp}"
        expect(page.get_by_role("row", name=row, exact=True)).to_have_count(1)
        assert actions == ["submit", "read"]
    before = journal(root)
    with visit(browser, root, command) as restarted:
        restarted.set_viewport_size({"width": 1390, "height": 1060})
        expect(restarted.get_by_role("row", name=row, exact=True)).to_have_count(1)
        expect(button(restarted, "Create Activity")).to_be_enabled()
    assert journal(root) == before
    assert all((root / name).read_bytes() == data for name, data in files.items())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            trial(
                browser, Path(tmp), args.studio.resolve(), args.app_launcher.resolve()
            )
        finally:
            browser.close()
    print(
        "Verified inert SQLite sketch, cancellation, review, reopen, one write and refresh, and restart with one unchanged record."
    )

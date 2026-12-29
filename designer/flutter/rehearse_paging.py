"""Design a paged history, close studio, then navigate and submit in the app.

Run in the source checkout with the two isolated launchers described by
rehearse_visual.py. Only the independent app environment seeds SQLite.
"""

import argparse
import runpy
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import click, compare, exchange, safe
from rehearse_workshop import MODULE, READER, WRITER

CORE = HERE.parents[1] / "flutter"
HISTORY = runpy.run_path(str(CORE / "test_paged_history_live.py"))
WEB = runpy.run_path(str(CORE / "test_browser.py"))
VIEW = {READER: {"shared": {"kind": "table", "search": True}}}


def inert(page):
    compare(page)
    page.set_viewport_size({"width": 1580, "height": 1810})
    expect(button(page, "Review changes")).to_be_disabled()
    panes = button(page, "Select Recent result")
    expect(panes).to_have_count(2)
    for pane in panes.all():
        expect(button(pane, "Older")).to_be_disabled()
        expect(button(pane, "Station · Recent All")).to_be_disabled()
        expect(button(pane, "Apply filters · Recent")).to_be_disabled()
        sample = pane.aria_snapshot()
        assert "Up to 2 per page · simulated" in sample
        assert "Morning walk" in sample and "Read outside" in sample
        assert "Sketch a bird" not in sample
        assert "Turn bowl" not in sample and "Plane rail" not in sample
    for name in ("cursor", "limit", "station"):
        expect(button(page, "Select Field " + name)).to_have_count(0)
    text = safe(page).lower()
    assert "cursor" not in text and "limit" not in text


def design(page, root):
    inert(page)
    click(page, "Exclude Record")
    expect(
        page.get_by_text(
            f"Keep a linked writer visible or exclude {READER} first.", exact=False
        )
    ).to_be_attached()
    expect(button(page, "Exclude Record")).to_be_enabled()
    expect(button(page, "Review changes")).to_be_disabled()
    expect(button(page, "Undo")).to_be_disabled()
    click(page, "Recent Result")
    click(page, "Table")
    page.get_by_role("switch", name="Search this page").dispatch_event("click")
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    request = review.value.request.post_data_json
    assert request["visual"]["results"] == VIEW
    reply = review.value.json()["result"]
    shape = reply["adaptive"]["visual"]["results"][READER]
    assert shape["page_size"] == 2 and shape["after"] == [WRITER]
    assert [f["name"] for f in shape["filters"]] == ["station"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**request, "digest": reply["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    content = (root / "hug.layout.toml").read_bytes()
    assert tomllib.loads(content.decode())["visual"][MODULE]["results"] == VIEW
    for token in (b"cursor", b"limit", b"page_size", b"filters"):
        assert token not in content
    return content


def reopen(page):
    inert(page)
    for pane in button(page, "Select Recent result").all():
        expect(pane.get_by_role("row")).to_have_count(3)
    click(page, "Recent Result")
    expect(button(page, "Reset Shared")).to_be_attached()
    text = safe(page)
    assert "Up to 2 records per page." in text
    assert "Declared refresh after record succeeds." in text


def live(page, root):
    page.set_viewport_size({"width": 1380, "height": 1380})
    expect(page.get_by_role("row", name="Title, Turn bowl")).to_be_attached()
    expect(button(page, "Newest")).to_have_count(0)
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    # Searching older records cannot cross the loaded page boundary.
    query = page.get_by_role("textbox", name="Search this page")
    enter(page, "Search this page", "Plane rail")
    expect(page.get_by_role("group", name="No matches on this page.")).to_be_attached()
    assert actions == []
    click(page, "Older")
    expect(page.get_by_role("row", name="Title, Plane rail")).to_be_attached()
    expect(button(page, "Older")).to_have_count(0)
    expect(query).to_have_value("")
    enter(page, "Search this page", "oak")
    expect(page.get_by_role("row", name="Title, Cut oak")).to_be_attached()
    expect(page.get_by_role("row", name="Title, Plane rail")).to_have_count(0)
    assert actions == ["read"]
    click(page, "Newest")
    expect(query).to_have_value("")
    expect(page.get_by_role("row", name="Title, Turn bowl")).to_be_attached()
    # Share the app team's interaction, including pending versus applied
    # station filters, the deliberate write and its return to the first page.
    HISTORY["browser_steps"](page, WEB)
    assert actions == [
        "read",
        "read",
        "read",
        "read",
        "read",
        "submit",
        "read",
        "read",
    ], actions
    assert (root / "calls").read_text().splitlines() == [
        "imported",
        "All 2 first",
        "All 2 older",
        "All 2 first",
        "All 2 older",
        "Bench 2 first",
        "Bench 2 older",
        "write",
        "Bench 2 first",
        "All 2 first",
    ]


def trial(browser, root, launcher, app_launcher):
    def database(script):
        code = (
            "from importlib.util import find_spec\nassert find_spec('hug_studio') is None\n"
            + HISTORY["SOURCE"]
            + script
        )
        subprocess.run(
            [app_launcher, "python", "-IB", "-c", code], cwd=root, check=True
        )

    editor = [launcher, "hug", "design", "--web", "--no-open", MODULE]
    app = [app_launcher, "hug", "web", "--no-open", MODULE]
    source = root / MODULE
    # Detect even an attempted import that would later fail before registration.
    sentinel = (
        'with open("calls", "a") as marker:\n    print("imported", file=marker)\n'
    )
    original = (sentinel + HISTORY["SOURCE"]).encode()
    source.write_bytes(original)
    with visit(browser, root, editor) as page:
        saved = design(page, root)
    layout = root / "hug.layout.toml"
    with visit(browser, root, editor) as page:
        reopen(page)
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == original and layout.read_bytes() == saved
    database(HISTORY["SEED"])
    with visit(browser, root, app) as page:
        live(page, root)
    database(HISTORY["VERIFY"])
    assert source.read_bytes() == original and layout.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            trial(
                browser,
                Path(folder),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified inert paging, last writer protection, saved table, Older and Newest, one write and one refresh."
    )

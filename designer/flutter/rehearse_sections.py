"""Extract and reuse a nested public column in installed Flutter studio.

Supply the same two launchers as rehearse_promotion.py. All work takes place
in a fresh copy of its sketch fixture and generated Python page.
"""

import argparse
import ast
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import DETAIL, TITLE, approve, saved_group
from rehearse_visual import MODULE, click, exchange, safe

OPEN = "Open page home · app.py"
INSERT = "Insert shared section"


def change(page, path, operation, expected, *, cancel=False):
    before = path.read_bytes()
    with exchange(page, "op", "manage") as review:
        click(page, "Review Python")
    payload = review.value.request.post_data_json
    assert payload["operation"] == operation
    result = review.value.json()["result"]
    assert expected in result["diff"]
    assert path.read_bytes() == before
    expect(button(page, "Save changes")).to_be_disabled()
    if cancel:
        click(page, "Back")
        expect(button(page, "Review Python")).to_be_enabled()
        assert path.read_bytes() == before
        return
    with exchange(page, "op", "manage") as saved:
        approve(page)
    assert saved.value.request.post_data_json == {
        **payload,
        "mode": "save",
        "digest": result["digest"],
        "acknowledged": True,
    }
    assert saved.value.json()["ok"]
    expect(button(page, "Undo")).to_be_enabled()
    expect(button(page, OPEN)).to_be_enabled()
    assert expected in path.read_text(encoding="utf-8")


def extract(page, path):
    page.set_viewport_size({"width": 1540, "height": 1800})
    expect(button(page, OPEN)).to_be_enabled()
    assert TITLE in safe(page) and DETAIL in safe(page)
    click(page, "Create shared section")
    enter(page, "Section function name", "notice")
    operation = {"kind": "extract_section", "path": [0], "name": "notice"}
    change(page, path, operation, "def notice():", cancel=True)
    change(page, path, operation, "def notice():")
    expect(button(page, INSERT)).to_be_enabled()
    first = path.read_text(encoding="utf-8")
    assert first.count("notice()") == 2
    definition = next(
        n
        for n in ast.parse(first).body
        if isinstance(n, ast.FunctionDef) and n.name == "notice"
    )
    click(page, INSERT)
    button(page, "Shared section").dispatch_event("click")
    page.get_by_role(
        "menuitem", name=f"notice · line {definition.lineno}", exact=True
    ).dispatch_event("click")
    change(
        page,
        path,
        {
            "kind": "insert_section",
            "parent": [],
            "index": 1,
            "section": "notice",
            "arguments": {},
        },
        "notice()",
    )
    second = path.read_text(encoding="utf-8")
    assert second == first.replace(
        "        notice(),\n", "        notice(),\n        notice(),\n"
    )
    assert second.count(TITLE) == second.count(DETAIL) == 1
    return second


def trial(browser, root, studio, app):
    saved_group(root, browser, studio, app)
    path = root / "app.py"
    siblings = {p: p.read_bytes() for p in [root / MODULE, root / "hug.layout.toml"]}
    editor = [studio, "hug", "design", "--web", "--no-open", path.name]
    launch = [app, "hug", "web", "--no-open", path.name]
    with visit(browser, root, editor) as page:
        reusable = extract(page, path)
    with visit(browser, root, launch) as page:
        expect(page.get_by_text(TITLE, exact=True)).to_have_count(2)
        assert safe(page).count(DETAIL) == 2
    assert path.read_text(encoding="utf-8") == reusable
    assert all(p.read_bytes() == content for p, content in siblings.items())
    assert set(root.iterdir()) == {path, *siblings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(directory) / "copy",
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print("Verified extraction, cancellation, reuse and an independent two-call app.")

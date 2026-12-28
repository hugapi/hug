"""Repair two stale result mappings after a real Python field rename in Chromium."""

import argparse
import difflib
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import (
    EXPORT,
    HEADING,
    MODULE,
    READER,
    click,
    compare,
    exchange,
    fixture,
    safe,
)

SETTINGS = b"""# Preserve this hand-written heading.
[modules."activities.py"]
layout = "stack"
hidden = ["activities.py:export_activity"]

[visual."activities.py"]
version = 1
blocks = [{id = "intro", kind = "heading", text = "Workshop journal"}]
results = {"activities.py:activities" = {shared = {kind = "list", title = "title", fields = ["title"]}, narrow = {kind = "cards", title = "title", subtitle = "author", fields = ["title", "author"]}, wide = {kind = "table", fields = ["title", "timestamp", "author"]}}}
"""
SHARED = {"shared": {"kind": "list", "title": "title", "fields": ["title"]}}


def check_mapping(page, stale):
    compare(page)
    page.set_viewport_size({"width": 1450, "height": 1220})
    expect(button(page, "Restore Export Activity")).to_be_attached()
    expect(button(page, "Select " + HEADING)).to_have_count(2)
    results = button(page, "Select Activities result")
    expect(results).to_have_count(2)
    for result in (results.first, results.last):
        expect(result.get_by_role("table")).to_have_count(0)
        sample = result.aria_snapshot().lower()
        assert "title, morning walk" in sample and "maker" not in sample
    text = safe(page)
    for width in ("narrow", "wide"):
        assert (f"{READER} · {width}" in text) is stale
    assert f"{READER} · shared" not in text


def review(page):
    with exchange(page, "op", "adaptive_layout") as reviewed:
        click(page, "Review changes")
    expect(button(page, "Save changes")).to_be_enabled()
    request = reviewed.value.request.post_data_json
    result = reviewed.value.json()["result"]
    assert "digest" not in request
    assert request["visual"]["results"] == {READER: SHARED}
    assert request["organization"]["hidden"] == [EXPORT]
    text = safe(page)
    for width in ("narrow", "wide"):
        assert f"{READER} · {width}" in text
    assert "private-example" not in result["diff"]
    assert all(value in result["diff"] for value in ("cards", "table", "author"))
    return {**request, "digest": result["digest"]}, result["diff"]


def repair(browser, root, launcher):
    original = fixture(root)
    source = root / MODULE
    layout = root / "hug.layout.toml"
    layout.write_bytes(SETTINGS)
    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1220})
        expect(button(page, "Review changes")).to_be_disabled()
        previews = button(page, "Select Activities result")
        expect(previews.first.get_by_role("table")).to_be_attached()
        assert "author, robin lee" in previews.last.aria_snapshot().lower()
    assert layout.read_bytes() == SETTINGS and source.read_bytes() == original
    edited = original.replace(b"author", b"maker")
    source.write_bytes(edited)
    with visit(browser, root, command) as page:
        check_mapping(page, stale=True)
        review(page)
        click(page, "Cancel")
        expect(button(page, "Review changes")).to_be_enabled()
        check_mapping(page, stale=True)
        assert layout.read_bytes() == SETTINGS and source.read_bytes() == edited
        approval, _ = review(page)
        edited += b"\n# Concurrent Python edit\n"
        source.write_bytes(edited)
        with exchange(page, "op", "adaptive_layout") as rejected:
            click(page, "Save changes")
        assert rejected.value.request.post_data_json == approval
        assert rejected.value.json()["ok"] is False
        expect(button(page, "Compare draft with disk")).to_be_enabled()
    assert layout.read_bytes() == SETTINGS and source.read_bytes() == edited
    assert set(root.iterdir()) == {source, layout}
    with visit(browser, root, command) as page:
        check_mapping(page, stale=True)
        current, diff = review(page)
        assert approval["digest"] != current["digest"]
        assert layout.read_bytes() == SETTINGS
        with exchange(page, "op", "adaptive_layout") as saved:
            click(page, "Save changes")
        assert saved.value.request.post_data_json == current
        assert saved.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
    content = layout.read_text(encoding="utf-8")
    expected = tomllib.loads(SETTINGS.decode())
    expected["visual"][MODULE]["results"][READER] = SHARED
    assert tomllib.loads(content) == expected
    assert content.startswith("# Preserve this hand-written heading.")
    assert diff == "".join(
        difflib.unified_diff(
            SETTINGS.decode().splitlines(keepends=True),
            content.splitlines(keepends=True),
            fromfile=layout.name,
            tofile=layout.name,
            n=0,
        )
    ), diff
    with visit(browser, root, command) as page:
        check_mapping(page, stale=False)
        expect(button(page, "Review changes")).to_be_disabled()
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == edited
    return edited, content


def run(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", MODULE]) as page:
        page.set_viewport_size({"width": 1350, "height": 1220})
        submit = button(page, "Create Activity")
        expect(submit).to_be_enabled()
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        assert (root / "imported").exists()
        enter(page, "Title (required)", "Restore bench")
        enter(page, "Maker (required)", "Ari")
        actions = []
        page.on(
            "request",
            lambda request: (
                actions.append(request.post_data_json["action"])
                if request.method == "POST"
                else None
            ),
        )
        with exchange(page, "action", "read"):
            submit.click()
        for width in (1350, 390):
            page.set_viewport_size({"width": width, "height": 1220})
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"
            )
            result = page.get_by_role(
                "group", name="Activities Title, Restore bench", exact=True
            )
            expect(result).to_be_attached()
            assert "Ari" not in result.aria_snapshot()
            expect(page.get_by_role("table")).to_have_count(0)
            assert "Export Activity" not in safe(page)
        assert actions == ["submit", "read"]
        assert (root / "calls").read_text() == "saved\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        browser = playwright.chromium.launch()
        try:
            source, settings = repair(browser, root, args.launcher.resolve())
            run(browser, root, args.app_launcher.resolve())
            assert (root / MODULE).read_bytes() == source
            assert (root / "hug.layout.toml").read_text(encoding="utf-8") == settings
        finally:
            browser.close()
    print(
        "Verified two stale widths, cancellation, conflict, reviewed reset, preserved membership and shared list in a separate app."
    )


if __name__ == "__main__":
    main()

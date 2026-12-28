"""Share a mounted image and local page link, then run without studio."""

import argparse
import ast
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_image import MODULE, PNG
from rehearse_media_section_native import SOURCE, verify
from rehearse_promotion import approve
from rehearse_visual import click, exchange


def save(page, source, kind):
    before = source.read_bytes()
    with exchange(page, "op", "manage") as request:
        click(page, "Review Python")
    response = request.value.json()
    assert response["ok"], response
    result = response["result"]
    assert request.value.request.post_data_json["operation"]["kind"] == kind
    for word in ("Floor plan", "/media/plan.png", "View tools", "/details"):
        assert word in str(result["review"]), result["review"]
    assert source.read_bytes() == before
    approve(page)
    expect(button(page, "Undo")).to_be_enabled()
    assert b"\n" not in source.read_bytes().replace(b"\r\n", b"")
    assert set(source.parent.iterdir()) == {source}
    return source.read_bytes()


def trial(browser, root, studio, app):
    source = root / MODULE
    source.write_bytes(SOURCE)
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1620, "height": 1740})
        click(page, "Create shared section")
        enter(page, "Section function name", "guide")
        original = save(page, source, "extract_section")
        verify(original)
        line = next(
            n.lineno
            for n in ast.parse(original).body
            if isinstance(n, ast.FunctionDef) and n.name == "guide"
        )
        click(page, "Insert shared section")
        button(page, "Shared section").click()
        page.get_by_role("menuitem", name=f"guide · line {line}", exact=True).click()
        expect(
            page.get_by_text("Link · View tools · /details", exact=False)
        ).to_be_attached()
        both = save(page, source, "insert_section")
        assert both.count(b"guide()") == 3 and both.count(b"hug.image(") == 1
        links = button(page, "Design details · /details")
        expect(links).to_have_count(2)
        links.last.dispatch_event("click")
        click(page, "Show link in guide from home · 0.2")
        expect(
            page.get_by_role("heading", name="section guide · 0.2", exact=True)
        ).to_be_in_viewport()
        button(page, "Detach section").last.dispatch_event("click")
        detached = save(page, source, "detach_section")
        assert detached.count(b"guide()") == 2 and detached.count(b"hug.image(") == 2
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        assert source.read_bytes() == both

    with visit(browser, root, command) as page:
        expect(button(page, "Detach section")).to_have_count(2)
        assert set(root.iterdir()) == {source}

    art = root / "art"
    art.mkdir()
    (art / "plan.png").write_bytes(PNG)
    with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
        page.set_viewport_size({"width": 1280, "height": 1440})
        image = page.get_by_role("img", name="Floor plan")
        expect(image).to_have_count(2)
        with exchange(page, "action", "navigate") as action:
            button(page, "View tools").last.click()
        assert action.value.request.post_data_json["path"] == "/details"
        expect(page.get_by_text("Tools", exact=True).first).to_be_attached()
        button(page, "Back").click()
        expect(image).to_have_count(2)
        assert source.read_bytes() == both

    with visit(
        browser, root, [app, "hug", "web", "--html", "--no-open", MODULE]
    ) as page:
        expect(
            page.locator('img[src="/media/plan.png"][alt="Floor plan"]')
        ).to_have_count(2)
        links = page.get_by_role("link", name="View tools", exact=True)
        expect(links).to_have_count(2)
        expect(links.last).to_have_attribute("href", "/details")
        links.last.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Tools")).to_be_attached()
        assert source.read_bytes() == both


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as p,
        p.chromium.launch() as browser,
    ):
        trial(browser, Path(folder), args.studio.resolve(), args.app_launcher.resolve())
    print(
        "Verified extraction, reuse, return to exact link, detach, undo and app-only navigation."
    )

"""Bind an unsaved sketch to ordinary Python in separate empty projects.

Use the private studio and app-only launchers from rehearse_visual.py. The
stub workflow has its own temporary, exact-file-only editor adapter.
"""

import argparse
import sys
import tempfile
import time
import tomllib
from contextlib import nullcontext
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_blank import Collection, adapter
from rehearse_visual import click, compare, exchange, pick, safe

HEADING = "Print counter"
DETAIL = "Use one estimate per print job."
TEMPORARY = "Discard this instruction."
STUB = """def price(
    *,
    sheets: int,
):
    raise NotImplementedError
"""
PRICE = """from pathlib import Path as _Path

_Path("imported").touch()


""" + STUB.replace(
    "    raise NotImplementedError",
    """    with _Path("calls").open("a") as log:
        print(sheets, file=log)
    return f"Total: {3 * sheets} credits."
""".rstrip(),
)
EXISTING = (
    PRICE
    + """

def stock(paper: str) -> str:
    _Path("calls").write_text("stock")
    return paper
"""
)
NEW = Collection("actions.py", HEADING, "price", STUB, PRICE)


def sketch(page, root):
    page.set_viewport_size({"width": 1560, "height": 1380})
    click(page, "Blank canvas")
    click(page, "Add heading")
    enter(page, "Heading text", HEADING)
    click(page, "Insert content")
    click(page, "Paragraph")
    enter(page, "Paragraph", DETAIL)
    original(page)
    assert not list(root.iterdir())


def original(page):
    compare(page)
    expect(button(page, "Bind Python")).to_be_enabled()
    expect(button(page, "Select " + HEADING)).to_have_count(2)
    expect(button(page, "Select " + DETAIL)).to_have_count(2)
    expect(button(page, "Select " + TEMPORARY)).to_have_count(0)
    expect(button(page, "Select Price")).to_have_count(0)


def previews(page, multiple):
    compare(page)
    expect(button(page, "Select " + HEADING)).to_have_count(2)
    expect(button(page, "Select " + DETAIL)).to_have_count(2)
    expect(button(page, "Select Price")).to_have_count(2)
    expect(button(page, "Select Stock")).to_have_count(2 if multiple else 0)
    for form in button(page, "Select Price").all():
        expect(form.get_by_role("textbox", name="Sheets")).to_be_disabled()
        expect(button(form, "Price")).to_be_disabled()


def bind(page, module, multiple):
    with exchange(page, "op", "rescan"):
        click(page, "Bind Python")
    target = module + ":price"
    expect(button(page, target)).to_be_attached()
    if multiple:
        expect(button(page, module + ":stock")).to_be_attached()
        enter(page, "Search by file or function", "price")
        expect(button(page, module + ":stock")).to_have_count(0)
    click(page, target)
    expect(button(page, "Back to sketch")).to_be_enabled()
    previews(page, multiple)


def back(page):
    click(page, "Insert content")
    click(page, "Paragraph")
    enter(page, "Paragraph", TEMPORARY)
    expect(button(page, "Select " + TEMPORARY)).to_have_count(2)
    click(page, "Back to sketch")
    click(page, "Cancel")
    expect(button(page, "Select " + TEMPORARY)).to_have_count(2)
    click(page, "Back to sketch")
    click(page, "Return to sketch")
    original(page)


def review(page, module):
    with exchange(page, "op", "adaptive_layout") as read:
        click(page, "Review changes")
    change = read.value.request.post_data_json
    assert change["scope"] == module and "digest" not in change
    visual = change["visual"]
    assert "members" not in visual and not change.get("organization", {}).get("hidden")
    heading, paragraph, *_ = visual["blocks"]
    assert (heading["kind"], heading["text"]) == ("heading", HEADING)
    assert (paragraph["kind"], paragraph["text"]) == ("text", DETAIL)
    result = read.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert "Review hug.layout.toml" in safe(page)
    assert HEADING in result["diff"] and DETAIL in result["diff"]
    assert TEMPORARY not in result["diff"]
    return change, result


def save(page, source, python):
    root = source.parent
    change, _ = review(page, source.name)
    click(page, "Cancel")
    expect(button(page, "Review changes")).to_be_enabled()
    assert set(root.iterdir()) == {source} and source.read_bytes() == python
    again, receipt = review(page, source.name)
    assert again == change and set(root.iterdir()) == {source}
    with exchange(page, "op", "adaptive_layout") as write:
        click(page, "Save changes")
    assert write.value.request.post_data_json == {**change, "digest": receipt["digest"]}
    assert write.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    expect(button(page, "Back to sketch")).to_have_count(0)
    layout = root / "hug.layout.toml"
    assert set(root.iterdir()) == {source, layout}
    data = layout.read_bytes()
    assert [
        line[1:] for line in receipt["diff"].splitlines()[3:] if line.startswith("+")
    ] == data.decode().splitlines()
    assert (
        tomllib.loads(data.decode())["visual"][source.name]["blocks"]
        == change["visual"]["blocks"]
    )
    return data


def typed_form(page, root):
    click(page, "Sketch a form")
    enter(page, "Function name", NEW.writer)
    enter(page, "Input 1 name", "sheets")
    pick(page, "Input 1 type", "int")
    with exchange(page, "op", "sketch_signature") as check:
        click(page, "Add to sketch")
    assert check.value.json()["result"] == {"valid": True}
    forms = button(page, "Select price")
    expect(forms).to_have_count(2)
    for form in forms.all():
        expect(form.get_by_role("textbox", name="sheets")).to_be_disabled()
        expect(button(form, "Submit")).to_be_disabled()
    click(page, "Undo")
    expect(forms).to_have_count(0)
    click(page, "Redo")
    expect(forms).to_have_count(2)
    assert not list(root.iterdir())
    return check.value.request.post_data_json["signature"]


def create(page, root, signature):
    click(page, "Bind Python")
    click(page, "New function")
    if not signature:
        enter(page, "Function name", NEW.writer)
        enter(page, "Input 1 name", "sheets")
        pick(page, "Input 1 type", "int")
    with exchange(page, "op", "stub") as review:
        click(page, "Review Python")
    payload = review.value.request.post_data_json
    receipt = review.value.json()["result"]
    if signature:
        assert payload["signature"] == signature
    assert payload["mode"] == "review" and "page" not in payload
    assert receipt["source"] == STUB and receipt["body_line"] == NEW.line
    expect(button(page, "Save function")).to_be_disabled()
    assert not list(root.iterdir())
    page.get_by_role("checkbox", name="I reviewed").dispatch_event("click")
    with exchange(page, "op", "stub") as saved:
        click(page, "Save function")
    assert saved.value.request.post_data_json == {
        **payload,
        "mode": "save",
        "digest": receipt["digest"],
        "acknowledged": True,
    }
    source = root / NEW.module
    assert set(root.iterdir()) == {source} and source.read_bytes() == STUB.encode()
    with exchange(page, "op", "location") as location:
        click(page, "Python location")
    assert location.value.json()["result"] == {
        "file": NEW.module,
        "line": NEW.line,
        "editor": "Vim",
    }
    expect(button(page, "Open in Vim")).to_be_enabled()
    assert "Only open projects you trust" in safe(page)
    with exchange(page, "op", "jump") as jump:
        click(page, "Open in Vim")
    assert jump.value.json()["result"]["opened"]
    deadline = time.monotonic() + 5
    while source.read_bytes() != PRICE.encode():
        if time.monotonic() >= deadline:
            raise AssertionError(
                "The fixture editor did not implement the reviewed stub."
            )
        time.sleep(0.02)
    click(page, "Close")
    original(page)


def trial(browser, root, studio, standalone, *, multiple, typed):
    root.mkdir()
    module = "file.py" if multiple else NEW.module
    source = root / module
    python = (EXISTING if multiple else PRICE).encode()
    editor = [studio, "hug", "design", "--web", "--no-open"]
    local_editor = nullcontext() if multiple else adapter(root, NEW)
    with local_editor, visit(browser, root, [*editor, "."]) as page:
        sketch(page, root)
        signature = typed_form(page, root) if typed else None
        if multiple:
            if typed:
                source.write_bytes(python.replace(b"sheets: int,", b"sheets: int = 1,"))
                click(page, "Bind Python")
                click(page, module + ":price")
                expect(
                    page.get_by_text("Check the annotation", exact=False).first
                ).to_be_attached()
                expect(button(page, "Select price")).to_have_count(2)
                assert set(root.iterdir()) == {source}
            source.write_bytes(python)
            bind(page, module, multiple)
            back(page)
        else:
            create(page, root, signature)
        assert set(root.iterdir()) == {source} and source.read_bytes() == python
        if typed:
            click(page, "Edit inputs")
            with exchange(page, "op", "sketch_signature") as checked:
                click(page, "Update sketch")
            assert checked.value.json()["result"] == {"valid": True}
            assert source.read_bytes() == python
        bind(page, module, multiple)
        saved = save(page, source, python)
        if typed:
            blocks = tomllib.loads(saved.decode())["visual"][module]["blocks"]
            assert blocks[2]["target"] == module + ":price"
            assert blocks[2]["id"].startswith("draft_")
            assert blocks[2]["kind"] == "tool" and "signature" not in blocks[2]
    with visit(browser, root, [*editor, module]) as page:
        page.set_viewport_size({"width": 1540, "height": 1240})
        previews(page, multiple)
    layout = root / "hug.layout.toml"
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == python and layout.read_bytes() == saved

    command = [standalone, "hug", "web", "--flutter", "--no-open", module]
    with visit(browser, root, command) as page:
        expect(page.get_by_role("heading", name=HEADING)).to_have_count(1)
        assert DETAIL in safe(page) and TEMPORARY not in safe(page)
        expect(button(page, "Stock")).to_have_count(int(multiple))
        assert (root / "imported").is_file() and not (root / "calls").exists()
        enter(page, "Sheets", "6")
        with exchange(page, "action", "submit") as sent:
            button(page, "Price").click()
        assert sent.value.request.post_data_json["id"] == "price"
        assert sent.value.json()["result"] == "Total: 18 credits."
        expect(
            page.locator("flt-semantics").get_by_text("Total: 18 credits.", exact=True)
        ).to_be_attached()
        assert (root / "calls").read_text() == "6\n"
    assert source.read_bytes() == python and layout.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            for multiple, typed, name in [
                (True, True, "typed-existing"),
                (False, True, "typed-created"),
                (True, False, "existing"),
                (False, False, "created"),
            ]:
                trial(
                    browser,
                    Path(directory) / name,
                    args.studio.resolve(),
                    args.app_launcher.resolve(),
                    multiple=multiple,
                    typed=typed,
                )
        finally:
            browser.close()
    print(
        "Verified sketch restoration, existing and new Python bindings, reviewed layout-only saves and independent apps."
    )

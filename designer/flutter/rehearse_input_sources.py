"""Trace a disposable record caption from inferred text to both installed previews."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_field_target import FIELD, NARROW, RESET, SHARED, field
from rehearse_fields import HINT, LABEL, SAVED, SETTINGS, review, save
from rehearse_reuse import choose
from rehearse_reuse import save as save_layout
from rehearse_visual import MODULE, canvas, click, fixture, pick, safe


def select(page):
    canvas(page)
    button(page, f"Select Field {FIELD}").last.dispatch_event("click")
    expect(button(page, "Edit field")).to_be_enabled()


def sources(page, shared, owner, *, narrow=False):
    # Both caption decisions are local to this input, even when another form
    # exposes a field named title. Check the disabled preview and its explanation.
    leaves = button(page, f"Select Field {FIELD}")
    expect(leaves).to_have_count(2)
    for index, leaf in enumerate((leaves.first, leaves.last), 1):
        overridden = narrow and index == 2
        caption = NARROW if overridden else shared
        expect(field(leaf, caption)).to_be_disabled()
        click(page, f"Preview {index} style sources")
        expect(button(page, "Close")).to_be_enabled()
        shown = safe(page)
        assert f"Selected input · {FIELD}" in shown, shown[-1200:]
        marker = f"Field label · {caption}"
        assert marker in shown, shown[-1200:]
        label = shown.split(marker, 1)[1].split("Field hint ·", 1)[0]
        if overridden:
            assert f"{FIELD} · narrow" in label, label[:400]
            assert f"Inherits {shared} from {owner} · shared" in label, label[:400]
            click(page, "Show all 3 field label sources")
            expect(button(page, "Hide earlier field label sources")).to_be_enabled()
            assert f"{SHARED} from Automatic · shared" in safe(page)
        else:
            assert f"{owner} · shared" in label, label[:400]
            if owner != "Automatic":
                assert f"Inherits {SHARED} from Automatic · shared" in label, label[
                    :400
                ]
        if owner != "Automatic":
            assert f"Field hint · {HINT}" in shown and "Text rows · 3" in shown
        click(page, "Close")
        expect(button(page, "Close")).to_have_count(0)


def trial(browser, root, studio):
    original = fixture(root)
    settings, layout = root / SETTINGS, root / "hug.layout.toml"
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        select(page)
        sources(page, SHARED, "Automatic")
        click(page, "Edit field")
        enter(page, "Field label", LABEL)
        enter(page, "Field hint", HINT)
        pick(page, "Text rows", "3")
        sources(page, LABEL, "Draft")
        assert list(root.iterdir()) == [root / MODULE]
        save(page, review(page, SAVED), "Undo field change")
        assert tomllib.loads(settings.read_text()) == {"create_activity": SAVED}
    saved = settings.read_bytes()
    with visit(browser, root, command) as page:
        select(page)
        sources(page, LABEL, "Saved")
        choose(page, "Field style")
        click(page, "Target filters")
        pick(page, "Width Any", "Narrow")
        expect(button(page, RESET)).to_be_disabled()
        click(page, LABEL)
        enter(page, "Field label", NARROW)
        click(page, "Apply")
        sources(page, LABEL, "Saved", narrow=True)
        click(page, RESET)
        expect(button(page, RESET)).to_be_disabled()
        sources(page, LABEL, "Saved")
        click(page, "Undo")
        sources(page, LABEL, "Saved", narrow=True)
        assert not layout.exists()
        blocks = save_layout(page, layout)
        assert blocks[0]["inputs"] == {FIELD: {"narrow": {"label": NARROW}}}
    with visit(browser, root, command) as page:
        select(page)
        sources(page, LABEL, "Saved", narrow=True)
    assert set(root.iterdir()) == {root / MODULE, settings, layout}
    assert settings.read_bytes() == saved and (root / MODULE).read_bytes() == original


def parent_edit(browser, root, studio, app):
    settings, layout = root / SETTINGS, root / "hug.layout.toml"
    original = (root / MODULE).read_bytes()
    previous = layout.read_bytes()
    new_label = "Work item"
    edited = settings.read_bytes().replace(LABEL.encode(), new_label.encode())
    assert edited != settings.read_bytes()
    settings.write_bytes(edited)

    def independent(narrow):
        # An app can import Python only in a separate copy after studio closes.
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder)
            for path in (settings, layout, root / MODULE):
                if path.exists():
                    (live / path.name).write_bytes(path.read_bytes())
            cmd = [app, "hug", "web", "--no-open", MODULE]
            with visit(browser, live, cmd) as page:
                expect(field(page, new_label)).to_be_enabled()
                requests = []
                page.on(
                    "request",
                    lambda r: requests.append(r.method) if r.method == "POST" else None,
                )
                enter(page, new_label + " (required)", "Draft entry")
                for width in (390, 600, 599, 1100):
                    page.set_viewport_size({"width": width, "height": 1170})
                    caption = NARROW if narrow and width < 600 else new_label
                    box = field(page, caption)
                    expect(box).to_be_enabled()
                    box.click()
                    expect(box).to_have_value("Draft entry")
                assert not requests, requests

    independent(True)
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        select(page)
        sources(page, new_label, "Saved", narrow=True)
        choose(page, "Field style")
        click(page, "Target filters")
        pick(page, "Width Any", "Narrow")
        click(page, RESET)
        sources(page, new_label, "Saved")
        assert layout.read_bytes() == previous
        assert "inputs" not in save_layout(page, layout)[0]
    independent(False)
    assert settings.read_bytes() == edited
    assert (root / MODULE).read_bytes() == original
    assert not (root / "imported").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(browser, Path(directory), args.studio.resolve())
        parent_edit(
            browser, Path(directory), args.studio.resolve(), args.app_launcher.resolve()
        )
    print(
        "Verified automatic, draft, saved and narrow input sources, reset, undo and reopen without importing Python."
    )

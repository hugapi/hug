"""Verify automatic discovery, curated membership and an import-free static screen.

Use the two local launchers from rehearse_visual.py. Every source mutation and
independent app launch is confined to one of this driver's disposable copies.
"""

import argparse
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_nested import LATER, WRITER
from rehearse_visual import (
    EXPORT,
    MODULE,
    READER,
    canvas,
    click,
    exchange,
    fixture,
    pick,
    safe,
)

LATER_ID = MODULE + ":notify_members"
NEW = MODULE + ":make_badge"
ADDED = b"""
def make_badge(name: str) -> str:
    _Path("unexpected-call").touch()
    return name.upper()
"""
HEADING = "Workshop notices"
LAYOUT = "hug.layout.toml"


def switch(page):
    return page.get_by_role("switch", name="Curated membership")


def previews(page, label, shown):
    expect(button(page, "Select " + label)).to_have_count(2 if shown else 0)
    expect(button(page, ("Exclude " if shown else "Restore ") + label)).to_be_enabled()


def save(page, layout, *, members=None, hidden=()):
    before = layout.read_bytes() if layout.exists() else None
    expect(button(page, "Review changes")).to_be_enabled()
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    proposal = review.value.request.post_data_json
    assert proposal["visual"].get("members") == members
    assert proposal["organization"]["hidden"] == list(hidden)
    reply = review.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert (layout.read_bytes() if layout.exists() else None) == before
    with exchange(page, "op", "adaptive_layout") as save_event:
        click(page, "Save changes")
    assert save_event.value.request.post_data_json == {
        **proposal,
        "digest": reply["digest"],
    }
    assert save_event.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    updated = layout.read_bytes()
    doc = tomllib.loads(updated.decode())
    assert doc.get("modules", {}).get(MODULE, {}).get("hidden", []) == list(hidden)
    design = doc["visual"][MODULE]
    assert design.get("members") == members
    assert design["blocks"][0]["text"] == HEADING
    return updated


def stale(browser, command, launch, code, settings, expected):
    # A valid saved layout paired with a later Python revision must never
    # silently open the full inferred app or pick a replacement by resemblance.
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / MODULE
        layout = root / LAYOUT
        source.write_bytes(code)
        layout.write_bytes(settings)
        with visit(browser, root, command) as page:
            expect(button(page, "Refresh project")).to_be_attached()
            assert expected in safe(page), safe(page)[:450]
            expect(button(page, "Run app")).to_have_count(0)
            expect(button(page, "Save changes")).to_have_count(0)
        refused = subprocess.run(
            launch, check=False, cwd=root, text=True, capture_output=True, timeout=10
        )
        assert refused.returncode == 2 and "layout" in refused.stderr
        assert not refused.stdout
        assert source.read_bytes() == code and layout.read_bytes() == settings
        assert set(root.iterdir()) == {source, layout}


def live_copy(browser, launch, code, settings, shown, omitted):
    # Keep execution isolated from the studio project and its import marker.
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / MODULE).write_bytes(code)
        (root / LAYOUT).write_bytes(settings)
        with visit(browser, root, launch) as page:
            page.set_viewport_size({"width": 1480, "height": 1600})
            for form in shown:
                expect(button(page, form)).to_be_enabled()
            for form in omitted:
                expect(button(page, form)).to_have_count(0)
        assert (root / "imported").is_file()
        assert (root / MODULE).read_bytes() == code
        assert (root / LAYOUT).read_bytes() == settings
        assert not (root / "unexpected-call").exists() and not (root / "calls").exists()


def trial(browser, root, studio, app):
    code = fixture(root)
    source = root / MODULE
    layout = root / LAYOUT
    command = [studio, "hug", "design", "--web", "--no-open", MODULE]
    launch = [app, "hug", "web", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        canvas(page)
        expect(switch(page)).not_to_be_checked()
        # Keep all forms on screen as the number of eligible tools grows.
        pick(page, "Layout", "Stack")
        click(page, "Exclude Export Activity")
        click(page, "Add heading")
        enter(page, "Heading text", HEADING)
        automatic = save(page, layout, hidden=[EXPORT])

    renamed = code.replace(b"def export_activity(", b"def distribute(")
    stale(browser, command, launch, renamed, automatic, "Check hidden and groups")
    source.write_bytes(code + LATER)
    live_copy(
        browser,
        launch,
        source.read_bytes(),
        automatic,
        ["Notify Members"],
        ["Export Activity"],
    )
    with visit(browser, root, command) as page:
        canvas(page)
        expect(switch(page)).not_to_be_checked()
        previews(page, "Notify Members", True)
        previews(page, "Export Activity", False)
        click(page, "Restore Export Activity")
        previews(page, "Export Activity", True)
        switch(page).dispatch_event("click")
        expect(switch(page)).to_be_checked()
        click(page, "Exclude Notify Members")
        curated = save(page, layout, members=[WRITER, READER, EXPORT])

    # Exercise inherited sizing separately. Two unselected additions used
    # to switch a three-tool Grid into a Sidebar in both hosts.
    inherited = curated[curated.index(b"[visual.") :]
    assert tomllib.loads(inherited.decode()) == {
        "visual": tomllib.loads(curated.decode())["visual"]
    }
    layout.write_bytes(inherited)
    for candidate in (code, code + LATER + ADDED):
        source.write_bytes(candidate)
        with visit(browser, root, command) as page:
            canvas(page)
            assert "Using Grid" in safe(page)
            previews(page, "Export Activity", True)
        assert set(root.iterdir()) == {source, layout}
        assert layout.read_bytes() == inherited
        live_copy(
            browser,
            launch,
            candidate,
            inherited,
            ["Create Activity", "Export Activity"],
            ["Notify Members", "Make Badge"],
        )
    layout.write_bytes(curated)

    # The old public name has disappeared. The candidates include a private
    # definition, an assignment alias and two similar public replacements.
    for replacement in (
        code.replace(b"def export_activity(", b"def _export_activity("),
        renamed + b"\nexport_activity = distribute\n",
        renamed + b"\ndef share(title: str) -> str:\n    return title\n",
    ):
        stale(
            browser,
            command,
            launch,
            replacement + LATER,
            curated,
            "Review curated members",
        )

    source.write_bytes(code + LATER + ADDED)
    live_copy(
        browser,
        launch,
        source.read_bytes(),
        curated,
        ["Export Activity"],
        ["Notify Members", "Make Badge"],
    )
    with visit(browser, root, command) as page:
        canvas(page)
        expect(switch(page)).to_be_checked()
        previews(page, "Export Activity", True)
        previews(page, "Notify Members", False)
        previews(page, "Make Badge", False)
        switch(page).dispatch_event("click")
        expect(button(page, "Use automatic")).to_be_enabled()
        warning = safe(page)
        assert LATER_ID in warning and NEW in warning
        click(page, "Cancel")
        expect(button(page, "Review changes")).to_be_disabled()
        assert layout.read_bytes() == curated
        switch(page).dispatch_event("click")
        click(page, "Use automatic")
        previews(page, "Make Badge", True)
        previews(page, "Notify Members", True)
        click(page, "Undo")
        expect(switch(page)).to_be_checked()
        previews(page, "Make Badge", False)
        click(page, "Restore Notify Members")
        previews(page, "Notify Members", True)
        restored = save(page, layout, members=[WRITER, READER, EXPORT, LATER_ID])
    live_copy(
        browser,
        launch,
        source.read_bytes(),
        restored,
        ["Notify Members", "Export Activity"],
        ["Make Badge"],
    )

    with visit(browser, root, command) as page:
        canvas(page)
        previews(page, "Notify Members", True)
        previews(page, "Make Badge", False)
        for label in (
            "Notify Members",
            "Export Activity",
            "Activities",
            "Create Activity",
        ):
            click(page, "Exclude " + label)
            expect(button(page, "Restore " + label)).to_be_enabled()
        static = save(page, layout, members=[])

    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1480, "height": 1560})
        expect(switch(page)).to_be_checked()
        expect(button(page, "Select " + HEADING)).to_have_count(2)
        expect(page.get_by_role("textbox")).to_have_count(0)
        previews(page, "Make Badge", False)
    assert set(root.iterdir()) == {source, layout}
    with visit(browser, root, launch) as page:
        expect(page.get_by_role("heading", name=HEADING, exact=True)).to_be_attached()
        expect(page.get_by_role("textbox")).to_have_count(0)
        expect(page.get_by_role("button")).to_have_count(0)
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == code + LATER + ADDED
    assert layout.read_bytes() == static
    # A display-only exclusion never changes the explicitly selected function.
    live_copy(
        browser,
        [*launch[:-1], EXPORT],
        source.read_bytes(),
        static,
        ["Export Activity"],
        ["Create Activity", "Notify Members", "Make Badge"],
    )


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
                Path(directory),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified automatic additions, curated restoration, stale-name refusals and import-free content-only launch."
    )

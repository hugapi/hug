"""Copy a passive inferred journal to a page with independent responsive views."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import (
    HEADING,
    HELP,
    MODULE,
    READER,
    VIEWS,
    click,
    design,
    exchange,
    fixture,
    safe,
)

PAGE = "app.py"
OPEN = "Open page home · app.py"
TABLE = "Title Timestamp Author"


def promote(browser, root, studio):
    source = fixture(root)
    design(browser, root, studio)
    layout = root / "hug.layout.toml"
    saved = root / PAGE
    command = [studio, "hug", "design", "--web", "--no-open"]
    with visit(browser, root, [*command, "."]) as page:
        page.set_viewport_size({"width": 1580, "height": 1640})
        click(page, "Pin form and table")
        with exchange(page, "op", "adaptive_layout"):
            click(page, "Review layout before copying")
        with exchange(page, "op", "adaptive_layout"):
            click(page, "Save changes")
        before = layout.read_bytes()
        blocks = tomllib.loads(before.decode())["visual"][MODULE]["blocks"]
        assert [b.get("target", b.get("text")) for b in blocks] == [
            HEADING,
            HELP,
            READER,
            f"{MODULE}:create_activity",
        ]

        def unchanged():
            assert set(root.iterdir()) == {root / MODULE, layout}
            assert (
                layout.read_bytes() == before and (root / MODULE).read_bytes() == source
            )

        click(page, "Copy form and table to page")
        expect(button(page, "Set up page")).to_be_attached()
        assert "title, author, timestamp" in safe(page)
        click(page, "Set up page")
        with exchange(page, "op", "create") as proposed:
            click(page, "Review Python")
        reply = proposed.value.json()
        assert reply["ok"], reply
        review = reply["result"]
        for warning in (
            "passive snapshot",
            "beginning of the returned list",
            "Opening / automatically calls activities.py:activities",
            "Anyone can see title, author, timestamp",
            "independent copy",
        ):
            assert warning in str(review["review"]), review
        diff = review["diff"]
        assert "refresh_on=create_activity_form.success" in diff
        assert 'columns=["title", "author", "timestamp"]' in diff
        assert "export_activity" not in diff and "_internal" not in diff
        additions = {}
        for line in diff.splitlines(keepends=True):
            if line.startswith("+++ "):
                name = line[4:].strip()
                additions[name] = ""
            elif line.startswith("+"):
                additions[name] += line[1:]
            else:
                assert line.startswith(("--- ", "@@ ")), line
        assert set(additions) == {PAGE, layout.name}
        unchanged()
        with exchange(page, "op", "create") as accepted:
            approve(page)
        assert accepted.value.request.post_data_json["digest"] == review["digest"]
        expect(button(page, OPEN)).to_be_enabled()
        after = before + additions[layout.name].encode()
        settings = tomllib.loads(after.decode())
        assert settings["visual"][MODULE]["results"] == {READER: VIEWS}
        placement = settings["appearance"]["app.py:home/activities"]
        assert placement["columns"] == ["title", "author", "timestamp"]
        assert placement["result"] == VIEWS

        def copied():
            assert set(root.iterdir()) == {root / MODULE, layout, saved}
            assert (root / MODULE).read_bytes() == source
            assert saved.read_bytes() == additions[PAGE].encode()
            assert layout.read_bytes() == after

        copied()
        click(page, "Undo")
        approve(page)
        expect(button(page, "Redo")).to_be_enabled()
        unchanged()
        click(page, "Redo")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        copied()

    with visit(browser, root, [*command, PAGE]) as page:
        page.set_viewport_size({"width": 1630, "height": 1580})
        expect(button(page, OPEN)).to_be_enabled()
        click(page, "Compare page sizes")
        expect(button(page, "Close page preview")).to_be_enabled()
        expect(page.get_by_role("row", name=TABLE)).to_have_count(1)
        expect(page.get_by_role("table")).to_have_count(1)
        preview = safe(page)
        assert (
            HEADING in preview and HELP in preview and "Export Activity" not in preview
        )
        assert "Wide web" in preview and "iPhone" in preview
        click(page, "Close page preview")
    copied()


def independent(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", PAGE]) as page:
        page.set_viewport_size({"width": 1380, "height": 1260})
        expect(button(page, "Refresh")).to_be_attached()
        expect(page.get_by_role("textbox")).to_have_count(2)

        def actions():
            return [
                r.post_data_json["action"]
                for r in page.requests()
                if r.method == "POST"
            ]

        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        assert actions() == ["open", "read"], actions()
        enter(page, "Activity · Title", "Glazing")
        enter(page, "Activity · Author", "Ari")
        with exchange(page, "action", "read") as refresh:
            button(page, "Create Activity").click()
        [row] = refresh.value.json()["rows"]
        title, author, stamp = row
        assert (title, author) == ("Glazing", "Ari") and stamp
        header = page.get_by_role("row", name=TABLE)
        data = page.get_by_role(
            "row", name=f"Title, Glazing Timestamp, {stamp} Author, Ari"
        )
        expect(header).to_be_attached()
        expect(data).to_have_count(1)
        page.set_viewport_size({"width": 390, "height": 1270})
        expect(page.get_by_role("table")).to_have_count(0)
        narrow = safe(page)
        assert (
            narrow.index("Title, Glazing")
            < narrow.index("Author, Ari")
            < narrow.index(stamp)
        )
        page.set_viewport_size({"width": 1380, "height": 1260})
        expect(header).to_be_attached()
        expect(data).to_have_count(1)
        assert actions() == ["open", "read", "submit", "read"], actions()
    assert (root / "calls").read_bytes() == b"saved\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    if not __debug__:
        parser.error("Enable assertions.")
    launcher = parser.parse_args().studio.resolve()
    with (
        tempfile.TemporaryDirectory() as temp,
        sync_playwright() as pw,
        pw.chromium.launch() as browser,
    ):
        root = Path(temp)
        promote(browser, root, launcher)
        independent(browser, root, launcher.with_name("app-only"))
    print("Verified table and cards, two-file history, inert reopen and one refresh.")

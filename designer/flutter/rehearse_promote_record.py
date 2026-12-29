"""Promote explicitly connected record inputs, including generated output fields."""

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_promotion import approve
from rehearse_visual import MODULE, click, exchange, fixture, safe


def exercise(root, studio, browser):
    data = fixture(root) + b"\n\nhug.refresh(activities, after=create_activity)\n"
    (root / MODULE).write_bytes(data)
    layout = root / "hug.layout.toml"
    saved = root / "app.py"
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        page.set_viewport_size({"width": 1500, "height": 1600})
        click(page, "Exclude Export Activity")
        click(page, "Add heading")
        enter(page, "Heading text", "Workshop journal")
        click(page, "Pin form and table")
        expect(button(page, "Review layout before copying")).to_be_enabled()
        click(page, "Undo")
        expect(button(page, "Pin form and table")).to_be_enabled()
        click(page, "Redo")
        with exchange(page, "op", "adaptive_layout"):
            click(page, "Review layout before copying")
        assert set(root.iterdir()) == {root / MODULE}
        with exchange(page, "op", "adaptive_layout"):
            click(page, "Save changes")
        settings = layout.read_bytes()
        parsed = tomllib.loads(settings.decode())
        assert [
            block.get("target") for block in parsed["visual"][MODULE]["blocks"]
        ] == [None, "activities.py:create_activity", "activities.py:activities"]
        assert not saved.exists()
        click(page, "Copy form and table to page")
        expect(button(page, "Set up page")).to_be_attached()
        assert "title, author, timestamp" in safe(page)
        click(page, "Set up page")
        with exchange(page, "op", "create") as reviewed:
            click(page, "Review Python")
        response = reviewed.value.json()
        assert response["ok"], response
        diff = response["result"]["diff"]
        assert "refresh_on=create_activity_form.success" in diff
        assert 'columns=["title", "author", "timestamp"]' in diff
        assert "export_activity" not in diff and "_internal" not in diff
        assert set(root.iterdir()) == {root / MODULE, layout}
        with exchange(page, "op", "create") as committed:
            approve(page)
        assert committed.value.json()["ok"]
        exact = "".join(
            line[1:]
            for line in diff.splitlines(keepends=True)[3:]
            if line.startswith("+")
        )
        assert saved.read_text() == exact
    assert set(root.iterdir()) == {root / MODULE, layout, saved}
    with visit(
        browser,
        root,
        [studio.with_name("app-only"), "hug", "web", "--no-open", saved.name],
    ) as page:
        expect(button(page, "Refresh")).to_be_attached()
        expect(page.get_by_role("textbox")).to_have_count(2)
        actions = []
        page.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        enter(page, "Activity · Title", "Glazing")
        enter(page, "Activity · Author", "Ari")
        with exchange(page, "action", "read"):
            button(page, "Create Activity").click()
        expect(
            page.get_by_role(
                "group",
                name=re.compile(
                    r"Activities Title Glazing Author Ari Timestamp \d{4}-"
                ),
            )
        ).to_be_attached()
        safe(page)
        assert actions == ["submit", "read"], actions
    assert (root / "calls").read_bytes() == b"saved\n"
    assert (root / MODULE).read_bytes() == data and layout.read_bytes() == settings


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as pw,
        pw.chromium.launch() as browser,
    ):
        exercise(Path(tmp), parser.parse_args().studio.resolve(), browser)
    print("Record form and timestamp table verified with a single write and refresh.")

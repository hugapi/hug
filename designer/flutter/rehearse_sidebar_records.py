"""Verify search of generated column captions without invoking a manual reader."""

import argparse
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import visit
from rehearse_sidebar import search
from rehearse_visual import MODULE, fixture


def exercise(browser, root, editor, runtime):
    original = fixture(root).decode()
    source = (
        original.replace("timestamp: datetime", "recorded_at: datetime")
        + """

def archive() -> list[Activity]:
    _Path("called").touch()
    return list(_activities)
"""
    )
    (root / MODULE).write_text(source)
    config = root / "hug.layout.toml"
    settings = '[modules."activities.py"]\nlayout="sidebar"\n'
    settings += """[visual."activities.py"]
version=1
[visual."activities.py".results."activities.py:activities".narrow]
kind="cards"
fields=["title"]
title="title"
"""
    config.write_text(settings)
    for start, verb, panes in ((editor, "design", 2), (runtime, "web", 1)):
        command = [start, "hug", verb, "--no-open", MODULE]
        if verb == "design":
            command.insert(3, "--web")
        with visit(browser, root, command) as page:
            actions = []
            page.on(
                "request",
                lambda r, actions=actions, verb=verb: (
                    actions.append(r.post_data_json["action"])
                    if verb == "web" and r.method == "POST"
                    else None
                ),
            )
            page.set_viewport_size({"width": 1650, "height": 1390})
            expect(
                page.get_by_role("textbox", name="Search tools", exact=True)
            ).to_have_count(panes)
            for title in ("Activities activities", "Archive archive"):
                expect(
                    page.get_by_role("button", name=title, exact=True)
                ).to_have_count(panes)
            # Both list functions share the same schema. Only the passive
            # snapshot is a table, and the generated field is absent on input.
            for pane in range(panes):
                search(page, pane, "recorded at")
            for title in ("Activities activities", "Archive archive"):
                expect(
                    page.get_by_role("button", name=title, exact=True)
                ).to_have_count(1 if title.startswith("Activities") else 0)
            assert actions == ([] if verb == "design" else ["open"]), actions
            if verb == "web":
                for width in (390, 1200):
                    page.set_viewport_size({"width": width, "height": 1300})
                    expect(
                        page.get_by_role(
                            "button", name="Activities activities", exact=True
                        )
                    ).to_have_count(int(width == 1200))
                assert actions == ["open"]
            # Opening the first table deliberately is distinct from filtering
            # the sidebar. A simulated placement never requests live records.
            with_read = (
                page.expect_request(
                    lambda r: (
                        r.method == "POST" and r.post_data_json.get("action") == "read"
                    )
                )
                if verb == "web"
                else nullcontext()
            )
            with with_read:
                page.get_by_role(
                    "button", name="Activities activities", exact=True
                ).first.click()
            for pane in range(panes):
                search(page, pane, "private-example")
            expect(page.get_by_text("No matching tools", exact=True)).to_have_count(
                panes
            )
            assert (root / "imported").exists() == (verb == "web")
            assert not (root / "called").exists() and not (root / "calls").exists()
            assert actions == ([] if verb == "design" else ["open", "read"]), actions
            assert (
                config.read_text() == settings and (root / MODULE).read_text() == source
            )
            print("Verified", verb, "caption search without dispatch", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        exercise(
            browser,
            Path(directory),
            args.launcher.resolve(),
            args.app_launcher.resolve(),
        )

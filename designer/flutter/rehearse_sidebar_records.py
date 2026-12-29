"""Verify search of generated column captions without invoking a manual reader."""

import argparse
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_sidebar import search
from rehearse_visual import MODULE, compare, fixture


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
            if verb == "design":
                compare(page)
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


def timing(browser, root, editor, runtime, *, declared):
    root.mkdir()
    source = fixture(root).decode()
    if declared:
        source = source.replace(
            "    return _activities",
            '    with _Path("reads").open("a") as f:\n        f.write("R")\n    return list(_activities)',
        )
        source += "\n\nhug.refresh(activities, after=create_activity)\n"
        message = "App calls reader when shown"
    else:
        # Static discovery cannot establish the runtime identity of list().
        # The trusted app can prove it without invoking the reader.
        source = source.replace("list[Activity] = []", "list[Activity] = list()")
        message = "No refresh link detected"
    (root / MODULE).write_text(source)
    config = root / "hug.layout.toml"
    settings = '[modules."activities.py"]\nlayout="sidebar"\n'
    config.write_text(settings)
    reader = "Activities activities"
    writer = "Create Activity create_activity"
    with visit(
        browser, root, [editor, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        page.set_viewport_size({"width": 1650, "height": 1390})
        compare(page)
        button(page, reader).first.click()
        panes = button(page, "Select Activities result")
        expect(panes).to_have_count(2)
        for pane in panes.all():
            assert "Sample result · " + message in pane.aria_snapshot(), (
                pane.aria_snapshot()
            )
        expect(button(page, "Review changes")).to_be_disabled()
    assert set(root.iterdir()) == {config, root / MODULE}
    reads = root / "reads"
    with visit(browser, root, [runtime, "hug", "web", "--no-open", MODULE]) as page:
        actions = []
        page.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        expect(button(page, reader)).to_be_attached()
        assert not reads.exists() and "read" not in actions
        for n in (1, 2):
            with page.expect_response(
                lambda response: (
                    response.request.method == "POST"
                    and response.request.post_data_json.get("action") == "read"
                )
            ) as reply:
                button(page, reader).click()
            assert reply.value.ok
            expect(button(page, "Refresh")).to_be_enabled()
            assert actions.count("read") == n, actions
            if declared:
                assert reads.read_text() == "R" * n
            else:
                assert not reads.exists()
            button(page, writer).click()
            expect(button(page, "Refresh")).to_have_count(0)
        assert all(action in ("open", "read") for action in actions), actions
    assert not (root / "calls").exists()
    assert config.read_text() == settings and (root / MODULE).read_text() == source
    print("Verified deferred reads on two reveals", message, flush=True)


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
        for declared in (True, False):
            timing(
                browser,
                Path(directory) / str(declared),
                args.launcher.resolve(),
                args.app_launcher.resolve(),
                declared=declared,
            )
        root = Path(directory) / "caption"
        root.mkdir()
        exercise(
            browser,
            root,
            args.launcher.resolve(),
            args.app_launcher.resolve(),
        )

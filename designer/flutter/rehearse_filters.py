"""Verify linked choice filters in the records workshop.

Run with the two local launchers from rehearse_visual.py. The disposable
workshop follows docs/records.md with a non-first default and a reader log.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, compare, exchange, pick, safe
from rehearse_workshop import MODULE, READER, WRITER, fixture

FILTER = "Station · Recent"
APPLY = "Apply filters · Recent"
BENCH = "Repair handle"
LATHE = "Inspect belt"
READ = """def recent(*, station: Literal["Bench", "All", "Lathe"] = "All") -> list[Task]:
    with _Path("reads").open("a") as calls:
        print(station, file=calls)
    where = {} if station == "All" else {"station": station}
    return list(_tasks.recent(where=where).items)
"""


def workshop(root):
    template = fixture(root).decode("utf-8")
    start = template.index("def recent()")
    end = template.index("hug.refresh(", start)
    source = (template[:start] + READ + "\n\n" + template[end:]).encode("utf-8")
    (root / MODULE).write_bytes(source)
    return source


def inert(page):
    compare(page)
    expect(button(page, "Select Recent result")).to_have_count(2)
    for pane in button(page, "Select Recent result").all():
        expect(button(pane, FILTER + " All")).to_be_disabled()
        expect(button(pane, APPLY)).to_be_disabled()
        expect(button(pane, "Recent")).to_have_count(0)
    expect(button(page, "Select Field station")).to_have_count(0)


def design(page, root):
    page.set_viewport_size({"width": 1580, "height": 1720})
    inert(page)
    click(page, "Exclude Record")
    expect(button(page, APPLY)).to_have_count(0)
    expect(button(page, "Select Field station")).to_have_count(2)
    click(page, "Undo")
    inert(page)
    click(page, "Recent Result")
    click(page, "Table")
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Review changes")
    request = event.value.request.post_data_json
    reply = event.value.json()["result"]
    shape = reply["adaptive"]["visual"]["results"][READER]
    assert shape["after"] == [WRITER]
    assert shape["filters"] == [
        {
            "name": "station",
            "label": "Station",
            "choices": ["Bench", "All", "Lathe"],
            "selected": 1,
        }
    ]
    assert request["visual"]["results"] == {READER: {"shared": {"kind": "table"}}}
    expect(button(page, "Save changes")).to_be_enabled()
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {**request, "digest": reply["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    inert(page)
    layout = root / "hug.layout.toml"
    assert set(root.iterdir()) == {root / MODULE, layout}
    assert b"filters" not in layout.read_bytes()
    return layout.read_bytes()


def read_after(page, action, station):
    with exchange(page, "action", "read") as event:
        button(page, action).click()
    read = event.value
    assert read.request.post_data_json == {
        "action": "read",
        "id": "recent",
        "filters": {"station": station},
    }
    return read, [row[0] for row in read.json()["rows"]]


def invalid_choice(page, address, log):
    # Replace only the selected value on one otherwise ordinary refresh at
    # this fixture's local endpoint. The reader must never see the invalid choice.
    def invalid(route):
        message = route.request.post_data_json
        assert message["action"] == "read" and message["filters"] == {
            "station": "Lathe"
        }
        route.fallback(
            post_data=json.dumps({**message, "filters": {"station": "Unknown"}})
        )

    before = log.read_bytes()
    page.route(address, invalid, times=1)
    with exchange(page, "action", "read") as refused:
        button(page, "Refresh").click()
    assert "error" in refused.value.json()
    expect(
        page.get_by_role("group", name="Recent Could not read entries. Try refreshing.")
    ).to_be_attached()
    assert log.read_bytes() == before


def live(page, root):
    page.set_viewport_size({"width": 1400, "height": 1370})
    expect(button(page, FILTER + " All")).to_be_enabled()
    expect(button(page, APPLY)).to_be_disabled()
    expect(page.get_by_role("group", name="Recent No entries yet.")).to_be_attached()
    log = root / "reads"
    assert log.read_text().splitlines() == ["All"]
    actions = []
    page.on(
        "request",
        lambda req: (
            actions.append(req.post_data_json["action"])
            if req.method == "POST"
            else None
        ),
    )
    pick(page, FILTER, "Lathe")
    expect(button(page, APPLY)).to_be_enabled()
    enter(page, "Title (required)", BENCH)
    pick(page, "Task · Station", "Bench")
    assert not actions
    _, names = read_after(page, "Record", "All")
    assert names == [BENCH]
    expect(button(page, FILTER + " Lathe")).to_be_enabled()
    _, names = read_after(page, APPLY, "Lathe")
    assert not names
    expect(button(page, APPLY)).to_be_disabled()

    pick(page, FILTER, "Bench")
    enter(page, "Title (required)", LATHE)
    pick(page, "Task · Station", "Lathe")
    latest, names = read_after(page, "Record", "Lathe")
    assert names == [LATHE]
    expect(page.get_by_role("row", name="Title, " + LATHE)).to_have_count(1)
    expect(button(page, FILTER + " Bench")).to_be_enabled()
    expect(button(page, APPLY)).to_be_enabled()
    invalid_choice(page, latest.url, log)
    _, names = read_after(page, APPLY, "Bench")
    assert names == [BENCH]
    expect(page.get_by_role("row", name="Title, " + BENCH)).to_have_count(1)
    expect(page.get_by_role("row", name="Title, " + LATHE)).to_have_count(0)
    safe(page)
    assert log.read_text().splitlines() == ["All", "All", "Lathe", "Lathe", "Bench"]
    assert actions == ["submit", "read", "read", "submit", "read", "read", "read"]


def trial(browser, root, studio, app):
    source = workshop(root)
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", MODULE]
    ) as page:
        saved = design(page, root)
    assert set(root.iterdir()) == {root / MODULE, root / "hug.layout.toml"}
    assert (root / MODULE).read_bytes() == source
    command = [app, "hug", "web", "--flutter", "--no-open", MODULE]
    with visit(browser, root, command) as page:
        live(page, root)
    with visit(browser, root, command) as page:
        expect(button(page, FILTER + " All")).to_be_enabled()
        for name in [BENCH, LATHE]:
            expect(page.get_by_role("row", name="Title, " + name)).to_have_count(1)
        expect(page.get_by_role("table").get_by_role("row")).to_have_count(3)
    assert (root / "reads").read_text().splitlines() == [
        "All",
        "All",
        "Lathe",
        "Lathe",
        "Bench",
        "All",
    ]
    assert (root / MODULE).read_bytes() == source
    assert (root / "hug.layout.toml").read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as project, sync_playwright() as client:
        browser = client.chromium.launch()
        try:
            trial(
                browser,
                Path(project),
                args.studio.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()
    print(
        "Verified inert workshop filters, visible writer fallback, saved table, applied and draft choices, rejected input, recovery and both persisted tasks."
    )

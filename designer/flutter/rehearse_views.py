"""Five presentations of the same fictional records in two local installations.

Use the two launcher wrappers described by rehearse_visual.py. The rehearsal
only works on a fresh temporary fixture and never submits its writer.
"""

import argparse
import json
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick, safe

MODULE = "inventory.py"
VIEWS = {
    "bars": {"kind": "chart", "metric": "amount", "title": "title"},
    "totals": {"kind": "summary", "metric": "amount"},
    "schedule": {"kind": "calendar", "time": "day"},
    "details": {"kind": "selection", "title": "title"},
    "labels": {"kind": "json", "fields": ["title"]},
}
SOURCE = b"""from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

Path("imported").touch()


@dataclass
class Adjustment:
    title: str
    amount: float
    day: date
    _internal: str = field(default="private-example", init=False)


_changes: list[Adjustment] = [
    Adjustment("Brass", 0.1, date(2026, 4, 3)),
    Adjustment("Copper", 0.2, date(2026, 4, 7)),
    Adjustment("Zinc", -0.45, date(2026, 4, 7)),
]


def add(adjustment: Adjustment):
    Path("written").touch()
    _changes.append(adjustment)
""" + b"".join(
    f"\n\ndef {name}() -> list[Adjustment]:\n    return _changes\n".encode()
    for name in VIEWS
)


def select(page, name):
    click(page, name.capitalize() + " Result")
    expect(page.get_by_role("checkbox", name="Shared")).to_be_checked()
    expect(button(page, "Reset Shared")).to_have_count(0)


def arrange(page):
    page.set_viewport_size({"width": 1480, "height": 1310})
    expect(button(page, "Close canvas")).to_be_attached()
    pick(page, "Layout", "Stack")
    select(page, "bars")
    click(page, "Chart")
    click(page, "amount")
    pick(page, "Title field", "title")
    expect(button(page, "Title field title")).to_be_attached()
    select(page, "totals")
    click(page, "Summary")
    pick(page, "Numeric field", "amount")
    expect(button(page, "Numeric field amount")).to_be_attached()
    select(page, "schedule")
    click(page, "Calendar")
    click(page, "day")
    expect(button(page, "Date field day")).to_be_attached()
    select(page, "details")
    click(page, "Selection")
    click(page, "title")
    expect(button(page, "Title field title")).to_be_attached()
    select(page, "labels")
    click(page, "JSON")
    click(page, "Hide amount")
    click(page, "Hide day")
    expect(button(page, "Chart")).to_be_disabled()
    expect(button(page, "Calendar")).to_be_disabled()
    assert "Copper" not in safe(page)


def reject_mismatch(page, target, invalid):
    # Simulate stale client metadata on this one review. Keep the browser's
    # ordinary same-origin route, credentials, transport and Rust validation.
    def mismatch(route):
        payload = route.request.post_data_json
        assert payload["op"] == "adaptive_layout" and "digest" not in payload
        payload["visual"]["results"][f"{MODULE}:{target}"]["shared"] = invalid
        route.fallback(post_data=json.dumps(payload))

    page.route(page.url.partition("#")[0] + "api", mismatch, times=1)
    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    denied = review.value.json()
    assert (
        review.value.status == 409
        and denied["ok"] is False
        and f"{MODULE}:{target}" in denied["error"]
    ), denied.get("error")
    assert "digest" not in denied and denied["error"]
    expect(
        page.locator("flt-semantics").get_by_text(denied["error"], exact=True)
    ).to_be_attached()
    expect(button(page, "Save changes")).to_have_count(0)


def design(page, root):
    arrange(page)
    for reader, invalid in [
        ("bars", {"kind": "chart", "metric": "title"}),
        ("totals", {"kind": "summary", "metric": "amount", "fields": ["title"]}),
        ("schedule", {"kind": "calendar", "time": "amount"}),
        ("details", {"kind": "selection"}),
        ("labels", {"kind": "json", "fields": ["title", "_internal"]}),
    ]:
        reject_mismatch(page, reader, invalid)
        assert set(root.iterdir()) == {root / MODULE}

    with exchange(page, "op", "adaptive_layout") as review:
        click(page, "Review changes")
    submitted = review.value.request.post_data_json
    expected = {f"{MODULE}:{name}": {"shared": view} for name, view in VIEWS.items()}
    assert submitted["visual"]["results"] == expected
    reply = review.value.json()["result"]
    expect(button(page, "Save changes")).to_be_enabled()
    assert "Copper" not in safe(page)
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as save:
        click(page, "Save changes")
    assert save.value.request.post_data_json == {**submitted, "digest": reply["digest"]}
    assert save.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    layout = (root / "hug.layout.toml").read_bytes()
    assert tomllib.loads(layout.decode())["visual"][MODULE]["results"] == expected
    assert not (root / "imported").exists()
    return layout


def verify(page, root):
    page.set_viewport_size({"width": 1280, "height": 2900})
    expect(page.get_by_role("button", name="Choose a record")).to_be_attached()
    expect(
        page.get_by_role(
            "group", name="Totals 3 records on this page Amount total · -0.15"
        )
    ).to_be_attached()
    labels = page.get_by_role(
        "group", name="Labels JSON of this page’s display strings"
    )
    rows = [{"title": name} for name in ("Zinc", "Copper", "Brass")]
    expect(labels.get_by_text(json.dumps(rows, indent=2), exact=True)).to_be_attached()
    assert (root / "imported").exists()
    content = safe(page)
    assert "Zinc, Amount, -0.45" in content and "Brass, Amount, 0.1" in content
    assert "Bars 3 records on this page Amount · Zero at center" in content
    local = []
    page.on(
        "request",
        lambda req: local.append(req.method) if req.method == "POST" else None,
    )
    pick(page, "Choose a record", "2 · Copper")
    expect(button(page, "Clear selection")).to_be_attached()
    details = page.get_by_role("button", name="2 · Copper Title, Copper")
    expect(details).to_be_attached()
    assert "Amount 0.2 Day 2026-04-07" in details.aria_snapshot()
    click(page, "Clear selection")
    expect(button(page, "Clear selection")).to_have_count(0)
    expect(page.get_by_role("button", name="Choose a record")).to_be_attached()
    expect(details).to_have_count(0)
    banner = page.get_by_role("banner")
    assert "Title Zinc Amount -0.45 Title Copper Amount 0.2" in banner.aria_snapshot()
    click(page, "Friday, April 3, 2026, 1 record")
    expect(page.get_by_role("banner", name="Day, 2026-04-03")).to_be_attached()
    calendar = banner.aria_snapshot()
    assert "Title Brass Amount 0.1" in calendar
    assert "Zinc" not in calendar and "Copper" not in calendar
    safe(page)
    assert not local and not (root / "written").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                layout = design(page, root)
            assert (root / MODULE).read_bytes() == SOURCE
            with visit(
                browser,
                root,
                [
                    args.app_launcher.resolve(),
                    "hug",
                    "web",
                    "--flutter",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                verify(page, root)
            assert (root / MODULE).read_bytes() == SOURCE
            assert (root / "hug.layout.toml").read_bytes() == layout
        finally:
            browser.close()
    print(
        "Verified invalid role refusals, chart, summary, calendar, local selection and projected JSON."
    )


if __name__ == "__main__":
    main()

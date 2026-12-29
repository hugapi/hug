"""Use a record presentation across two independent data sources."""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, safe

MODULE = "parts.py"
STOCK = "parts.py:stock"
RESERVED = "parts.py:reserved"
SOURCE = b"""from dataclasses import dataclass
from pathlib import Path
import hug


def _log(event):
    with Path("trace").open("a") as stream:
        print(event, file=stream)


_log("import")


@dataclass
class Part:
    label: str
    units: int
    shelf: str


def store(label: str):
    _log("write")


def stock() -> list[Part]:
    _log("stock")
    return [Part("Hinge", 7, "Cabinet")]


def reserved() -> list[Part]:
    _log("reserved")
    return [Part("Latch", 3, "Locker")]


hug.refresh(stock, after=store)
hug.refresh(reserved, after=store)
"""
LAYOUT = b"""# Keep my inventory note
[modules."parts.py"]
layout = "stack"

[visual."parts.py"]
version = 1
results = {"parts.py:stock" = {shared = {kind = "table", fields = ["label", "units"], search = true}}}
"""


def open_editor(root, browser, studio):
    return visit(browser, root, [studio, "hug", "design", "--web", "--no-open", MODULE])


def review(page, layout):
    previous = layout.read_bytes()
    with exchange(page, "op", "adaptive_layout") as draft:
        click(page, "Review changes")
    diff = draft.value.json()["result"]["diff"]
    assert "result_sources" in diff
    assert "Hinge" not in safe(page) and "Latch" not in safe(page)
    assert layout.read_bytes() == previous
    with exchange(page, "op", "adaptive_layout") as saved:
        click(page, "Save changes")
    assert saved.value.json()["result"]["saved"]
    assert layout.read_bytes().startswith(b"# Keep my inventory note")
    return tomllib.loads(layout.read_text())["visual"][MODULE]


def mapping(page, owner):
    for index in (1, 2):
        click(page, f"Preview {index} style sources")
        expect(button(page, "Close")).to_be_enabled()
        shown = safe(page)
        for line in (
            "Result view · Table",
            "Field selection · label, units",
            "Local search · Yes",
        ):
            assert (
                line in shown and f"{owner} · shared" in shown.split(line, 1)[1][:120]
            ), shown[-1500:]
        assert ("Uses the view from parts.py:stock" in shown) == (owner == STOCK)
        assert not any(
            text in shown for text in ("Latch", "Locker", "Cabinet", "Hinge")
        )
        click(page, "Close")


def design(root, browser, studio, detach):
    layout = root / "hug.layout.toml"
    with open_editor(root, browser, studio) as page:
        page.set_viewport_size({"width": 1500, "height": 1720})
        expect(button(page, "Close canvas")).to_be_attached()
        click(page, "Reserved Result")
        if not detach:
            click(page, "Use another result view")
            click(page, "Follow stock")
            click(page, "Undo")
            expect(button(page, "Use another result view")).to_be_attached()
            click(page, "Redo")
        mapping(page, STOCK)
        click(page, "Edit view on stock")
        expect(
            page.locator("flt-semantics").get_by_text(
                "View changes also apply to", exact=True
            )
        ).to_be_attached()
        click(page, "Show result reserved")
        if detach:
            click(page, "Detach and keep appearance")
            mapping(page, "This result")
            expect(button(page, "Use another result view")).to_be_attached()
        settings = review(page, layout)
        if detach:
            assert "result_sources" not in settings
            assert settings["results"][RESERVED] == settings["results"][STOCK]
        else:
            assert settings["result_sources"] == {RESERVED: STOCK}
            assert list(settings["results"]) == [STOCK]
    assert set(root.iterdir()) == {layout, root / MODULE}
    assert (root / MODULE).read_bytes() == SOURCE


def run(browser, app, data):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        (root / "hug.layout.toml").write_bytes(data)
        with visit(browser, root, [app, "hug", "web", "--no-open", MODULE]) as page:
            page.set_viewport_size({"width": 1300, "height": 1450})
            first = page.get_by_role("row", name="Label, Hinge Units, 7")
            second = page.get_by_role("row", name="Label, Latch Units, 3")
            expect(first).to_be_attached()
            expect(second).to_be_attached()
            assert all(s not in safe(page) for s in ["Cabinet", "Locker"])
            calls = []
            page.on(
                "request",
                lambda r: calls.append(r.method) if r.method == "POST" else None,
            )
            query = page.get_by_role("textbox", name="Search this page").first
            query.click()
            query.fill("Latch")
            expect(first).to_have_count(0)
            expect(second).to_be_attached()
            expect(
                page.get_by_role("group", name="No matches on this page.")
            ).to_be_attached()
            click(page, "Clear search")
            expect(first).to_be_attached()
            assert not calls
        assert sorted((root / "trace").read_text().splitlines()) == [
            "import",
            "reserved",
            "stock",
        ]


def repair(saved, browser, studio):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        changed = SOURCE.replace(
            b"def reserved() -> list[Part]:",
            b"@dataclass\nclass Shipment:\n    location: str\n\ndef reserved() -> list[Shipment]:",
        )
        (root / MODULE).write_bytes(changed)
        layout = root / "hug.layout.toml"
        layout.write_bytes(saved)
        with open_editor(root, browser, studio) as page:
            page.set_viewport_size({"width": 1500, "height": 1720})
            expect(
                page.locator("flt-semantics").get_by_text(
                    "These readers can no longer share a view.", exact=False
                )
            ).to_be_attached()
            assert layout.read_bytes() == saved
            settings = review(page, layout)
            assert "result_sources" not in settings
            assert (
                settings["results"]
                == tomllib.loads(LAYOUT.decode())["visual"][MODULE]["results"]
            )
        assert not (root / "trace").exists()
        assert (root / MODULE).read_bytes() == changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    studio = args.launcher.resolve()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        layout = root / "hug.layout.toml"
        layout.write_bytes(LAYOUT)
        try:
            for detach in (False, True):
                design(root, browser, studio, detach)
                saved = layout.read_bytes()
                run(browser, args.app_launcher.resolve(), saved)
                if not detach:
                    repair(saved, browser, studio)
        finally:
            browser.close()
    print(
        "Verified linked and detached views, independent rows and search, exact reads and schema repair."
    )


if __name__ == "__main__":
    main()

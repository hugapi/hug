"""Edit module membership, then exercise a reviewed picker in Chromium."""

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_project_browser import FILE, approved_files, fixture, launch, snapshot
from rehearse_visual import click, exchange

EXTRA = "pkg/nested_extra/rates.py"
LAYOUT = "hug.layout.toml"


def edit(page):
    click(page, "Edit layout")
    page.get_by_role(
        "button", name=re.compile("Modules in this interface")
    ).first.dispatch_event("click")
    expect(page.get_by_role("checkbox", name=EXTRA)).to_be_attached()


def save(page, expected):
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Review layout")
    action = event.value.request.post_data_json
    assert action["module_selection"] == expected, action
    review = event.value.json()["result"]
    assert LAYOUT in review["diff"]
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Save layout")
    assert event.value.request.post_data_json == {**action, "digest": review["digest"]}
    assert event.value.json()["result"]["saved"]
    expect(button(page, "Edit layout")).to_be_enabled()


def trial(browser, launcher):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        original = fixture(root, False)
        command = [launcher, "hug", "design", "--web", "--no-open", "."]
        settings = root / LAYOUT
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1240, "height": 1160})
            edit(page)
            page.get_by_role("checkbox", name=EXTRA).dispatch_event("click")
            save(page, {"included_modules": None, "excluded_modules": [EXTRA]})
            after = settings.read_bytes()
            assert tomllib.loads(after.decode())["project"]["excluded_modules"] == [
                EXTRA
            ]
            assert snapshot(root) == {**original, Path(LAYOUT): after}
            with exchange(page, "op", "adaptive_undo"):
                click(page, "Review undo")
            with exchange(page, "op", "adaptive_undo"):
                click(page, "Undo layout")
            assert snapshot(root) == original
            with exchange(page, "op", "adaptive_undo"):
                click(page, "Review redo")
            with exchange(page, "op", "adaptive_undo"):
                click(page, "Redo layout")
            assert settings.read_bytes() == after
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1240, "height": 1160})
            edit(page)
            expect(page.get_by_role("checkbox", name=EXTRA)).not_to_be_checked()
            page.get_by_role(
                "switch", name=re.compile("Only selected modules")
            ).dispatch_event("click")
            available = sorted(
                [str(p) for p in original if p.suffix == ".py" and str(p) != EXTRA]
            )
            save(page, {"included_modules": available, "excluded_modules": []})
            project = tomllib.loads(settings.read_text())["project"]
            assert (
                project["included_modules"] == available
                and "excluded_modules" not in project
            )
        (root / "future.py").write_bytes(original[Path(FILE)])
        expected = snapshot(root)
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1240, "height": 1160})
            launch(page, "", root, expected, restricted=True)
            assert snapshot(root) == approved_files(expected, 1)
        print(
            "Reviewed exclusion, undo, redo, curated reopen, new module, restricted search and one trusted activation."
        )


def select_package(page):
    click(page, "Packages and modules (1)")
    with exchange(page, "op", "adaptive_scope"):
        click(page, "pkg")
    expect(page.get_by_role("heading", name="pkg", exact=True)).to_be_attached()


def package_trial(browser, launcher):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        original = fixture(root, False)
        settings = root / LAYOUT
        command = [launcher, "hug", "design", "--web", "--no-open", "."]
        for restore in (False, True):
            with visit(browser, root, command) as page:
                page.set_viewport_size({"width": 1240, "height": 1160})
                select_package(page)
                edit(page)
                if restore:
                    click(page, "Reset module choices")
                else:
                    page.get_by_role("checkbox", name=EXTRA).dispatch_event("click")
                save(
                    page,
                    {
                        "included_modules": None,
                        "excluded_modules": [] if restore else [EXTRA],
                    },
                )
                config = tomllib.loads(settings.read_text())
                assert "excluded_modules" not in config["project"]
                if restore:
                    assert settings.read_bytes() == original[Path(LAYOUT)]
                else:
                    assert config["packages"]["pkg"]["excluded_modules"] == [EXTRA]
                expected = {**original, Path(LAYOUT): settings.read_bytes()}
                if restore:
                    assert snapshot(root) == approved_files(expected, 1)
                else:
                    assert snapshot(root) == expected
                    launch(page, "pkg", root, expected, restricted=True)
                    assert snapshot(root) == approved_files(expected, 1)
        print(
            "Package picker exclusion, reviewed activation and byte-exact automatic reset passed."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            launcher = parser.parse_args().launcher.resolve()
            package_trial(browser, launcher)
            trial(browser, launcher)
        finally:
            browser.close()

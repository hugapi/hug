"""Open the installed project and package browsers through hug studio.

Pass a studio launcher accepting 'hug design ...' as in rehearse.py. Review
a module inside the picker, then cancel. No fixture code should run.
"""

import argparse
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange

MARK = """from pathlib import Path as _Path
_Path(__file__).with_suffix('.imported').touch()
"""
SOURCE = '''
def quote(weight: int) -> int:
    """Calculate postage for {area}."""
    _Path(__file__).with_suffix('.called').touch()
    return weight * 2
'''
MODULE = "pkg.nested.rates"
SIBLING = "pkg.nested_extra.rates"
FILE = "pkg/nested/rates.py"


def snapshot(root):
    return {f.relative_to(root): f.read_bytes() for f in root.rglob("*") if f.is_file()}


def fixture(root, deferred):
    for directory in ("pkg", "pkg/nested", "pkg/nested_extra"):
        folder = root / directory
        folder.mkdir()
        (folder / "__init__.py").write_text(MARK)
        if directory != "pkg":
            (folder / "rates.py").write_text(MARK + SOURCE.format(area=folder.name))
    if deferred:
        # Pass the full-discovery threshold without adding more search hits.
        (root / "archive").mkdir()
        for i in range(257):
            (root / "archive" / f"entry{i}.py").write_text(MARK)
    return snapshot(root)


def review(page, package):
    click(page, "Run package browser" if package else "Run project browser")
    with exchange(page, "op", "project_browser_review") as event:
        click(page, "Browser")
    assert event.value.request.post_data_json == {
        "op": "project_browser_review",
        "package": package,
        "surface": "flutter_web",
    }
    result = event.value.json()["result"]
    assert result["name"] == result["target"] == (package or "Project")
    assert result["kind"] == "flutter_web" and result["package"] == package
    expect(button(page, "Open picker")).to_be_enabled()
    prompt = page.get_by_role("alertdialog").aria_snapshot()
    assert ("Package · " + package if package else "Entire project") in prompt
    assert "Review a module separately" in prompt
    return result["approval"]


def reject_change(page, root):
    cancelled = review(page, "")
    page.keyboard.press("Escape")
    expect(button(page, "Open picker")).to_have_count(0)
    assert review(page, "") != cancelled
    new = root / "added.py"
    new.write_text(MARK)
    with exchange(page, "op", "project_browser_start") as event:
        click(page, "Open picker")
    assert not event.value.json()["ok"]
    new.unlink()
    click(page, "Check status")
    expect(button(page, "Browser")).to_be_enabled()
    click(page, "Close")


def inspect(app, package):
    # Name collisions and shared dotted prefixes must not expand the scope.
    search = f"Search package {package}" if package else "Search whole project"
    expect(button(app, "Up to parent")).to_have_count(0)
    enter(app, "Filter this list", "quote")
    with exchange(app, "action", "search") as event:
        click(app, search)
    catalog = event.value.json()["project"]
    assert catalog.get("scope", "") == package
    allowed = {MODULE} if package == "pkg.nested" else {MODULE, SIBLING}
    assert {m["module"] for m in catalog["matches"]} == allowed
    match = app.get_by_role("button", name=MODULE + ".quote")
    expect(match).to_be_enabled()
    sibling = app.get_by_role("button", name=SIBLING + ".quote")
    expect(sibling).to_have_count(int(SIBLING in allowed))
    with exchange(app, "action", "browse") as browse:
        match.click()
    assert browse.value.request.post_data_json["module"] == MODULE
    click(app, f"Review {FILE}")
    expect(button(app, "Trust and open")).to_be_enabled()
    dialog = app.get_by_role("alertdialog").aria_snapshot()
    for expected in (FILE, "pkg/__init__.py", "pkg/nested/__init__.py", "quote"):
        assert expected in dialog
    assert "nested_extra" not in dialog
    click(app, "Cancel")
    expect(button(app, "Trust and open")).to_have_count(0)


def popup(page, running, package):
    origin = urlsplit(running["url"])
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    assert origin.port and origin.netloc != urlsplit(page.url).netloc
    blocked = []
    actions = []

    def local(route):
        request = route.request
        url = urlsplit(request.url)
        if url.scheme == "http" and url.netloc in (
            origin.netloc,
            urlsplit(page.url).netloc,
        ):
            if url.netloc == origin.netloc and request.method == "POST":
                actions.append(request.post_data_json.get("action"))
            route.continue_()
        else:
            blocked.append(request.resource_type)
            route.abort()

    page.context.route("**/*", local)
    try:
        assert len(page.context.pages) == 1
        with page.context.expect_page() as opened:
            button(page, "Open app in browser").click()
        app = opened.value
        try:
            app.wait_for_load_state()
            assert urlsplit(app.url).netloc == origin.netloc
            inspect(app, package)
        finally:
            app.close()
    finally:
        page.context.unroute("**/*", local)
    assert not blocked
    assert actions.count("search") == actions.count("browse") == 1
    assert "activate" not in actions and "submit" not in actions


def launch(page, package):
    approved = review(page, package)
    with exchange(page, "op", "project_browser_start") as event:
        click(page, "Open picker")
    assert event.value.request.post_data_json == {
        "op": "project_browser_start",
        "package": package,
        "approval": approved,
        "trust": True,
    }
    running = event.value.json()["result"]
    assert running["running"] and running["kind"] == "flutter_web"
    assert running["package"] == package
    expect(button(page, "Stop app")).to_be_enabled()
    try:
        popup(page, running, package)
    finally:
        with exchange(page, "op", "stop") as stopped:
            click(page, "Stop app")
        assert stopped.value.request.post_data_json["id"] == running["id"]
        assert stopped.value.json()["result"] == {"running": False}
    expect(button(page, "Browser")).to_be_enabled()
    click(page, "Close")
    expect(button(page, "Browser")).to_have_count(0)


def trial(browser, launcher, deferred):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        original = fixture(root, deferred)
        command = [launcher, "hug", "design", "--web", "--no-open", "."]
        with visit(browser, root, command) as page:
            page.set_viewport_size({"width": 1240, "height": 1160})
            expect(button(page, "Run project browser")).to_be_enabled()
            expect(button(page, "Edit project")).to_have_count(int(deferred))
            operations = []
            page.on(
                "request",
                lambda request: (
                    operations.append(request.post_data_json.get("op"))
                    if request.method == "POST"
                    else None
                ),
            )
            reject_change(page, root)
            assert operations.count("project_browser_start") == 1
            for package in ("", "pkg", "pkg.nested"):
                if package and deferred:
                    with exchange(page, "op", "project_tree") as event:
                        page.get_by_role(
                            "button",
                            name=re.compile(rf"^{re.escape(package)}\s+package$"),
                        ).click()
                    assert event.value.json()["result"]["module"] == package
                elif package:
                    if package == "pkg":
                        click(page, "Packages and modules (1)")
                    scope = package.replace(".", "/")
                    with exchange(page, "op", "adaptive_scope") as event:
                        click(page, scope)
                    assert event.value.request.post_data_json["scope"] == scope
                if package:
                    # Wait for Flutter to publish the new scope after the response.
                    # Parent and nested levels share the same button name.
                    leaf = package.split(".")[-1]
                    active = (
                        page.get_by_role("banner", name=re.compile(f"^{leaf} "))
                        if deferred
                        else page.get_by_role("heading", name=leaf, exact=True)
                    )
                    expect(active).to_be_attached()
                launch(page, package)
                assert snapshot(root) == original
            assert operations.count("project_browser_start") == 4
            assert operations.count("stop") == 3
            assert not set(operations).intersection(
                {"project", "rescan", "adaptive_run", "run", "libraryrun"}
            )
            if deferred:
                assert "open" not in operations
        assert snapshot(root) == original
        print(
            f"{len(original)} files. Verified stale rejection, project, pkg and pkg.nested browser review, search, separate module cancellation and Stop. No imports or writes."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for deferred in (False, True):
                trial(browser, args.launcher.resolve(), deferred)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

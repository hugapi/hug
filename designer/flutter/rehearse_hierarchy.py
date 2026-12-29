"""Select functions with the same name across modules and design only the intended app.

Use the launcher wrappers described in rehearse_visual.py. Only the independent
app host executes the synthetic calculators, after studio closes.
"""

import argparse
import sys
import tempfile
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, safe

PACKAGE = "parcels"
LOCAL = "parcels/local.py"
PRIORITY = "parcels/priority.py"
SETTINGS = "hug.layout.toml"
SEARCH = "Search names, files and descriptions"


def fixture(root):
    (root / PACKAGE).mkdir()
    originals = {
        "parcels/__init__.py": b"""from pathlib import Path
Path(__file__).with_suffix(".imported").touch()
"""
    }
    for module, area, rate, other in [
        (LOCAL, "Local", 2, "pickup"),
        (PRIORITY, "Priority", 5, "dispatch"),
    ]:
        originals[module] = f'''from pathlib import Path as _Path

_Path(__file__).with_suffix(".imported").touch()


def {other}(reference: str) -> str:
    raise AssertionError("Unexpected action")


def quote(weight: int) -> str:
    """{area} shipping estimate"""
    with _Path(__file__).with_suffix(".calls").open("a") as stream:
        stream.write("quote\\n")
    return f"{area} shipping costs {{weight * {rate}}} credits."
'''.encode()
    for name, content in originals.items():
        (root / name).write_bytes(content)
    return originals


def unopened(root):
    assert not list(root.rglob("*.imported"))
    assert not list(root.rglob("*.calls"))


def select(page, module):
    # The requested function is deliberately the second layer in both modules.
    leaf = Path(module).stem
    shortcut = page.get_by_role("button", name="Design quote in app")
    chosen = button(page, f"Design quote in app · {module}")
    expect(chosen).to_be_enabled()
    expect(shortcut).to_have_count(2)
    enter(page, SEARCH, f"{leaf} quote")
    expect(shortcut).to_have_count(1)
    expect(
        page.get_by_role("group", name=f"{module}:quote", exact=True).get_by_role(
            "textbox", name="Weight (required)", exact=True
        )
    ).to_be_disabled()
    with exchange(page, "op", "adaptive_scope") as event:
        chosen.click()
    assert event.value.request.post_data_json["scope"] == module
    plan = event.value.json()["result"]["adaptive"]
    assert plan["scope"] == module and plan["visual"]["scope"] == module
    expect(button(page, "Run from tool quote")).to_be_enabled()
    expect(button(page, "Move up")).to_be_enabled()
    expect(button(page, "Move down")).to_be_disabled()
    assert module in safe(page)
    return plan["visual"]["revision"]


def cancel(page, root, module, revision):
    click(page, "Run from tool quote")
    with exchange(page, "op", "adaptive_run_review") as event:
        click(page, "Browser")
    request = event.value.request.post_data_json
    review = event.value.json()["result"]
    assert request["scope"] == review["file"] == module
    assert review["name"] == module.removesuffix(".py").replace("/", ".")
    assert request["focus"] == review["focus"] == {"kind": "tool", "name": "quote"}
    assert request["visual_revision"] == review["visual_revision"] == revision
    expect(button(page, "Trust and run")).to_be_enabled()
    prompt = page.get_by_role("alertdialog").aria_snapshot()
    assert module in prompt and review["name"] in prompt
    assert "Opens the saved app at tool quote. No action is submitted." in prompt
    assert "package initializers" in prompt
    assert f"Opens {', '.join(review['functions'])}." in prompt
    click(page, "Cancel")
    expect(button(page, "Trust and run")).to_have_count(0)
    unopened(root)


def design(page, root):
    page.set_viewport_size({"width": 1560, "height": 1280})
    operations = []
    page.on(
        "request",
        lambda req: (
            operations.append(req.post_data_json.get("op"))
            if req.method == "POST"
            else None
        ),
    )
    local = select(page, LOCAL)
    cancel(page, root, LOCAL, local)
    with exchange(page, "op", "rescan"):
        click(page, "Close canvas")
    expect(button(page, "Packages and modules (1)")).to_be_enabled()
    click(page, "Packages and modules (1)")
    click(page, PACKAGE)
    expect(page.get_by_role("heading", name=PACKAGE)).to_be_attached()
    expect(button(page, "Project")).to_be_enabled()
    priority = select(page, PRIORITY)
    cancel(page, root, PRIORITY, priority)
    click(page, "Move up")
    expect(button(page, "Move up")).to_be_disabled()
    path = root / SETTINGS
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Review changes")
    proposal = event.value.request.post_data_json
    reviewed = event.value.json()["result"]
    assert proposal["scope"] == PRIORITY and proposal["visual_revision"] == priority
    # The saved order pins only the changed prefix. Dispatch stays inferred.
    desired = [f"{PRIORITY}:quote"]
    assert [b["target"] for b in proposal["visual"]["blocks"]] == desired
    expect(button(page, "Save changes")).to_be_enabled()
    assert PRIORITY in safe(page) and LOCAL not in reviewed["diff"]
    assert not path.exists()
    with exchange(page, "op", "adaptive_layout") as event:
        click(page, "Save changes")
    assert event.value.request.post_data_json == {
        **proposal,
        "digest": reviewed["digest"],
    }
    assert event.value.json()["result"]["saved"]
    expect(button(page, "Review changes")).to_be_disabled()
    content = path.read_text(encoding="utf-8")
    assert LOCAL not in content
    assert [
        line[1:] for line in reviewed["diff"].splitlines()[3:] if line.startswith("+")
    ] == content.splitlines()
    saved = tomllib.loads(content)["visual"]
    assert set(saved) == {PRIORITY}
    assert [b["target"] for b in saved[PRIORITY]["blocks"]] == desired
    assert (
        operations.count("adaptive_run_review") == 2
        and "adaptive_run" not in operations
    )
    unopened(root)
    return content


def application(page, root, module, expected):
    enter(page, "Filter this list", "quote")
    with exchange(page, "action", "search"):
        click(page, "Search whole project")
    name = module.removesuffix(".py").replace("/", ".")
    for stem in ("local", "priority"):
        expect(page.get_by_role("button", name=f"parcels.{stem}.quote")).to_be_enabled()
    page.get_by_role("button", name=f"{name}.quote").click()
    click(page, "Review " + module)
    expect(button(page, "Trust and open")).to_be_enabled()
    assert "parcels/__init__.py" in safe(page) and module in safe(page)
    chosen = root / module
    if module == PRIORITY:
        unopened(root)
    assert not chosen.with_suffix(".imported").exists()
    with exchange(page, "action", "activate") as event:
        click(page, "Trust and open")
    assert event.value.request.post_data_json["trusted"] is True
    expect(button(page, "Quote")).to_be_enabled()
    assert chosen.with_suffix(".imported").exists()
    assert (root / PACKAGE / "__init__.imported").exists()
    calls = chosen.with_suffix(".calls")
    assert not calls.exists()
    headings = page.get_by_role("heading")
    if module == PRIORITY:
        assert not (root / LOCAL).with_suffix(".imported").exists()
        expect(headings).to_have_text(["Quote", "Dispatch"])
    else:
        expect(headings).to_have_text(["Pickup", "Quote"])
    enter(page, "Weight", "10")
    with exchange(page, "action", "submit") as event:
        click(page, "Quote")
    assert event.value.request.post_data_json["id"] == "quote"
    assert event.value.json()["result"] == expected
    expect(
        page.locator("flt-semantics").get_by_text(expected, exact=True)
    ).to_be_attached()
    assert calls.read_text() == "quote\n"


def inspect_sources(browser, launcher):
    settings = b"""[appearance.project]
version = 1
rules = {shared = {scale = 105}}

[appearance."parcels/"]
version = 1
rules = {shared = {scale = 110}}

[appearance."parcels/priority.py"]
version = 1
rules = {shared = {scale = 115}, narrow = {scale = 120}}

[appearance."parcels/local.py"]
version = 1
rules = {shared = {scale = 190}}
"""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        originals = fixture(root)
        (root / SETTINGS).write_bytes(settings)
        with visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
        ) as page:
            page.set_viewport_size({"width": 1560, "height": 1280})
            select(page, PRIORITY)
            for pane, count in [(1, 3), (2, 4)]:
                click(page, f"Preview {pane} style sources")
                click(page, f"Show all {count} text size sources")
                expect(button(page, "Hide earlier text size sources")).to_be_enabled()
                text = safe(page)
                assert "105% from project · shared" in text, text
                assert "110% from parcels/ · shared" in text, text
                assert "190%" not in text and LOCAL not in text, text
                if pane == 1:
                    assert "Text size · 115%" in text and "120%" not in text, text
                else:
                    assert "Text size · 120%" in text, text
                    assert "Inherits 115% from parcels/priority.py · shared" in text, (
                        text
                    )
                click(page, "Close")
            expect(button(page, "Review changes")).to_be_disabled()
        unopened(root)
        assert (root / SETTINGS).read_bytes() == settings
        for file, data in originals.items():
            assert (root / file).read_bytes() == data
        print(
            "Project, package, module and narrow rules traced without sibling settings.",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            inspect_sources(browser, args.launcher.resolve())
            with visit(
                browser,
                root,
                [args.launcher.resolve(), "hug", "design", "--web", "--no-open", "."],
            ) as page:
                content = design(page, root)
            unopened(root)
            assert all(
                (root / name).read_bytes() == source
                for name, source in original.items()
            )
            for module, expected in [
                (PRIORITY, "Priority shipping costs 50 credits."),
                (LOCAL, "Local shipping costs 20 credits."),
            ]:
                with visit(
                    browser,
                    root,
                    [
                        args.app_launcher.resolve(),
                        "hug",
                        "web",
                        "--flutter",
                        "--no-open",
                        ".",
                    ],
                ) as page:
                    application(page, root, module, expected)
            assert all(
                (root / name).read_bytes() == source
                for name, source in original.items()
            )
            for module in (LOCAL, PRIORITY):
                assert (root / module).with_suffix(".calls").read_text() == "quote\n"
            assert (root / SETTINGS).read_text(encoding="utf-8") == content
        finally:
            browser.close()
    print(
        "Verified project and package shortcuts, cancelled tool reviews, one reviewed module reorder and both independent app selections."
    )


if __name__ == "__main__":
    main()

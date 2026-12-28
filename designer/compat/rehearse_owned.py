"""Edit a generated Pillow function in installed Studio and run without Studio.

Run with the Studio environment's Python, Playwright Chromium and Pillow.
Use the launchers from designer/compat/README.md. With Pillow in both environments,
run from Core with a new destination outside the checkout and the paired helpers.

    "$studio" python -IB designer/compat/rehearse_owned.py \
        "$trial/source/designer/flutter" "$app" "$trial/evidence"
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from contextlib import chdir
from pathlib import Path

from hug._workspace import Workspace
from playwright.sync_api import expect, sync_playwright

PORTRAIT = "RGB 37x53 [65, 105, 225]"
TARGET = "app.py:resize_sample"


def generate():
    workspace = Workspace()

    def request(op, **fields):
        response = workspace.request(dict(op=op, **fields))
        assert response["ok"], response
        return response

    try:
        image = request(
            "call",
            module="PIL.Image",
            name="new",
            args=["RGB", [640, 480], "royalblue"],
            approval="once",
        )["result"]
        resized = request(
            "invoke",
            token=image["token"],
            name="resize",
            args=[[160, 120]],
            approval="once",
        )["result"]
        options = request("function_options")["options"]
        (width,) = [
            i["id"]
            for i in options["inputs"]
            if i["label"] == f"{resized['label']} · argument 1[0]"
        ]
        spec = {
            "name": "resize_sample",
            "result": resized["label"],
            "projection": "image",
            "parameters": {width: "width"},
            "revision": options["revision"],
        }
        draft = request("function_preview", **spec)
        request("save_function", **spec, digest=draft["digest"], filename="app.py")
    finally:
        workspace.close()


def trial(browser, root, app, evidence):
    from rehearse import button, enter, visit

    def capture(page, name):
        page.wait_for_timeout(450)
        snapshot = page.locator("body").aria_snapshot()
        print(name, flush=True)
        (evidence / f"{name}.txt").write_text(snapshot)
        page.screenshot(path=evidence / f"{name}.png")
        return snapshot

    def new_example(page):
        button(page, "Examples").click()
        button(page, "New example").click()
        enter(page, "Example ID", "portrait")
        enter(page, "Example name", "Portrait card")
        enter(page, "width", "37")
        enter(page, "height", "53")
        button(page, "Expected outcome Inputs only").click()
        page.get_by_role("menuitem", name="Returns").dispatch_event("click")

    def run(*args):
        return subprocess.check_output(
            [app, *args], cwd=root, text=True, timeout=30
        ).strip()

    run(
        "python",
        "-IB",
        "-c",
        "from importlib.util import find_spec; assert find_spec('hug_studio') is None",
    )
    generate()
    baseline = json.loads(run("hug", "run", TARGET, "--width", "37"))
    assert baseline == ["RGB", [37, 120], [65, 105, 225]], baseline
    print("Generated", baseline)

    source = root / "app.py"
    settings = root / "app.hug.toml"
    generated = source.read_text()
    (evidence / "generated.py").write_text(generated)
    # A top-level marker and a call log distinguish preview, import and submission.
    original = (
        'from pathlib import Path\nPath("imported").touch()\n'
        + generated.replace(
            "    result_1 =",
            '    with Path("called").open("a") as log:\n        print(width, file=log)\n    result_1 =',
        )
    )
    source.write_text(original)
    editor = ["hug", "design", "--web", "--no-open", TARGET]
    with visit(browser, root, editor) as page:
        page.get_by_role("textbox", name="Button caption").wait_for()
        capture(page, "initial")
        enter(page, "Form title", "Postcard preview")
        enter(page, "Label for width", "Print width")
        enter(page, "Button caption", "Check size")
        enter(page, "Result label", "Mode, dimensions and pixel")
        capture(page, "draft")
        button(page, "Review changes").click()
        button(page, "Save changes").wait_for()
        capture(page, "review")
        assert not settings.exists()
        button(page, "Save changes").click()
        expect(button(page, "Undo")).to_be_enabled()
        previous = settings.read_bytes()
        assert source.read_text() == original
        enter(page, "Button caption", "Resize card")
        button(page, "Review changes").click()
        button(page, "Save changes").wait_for()
        changed = original.replace(
            "width: int = 160)", "width: int = 160, height: int = 96)"
        ).replace("[width, 120]", "[width, height]")
        source.write_text(changed)
        button(page, "Save changes").click()
        expect(button(page, "Review changes")).to_be_enabled()
        assert settings.read_bytes() == previous and source.read_text() == changed
        expect(button(page, "Resize card")).to_be_disabled()
        assert "changed" in capture(page, "conflict")
        button(page, "Refresh from disk").click()
        capture(page, "refresh")
        button(page, "Discard and open").click()
        page.get_by_role("textbox", name="Label for height").wait_for()
        expect(button(page, "Check size")).to_be_disabled()
        expect(page.get_by_role("textbox", name="Print width")).to_be_disabled()
        capture(page, "recovered")
        enter(page, "Label for height", "Print height")
        enter(page, "Button caption", "Resize card")
        button(page, "Review changes").click()
        button(page, "Save changes").wait_for()
        assert 'label = "Print height"' in capture(page, "review-height")
        assert settings.read_bytes() == previous
        button(page, "Save changes").click()
        expect(button(page, "Examples")).to_be_enabled()
        # The pinned editor supports scalar assertions only. Never coerce a list
        # into text just to make a test pass.
        new_example(page)
        enter(page, "Expected return", '["RGB",[37,53],[65,105,225]]')
        button(page, "Review example").click()
        page.get_by_text("Enter one JSON value", exact=False).wait_for()
        capture(page, "structured-refused")
        button(page, "Cancel").click()
        assert not list(root.glob("*.json"))
    assert source.read_text() == changed
    assert not (root / "imported").exists() and not (root / "called").exists()
    (evidence / "structured.py").write_text(changed)
    # The owner opts for a printable summary, keeping the actual Pillow work.
    changed = changed.replace(
        "return [result_2.mode, [*result_2.size], _pixel]",
        'return f"{result_2.mode} {result_2.width}x{result_2.height} {_pixel}"',
    )
    source.write_text(changed)
    with visit(browser, root, editor) as page:
        new_example(page)
        enter(page, "Expected return", json.dumps(PORTRAIT))
        button(page, "Review example").click()
        button(page, "Confirm safe and save").wait_for()
        assert PORTRAIT in capture(page, "review-example")
        assert not list(root.glob("*.json"))
        button(page, "Confirm safe and save").click()
        button(page, "Load").wait_for()
        capture(page, "example")
    assert not (root / "imported").exists() and not (root / "called").exists()
    assert source.read_text() == changed
    paths = [source, settings, root / "app.resize_sample.examples.json"]
    saved = {path: path.read_bytes() for path in paths}
    for path in paths:
        (evidence / path.name).write_bytes(path.read_bytes())
    with visit(browser, root, editor) as page:
        expect(button(page, "Resize card")).to_be_disabled()
        for label in ("Print width", "Print height"):
            expect(page.get_by_role("textbox", name=label)).to_be_disabled()
        capture(page, "reopened")

        # Another editor writes an unfinished function. Leave those bytes alone,
        # retain the last readable form and reload after the owner repairs it.
        partial = saved[source] + b"\ndef crop_card(\n"
        source.write_bytes(partial)
        button(page, "Refresh from disk").click()
        page.get_by_text("Could not refresh the project", exact=False).wait_for()
        expect(button(page, "Resize card")).to_be_disabled()
        assert "Check Python syntax" in capture(page, "partial")
        assert source.read_bytes() == partial
        source.write_bytes(saved[source])
        button(page, "Refresh from disk").click()
        expect(button(page, "Examples")).to_be_enabled()
        assert "Could not refresh" not in capture(page, "repaired")
        button(page, "Examples").click()
        button(page, "Load").click()
        button(page, "Review test").wait_for()
        assert PORTRAIT in capture(page, "loaded")
    assert not (root / "imported").exists() and not (root / "called").exists()
    with visit(browser, root, [app, "hug", "web", "--no-open", TARGET]) as page:
        expect(button(page, "Resize card")).to_be_enabled()
        expect(page.get_by_role("heading", name="Postcard preview")).to_be_visible()
        calls = root / "called"
        assert not calls.exists()
        capture(page, "app")
        button(page, "Resize card").click()
        page.get_by_role("group").get_by_text(
            "RGB 160x96 [65, 105, 225]", exact=False
        ).wait_for()
        assert "Mode, dimensions and pixel" in capture(page, "result")
        button(page, "Load example").click()
        button(page, "Portrait card").click()
        page.get_by_role(
            "group", name="Loaded Portrait card. No submission yet."
        ).wait_for()
        capture(page, "prefilled")
        assert calls.read_text().splitlines() == ["160"]
        button(page, "Resize card").click()
        page.get_by_role("group").get_by_text(PORTRAIT, exact=False).wait_for()
        capture(page, "portrait")
        assert calls.read_text().splitlines() == ["160", "37"]
    assert (root / "imported").exists()
    invalid = subprocess.run(
        [app, "hug", "run", TARGET, "--height", "bad"],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
        cwd=root,
    )
    assert invalid.returncode == 2 and "invalid_integer" in invalid.stderr, invalid
    assert calls.read_text().splitlines() == ["160", "37"]
    print(invalid.stderr.strip())
    assert (
        run("hug", "run", TARGET, "--width", "29", "--height", "44")
        == "RGB 29x44 [65, 105, 225]"
    )
    report = json.loads(
        run("hug", "test", TARGET, "--interfaces", "--examples", "python,cli", "--json")
    )
    (evidence / "interfaces.json").write_text(json.dumps(report, indent=2))
    assert {(check["adapter"], check["status"]) for check in report["checks"]} == {
        ("python", "passed"),
        ("cli", "passed"),
    }
    assert saved == {path: path.read_bytes() for path in paths}
    print("Verified", report["counts"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("helpers", type=Path)
    parser.add_argument("app", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.helpers.resolve()))
    evidence = args.evidence.resolve()
    evidence.mkdir()
    app = args.app.resolve()
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as driver,
        driver.chromium.launch() as browser,
    ):
        os.environ["HOME"] = tmp
        root = Path(tmp) / "project"
        root.mkdir()
        with chdir(root):
            trial(browser, root, app, evidence)


if __name__ == "__main__":
    main()

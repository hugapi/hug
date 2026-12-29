"""One installed journey from an ordinary function to an independent client."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from hug.surface import from_inspection, load, save
from unique_plugin import main as plugin_and_client
from unique_studio import check, launch


def generated(page, root, button, label):
    with subprocess.Popen(
        ["hug", "web", "--html", "--no-open", "app.py:record"],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            page.goto(
                next(line.strip() for line in proc.stdout if line.startswith("http://"))
            )
            page.get_by_label(label).fill("Clay")
            page.locator("[name=cents]").fill("325")
            page.get_by_role("button", name=button).click()
            page.get_by_text('"label": "Clay"', exact=False).wait_for()
        finally:
            proc.terminate()


def arrange(page, root):
    """Move one component by keyboard after switching to Python composition."""
    files = {
        p: p.read_bytes()
        for p in [root / "app.py", root / "design.py", root / "surface.json"]
    }
    sidecar = root / "surface.style.json"
    overlay = root / "surface.style.2.json"
    previous = sidecar.read_bytes()
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.get_by_role("button", name="Move estimate earlier").press("Enter")
            assert page.get_by_role("button", name="Move estimate later").evaluate(
                "el=>el===document.activeElement"
            )
            page.locator("#review").press("Enter")
            page.locator("pre").filter(has_text='"orders"').wait_for()
            assert sidecar.read_bytes() == previous
            assert (
                page.locator("#preview > div").all_text_contents()[1]
                == "calculation · estimate"
            )
            page.locator("#save").press("Enter")
            page.locator("output").filter(has_text="Saved").wait_for()
        finally:
            process.terminate()
    saved = overlay.read_bytes()
    assert sidecar.read_bytes() == previous
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.get_by_role("button", name="Move estimate later").wait_for()
            for operation, expected in [("undo", None), ("redo", saved)]:
                page.locator("#" + operation).press("Enter")
                page.wait_for_selector("#save:enabled")
                page.locator("#save").press("Enter")
                page.locator("output").filter(has_text="Saved").wait_for()
                assert sidecar.read_bytes() == previous
                assert (overlay.read_bytes() if overlay.exists() else None) == expected
        finally:
            process.terminate()
    assert all(path.read_bytes() == data for path, data in files.items())
    assert [
        item.get("key") for item in load(root / "surface.json")["root"]["children"]
    ] == [None, "estimate", "record"]


def run(source):
    root = Path("ledger")
    root.mkdir()
    full = (source / "app.py").read_text()
    function = "def record" + full.split("def record", 1)[1].split("if __name__", 1)[0]
    app = root / "app.py"
    app.write_text("from typing import Annotated\nimport hug\n\n" + function)
    with sync_playwright() as pw:
        page = pw.chromium.launch().new_page()
        page.set_default_timeout(6000)
        generated(page, root, "Record", "Label")
        shutil.copyfile(source / "app.hug.toml", root / "app.hug.toml")
        generated(page, root, "Record entry", "Description")
        facts = json.loads(
            subprocess.check_output(
                ["hug", "inspect", "app.py:record", "--json", "--presentation"],
                cwd=root,
            )
        )
        projected = json.loads(
            subprocess.check_output(
                ["hug", "inspect", "app.py:record", "--surface"], cwd=root
            )
        )
        assert projected == from_inspection(facts)
        form = projected["root"]["children"][1]
        assert (
            form["action"] is None and form["fields"][1]["label"] == "Amount in cents"
        )
        save(projected, root / "surface.json")
        check(page, root)
        assert (
            app.read_text() == "from typing import Annotated\nimport hug\n\n" + function
        )
    assert function in full
    app.write_text(full)
    for filename in ("design.py", "plugin_build.py", "client.html", "client.js"):
        shutil.copyfile(source / filename, root / filename)
    subprocess.run([sys.executable, "-I", "design.py"], cwd=root, check=True)
    model = load(root / "surface.json")
    assert model["tokens"]["gap"] == "24px" and model["tokens"]["accent"] == "#87e4b3"
    assert model["root"]["children"][1]["kind"] == "register"
    with sync_playwright() as pw:
        page = pw.chromium.launch().new_page()
        page.set_default_timeout(6000)
        arrange(page, root)
    plugin_and_client(ordered=True)
    assert function in app.read_text()
    print("Same record implementation passed all stages")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())

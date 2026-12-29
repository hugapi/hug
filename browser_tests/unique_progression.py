"""One installed journey from an ordinary function to an independent client."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from hug.surface import from_inspection, load, save
from unique_plugin import main as plugin_and_client
from unique_studio import check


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
    plugin_and_client()
    assert function in app.read_text()
    print("Same record implementation passed all stages")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())

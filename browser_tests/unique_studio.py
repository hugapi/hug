"""Exercise installed Studio in an isolated project copy."""

import json
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from hug.surface import load


def launch(root):
    return subprocess.Popen(
        ["hug", "design", "--web", "--no-open", "surface.json"],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    )


def check(page, root):
    path = root / "surface.json"
    model = json.loads(path.read_text())
    model["root"]["children"].append(
        {
            "kind": "column",
            "key": "details",
            "children": [{"kind": "text", "value": "Inherited", "children": []}],
        }
    )
    path.write_text(json.dumps(model))
    with launch(root) as process:
        try:
            url = process.stdout.readline().strip()
            with socket.create_connection(("127.0.0.1", urlsplit(url).port)):
                page.goto(url, timeout=3000)
                page.get_by_label("gap", exact=True).wait_for(timeout=3000)
            page.get_by_role("combobox", name="Layout", exact=True).select_option("row")
            page.get_by_label("label · record.label", exact=True).fill("Line item")
            page.get_by_label("hint · record.label", exact=True).fill(
                "Include the client"
            )
            page.get_by_role(
                "combobox", name="control · record.label", exact=True
            ).select_option("textarea")
            page.get_by_label("icon", exact=True).fill("leaf")
            page.get_by_label("gradient", exact=True).fill(
                "linear-gradient(60deg, #112222, #223333)"
            )
            page.get_by_label("duration", exact=True).fill("250ms")
            page.get_by_label("gap", exact=True).fill("28px")
            page.get_by_label("gap", exact=True).press("Enter")
            page.locator("pre").filter(has_text="28px").wait_for()
            assert page.get_by_label("gap", exact=True).evaluate(
                "e=>document.activeElement===e"
            )
            page.get_by_text("Save", exact=True).click()
            page.get_by_text("Saved", exact=True).wait_for()
            assert load(root / "surface.json")["root"]["kind"] == "row"
            assert load(root / "surface.json")["tokens"]["icon"] == "leaf"
            saved_tokens = load(path)["tokens"]
            assert (
                saved_tokens["gradient"] == "linear-gradient(60deg, #112222, #223333)"
            )
            assert saved_tokens["duration"] == "250ms"
            field = load(path)["root"]["children"][1]["fields"][0]
            assert (
                field["label"] == "Line item"
                and field["control"] == "textarea"
                and field["hint"] == "Include the client"
            )
            page.get_by_text("Review undo").click()
            page.get_by_text("Save", exact=True).click()
            page.get_by_text("Saved", exact=True).wait_for()
            assert not (root / "surface.style.json").exists()
            page.get_by_label("Layout · details").select_option("row")
            page.get_by_label("gap", exact=True).fill("24px")
            page.get_by_text("Review", exact=True).click()
            page.get_by_text("Save", exact=True).click()
            page.get_by_text("Saved", exact=True).wait_for()
        finally:
            process.terminate()
    assert "layout" not in json.loads((root / "surface.style.json").read_text())
    path = root / "surface.json"
    model = json.loads(path.read_text())
    assert load(path)["root"]["children"][-1]["kind"] == "row"
    model["root"]["children"].pop()
    model["root"]["kind"] = "row"
    path.write_text(json.dumps(model))
    assert load(path)["root"]["kind"] == "row"
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.get_by_label("gap", exact=True).wait_for()
            page.get_by_text("Base document changed.", exact=False).wait_for()
            page.get_by_text("Missing layouts ignored", exact=False).wait_for()
            page.get_by_label("Layout · details").select_option("")
            assert page.get_by_label("gap", exact=True).input_value() == "24px"
            page.get_by_label("gap", exact=True).fill("32px")
            page.get_by_text("Review", exact=True).click()
            page.wait_for_selector("#save:enabled")
            with (root / "surface.json").open("a") as out:
                out.write("\n")
            page.get_by_text("Save", exact=True).click()
            page.get_by_text("Files changed", exact=False).wait_for()
            assert load(root / "surface.json")["tokens"]["gap"] == "24px"
        finally:
            process.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        root = Path(tmp)
        shutil.copyfile(sys.argv[1], root / "surface.json")
        code = b"# Keep this comment\nraise RuntimeError('Never import')\n"
        (root / "app.py").write_bytes(code)
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(6000)
        check(page, root)
        browser.close()
        assert (root / "app.py").read_bytes() == code
        print(
            "Studio review, undo, reopen, stale refusal and source preservation passed"
        )

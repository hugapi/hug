"""Exercise installed Studio in an isolated project copy."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from hug.surface import load


def launch(root, history="on"):
    (root.resolve().parent / "profile").mkdir(mode=0o700, exist_ok=True)
    return subprocess.Popen(
        ["hug", "design", "--web", "--no-open", "surface.json"],
        cwd=root,
        env={
            **os.environ,
            "HUG_STUDIO_HISTORY": history,
            "HOME": str(root.resolve().parent / "profile"),
            "USERPROFILE": str(root.resolve().parent / "profile"),
        },
        stdout=subprocess.PIPE,
        text=True,
    )


def check(page, root, capture=None):
    path = root / "surface.json"
    model = json.loads(path.read_text())
    model["root"]["children"].append(
        {
            "kind": "column",
            "key": "details",
            "children": [
                {"kind": "text", "value": "Inherited", "children": []},
                {
                    "kind": "form",
                    "key": "pickup",
                    "children": [],
                    "action": None,
                    "button": "Review",
                    "fields": [
                        {
                            "name": "number",
                            "label": "Copies",
                            "type": "int",
                            "control": "number",
                            "required": False,
                            "nullable": True,
                        },
                        {
                            "name": "until",
                            "label": "Until",
                            "type": "datetime",
                            "control": "datetime-local",
                            "required": False,
                        },
                    ],
                },
            ],
        }
    )
    path.write_text(json.dumps(model))
    with launch(root) as process:
        try:
            url = process.stdout.readline().strip()
            with socket.create_connection(("127.0.0.1", urlsplit(url).port)):
                page.goto(url, timeout=3000)
                page.get_by_label("gap", exact=True).wait_for(timeout=3000)
            page.locator("#preview").get_by_text(
                "default, value or None", exact=False
            ).wait_for()
            page.locator("#preview").get_by_text("Until · datetime-local").wait_for()
            page.get_by_label("label · pickup.until", exact=True).fill(
                "Pickup deadline"
            )
            for field in model["root"]["children"][1]["fields"]:
                if "bounds" in field:
                    page.locator("#preview").get_by_text(
                        field["bounds"]["requirement"], exact=False
                    ).wait_for()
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
            until = load(path)["root"]["children"][-1]["children"][1]["fields"][1]
            assert until["label"] == "Pickup deadline"
            assert until["control"] == "datetime-local"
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
    sidecar = root / "surface.style.json"
    saved = sidecar.read_bytes()
    base = path.read_bytes()
    for action in ("undo", "redo"):
        with launch(root) as process:
            try:
                page.goto(process.stdout.readline().strip())
                page.wait_for_selector("#" + action + ":enabled")
                button = page.get_by_role("button", name="Review " + action)
                button.press("Enter")
                page.locator("pre").filter(has_text="24px").wait_for()
                assert sidecar.exists() == (action == "undo")
                page.get_by_text("Discard draft", exact=True).press("Enter")
                page.get_by_text("No pending changes", exact=True).wait_for()
                assert page.locator("#save").is_disabled()
                assert sidecar.exists() == (action == "undo")
                button.press("Enter")
                page.wait_for_selector("#save:enabled")
                if capture:
                    page.screenshot(
                        path=capture / f"studio-{action}.png", full_page=True
                    )
                page.locator("#save").press("Enter")
                page.get_by_text("Saved", exact=True).wait_for()
                assert sidecar.exists() == (action == "redo")
                assert path.read_bytes() == base
            finally:
                process.terminate()
    assert sidecar.read_bytes() == saved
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


def repair_groups(page, root, source, reset_first):
    """Reproduce stale movement after the source loses one keyed sibling."""
    root.mkdir()
    path = root / "surface.json"
    base = json.loads(Path(source).read_bytes())
    base["root"]["children"].insert(
        1, {"kind": "column", "key": "journal", "children": []}
    )
    if reset_first:
        base["root"]["children"][1]["children"] = [
            {"kind": "text", "key": key, "value": key, "children": []}
            for key in ("x", "y")
        ]
    path.write_text(json.dumps(base))
    errors = []
    page.on("pageerror", lambda error: errors.append(error))

    def save():
        page.wait_for_selector("#save:enabled")
        assert page.locator("#save").evaluate("e=>e===document.activeElement")
        page.locator("#save").press("Enter")
        page.locator("output").filter(has_text="Saved").wait_for()

    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.locator("#transfer summary").click()
            page.select_option("#component", "record")
            page.select_option("#destination", "journal")
            page.locator("#move").press("Enter")
            page.wait_for_selector("#save:enabled")
            page.select_option("#component", "estimate")
            page.select_option("#destination", "journal")
            page.locator("#move").press("Enter")
            page.locator("#preview > div").filter(has_text="journal").filter(
                has_text="estimate"
            ).wait_for()
            save()
        finally:
            process.terminate()
    model = json.loads(path.read_bytes())
    assert model["root"]["children"].pop()["key"] == "estimate"
    path.write_text(json.dumps(model))
    original = path.read_bytes()
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.locator("output").filter(has_text="Review removal").wait_for()
            page.locator("#transfer summary").click()
            if reset_first:
                page.get_by_role("group", name="Order · journal").get_by_role(
                    "button", name="Reset order", exact=True
                ).press("Enter")
                page.get_by_role("button", name="Move y earlier").press("Enter")
                gap = page.get_by_label("gap", exact=True)
                gap.fill("invalid")
                page.locator("#repair").press("Enter")
                page.locator("output").filter(has_text="whole pixels").wait_for()
                assert page.locator("#repair").evaluate("e=>e===document.activeElement")
                gap.fill("")
            page.locator("#repair").press("Enter")
            save()
            group = load(path)["root"]["children"][-1]
            assert group["key"] == "journal"
            assert [child["key"] for child in group["children"]] == (
                ["y", "x", "record"] if reset_first else ["record"]
            )
            page.locator("#resetGroups").press("Enter")
            save()
            assert load(path) == model and path.read_bytes() == original
            assert not errors, errors
        finally:
            process.terminate()


def repair_fresh_order(page, root, source):
    """A reset followed by keyboard reordering supersedes the saved order."""

    root.mkdir()
    path = root / "surface.json"
    base = json.loads(Path(source).read_bytes())
    children = base["root"]["children"]
    children.extend(
        [
            {"kind": "row", "key": "footer", "children": []},
            {"kind": "column", "key": "journal", "children": []},
        ]
    )
    path.write_text(json.dumps(base))
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.get_by_role("button", name="Move journal earlier").press("Enter")
            page.locator("#transfer summary").click()
            page.select_option("#component", "estimate")
            page.select_option("#destination", "journal")
            page.locator("#move").press("Enter")
            page.wait_for_selector("#save:enabled")
            page.locator("#save").press("Enter")
            page.locator("output").filter(has_text="Saved").wait_for()
        finally:
            process.terminate()
    children.pop()
    path.write_text(json.dumps(base))
    with launch(root) as process:
        try:
            page.goto(process.stdout.readline().strip())
            page.locator("output").filter(has_text="Review removal").wait_for()
            page.get_by_role("button", name="Reset order", exact=True).press("Enter")
            page.get_by_role("button", name="Move footer earlier").press("Enter")
            page.locator("#transfer summary").click()
            page.locator("#repair").press("Enter")
            page.wait_for_selector("#save:enabled")
            page.locator("#save").press("Enter")
            page.locator("output").filter(has_text="Saved").wait_for()
            assert [x.get("key") for x in load(path)["root"]["children"]] == [
                None,
                "record",
                "footer",
                "estimate",
            ]
        finally:
            process.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        root = Path(tmp) / "project"
        root.mkdir()
        shutil.copyfile(sys.argv[1], root / "surface.json")
        code = b"# Keep this comment\nraise RuntimeError('Never import')\n"
        (root / "app.py").write_bytes(code)
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(6000)
        capture = Path(sys.argv[2]) if len(sys.argv) > 2 else None
        if capture:
            capture.mkdir()
        check(page, root, capture)
        with launch(root, "off") as process:
            try:
                page.goto(process.stdout.readline().strip())
                page.get_by_label("gap", exact=True).fill("32px")
                page.get_by_text("Review", exact=True).click()
                page.get_by_text("Save", exact=True).click()
                page.locator("output").filter(
                    has_text="Saved · Undo and redo"
                ).wait_for()
                assert load(root / "surface.json")["tokens"]["gap"] == "32px"
            finally:
                process.terminate()
        for reset in (False, True):
            repair_groups(page, Path(tmp) / f"repair-{reset}", sys.argv[1], reset)
        repair_fresh_order(page, Path(tmp) / "fresh", sys.argv[1])
        browser.close()
        assert (root / "app.py").read_bytes() == code
        print(
            "Studio review, undo, discard, restart, redo, reopen, stale refusal and source preservation passed"
        )

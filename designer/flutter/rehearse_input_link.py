"""Connect an unstored form input to a verified record picker, then run without studio."""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange

SOURCE = b"""from dataclasses import dataclass
from typing import Annotated
import hug

@dataclass
class Activity:
    title: str
    archived: bool = False

db = hug.store.sqlite("draft.sqlite3")
activities = db.collection("activities", Activity)
ActivityID = Annotated[int, hug.Reference(activities, label='title', archived="archived")]

@dataclass
class Draft:
    activity: int  # Keep this comment.

def choose(draft: Draft) -> int:
    return draft.activity
""".replace(b"\n", b"\r\n")
CHANGED = SOURCE.replace(b"activity: int", b"activity: ActivityID")


def approve(page, label, op):
    expect(button(page, label)).to_be_disabled()
    page.get_by_role(
        "checkbox",
        name="I reviewed access and confirmed this input record is not stored",
    ).dispatch_event("click")
    with exchange(page, "op", op) as response:
        click(page, label)
    assert response.value.json()["result"]["saved"]


def drag(page):
    def center(label):
        b = button(page, label).bounding_box()
        return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

    a = center("Link activity")
    b = center("Activity · title")
    page.mouse.move(*a)
    page.mouse.down()
    page.mouse.move(*b, steps=18)
    page.mouse.up()


def trial(browser, root, studio, app):
    path = root / "file.py"
    path.write_bytes(SOURCE)
    if studio:
        with visit(
            browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
        ) as page:
            page.set_viewport_size({"width": 1520, "height": 1320})
            for cancel in [True, False]:
                click(page, "Data model")
                click(page, "Draft")
                expect(button(page, "Link activity")).to_be_enabled()
                if cancel:
                    click(page, "Link activity")
                with exchange(page, "op", "reference_link") as review:
                    if cancel:
                        button(page, "Activity · title").last.dispatch_event("click")
                    else:
                        drag(page)
                proposal = review.value.json()["result"]
                assert (
                    proposal["link_change"]
                    and "- int\n+ ActivityID" in proposal["diff"]
                )
                assert "choose(draft.activity)" in str(proposal["review"])
                assert path.read_bytes() == SOURCE
                if cancel:
                    click(page, "Cancel")
                else:
                    approve(page, "Save input link", "reference_link")
            assert path.read_bytes() == CHANGED
            for action, expected in [("Undo", SOURCE), ("Redo", CHANGED)]:
                expect(button(page, action)).to_be_enabled()
                click(page, action)
                approve(page, action + " link", "adaptive_undo")
                assert path.read_bytes() == expected
        assert not (root / "draft.sqlite3").exists()
    else:
        path.write_bytes(CHANGED)
    subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            """import runpy
d=runpy.run_path("file.py")
for n in ("Bench","Bench"): d["activities"].add(d["Activity"](n))
""",
        ],
        cwd=root,
        check=True,
        timeout=15,
    )
    with visit(browser, root, [app, "hug", "web", "--no-open", "file.py"]) as page:
        page.get_by_role("button", name=re.compile("^Choose .*Activity")).click()
        expect(button(page, "Bench · ID 1")).to_be_enabled()
        click(page, "Bench · ID 2")
        click(page, "Choose")
        expect(page.get_by_text("2", exact=True).first).to_be_attached()
    print(
        "Selected second duplicate and returned integer ID 2 in app-only environment."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--studio", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as client:
        browser = client.chromium.launch()
        trial(browser, Path(temp), args.studio, args.app_launcher)
        browser.close()

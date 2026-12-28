"""Check a public reference label edit, its history and a new app process."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange

SOURCE = b"""from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
import hug
from hug import sync

Path('imported').touch()

@dataclass
class Activity:
    title: str
    nickname: str

db=hug.store.sqlite("journal.db")
activities=db.collection("activities", Activity)
ActivityID=Annotated[int,hug.Reference(activities, label="title")] # untouched-canary

@dataclass
class Event:
    activity: ActivityID

events=db.collection("events", Event)
model=sync.model(activities, events)

def record(activity: ActivityID):
    events.add(Event(activity))
    return "Recorded"

def add(title:str,nickname:str):
    return activities.add(Activity(title,nickname))
""".replace(b"\n", b"\r\n")
CHANGED = SOURCE.replace(b'label="title"', b'label="nickname"')


def review(page, history=None):
    if not history:
        click(page, "Data model")
        click(page, "Event")
        expect(
            page.get_by_text("Sync model · Activity · Event", exact=True)
        ).to_be_attached()
    op = "adaptive_undo" if history else "reference_label"
    with exchange(page, "op", op) as response:
        click(page, history or "Review nickname as activity label")
    data = response.value.json()["result"]
    assert data["label_change"] and data["scope"] == "file.py"
    assert "untouched-canary" not in str(data) and "journal.db" not in str(data)
    assert "record(activity)" in str(data["review"]) and "Event.activity" in str(
        data["review"]
    )
    assert '"title"' in data["diff"] and '"nickname"' in data["diff"]
    return op, history + " label change" if history else "Save picker label"


def save(page, op, label, stale=False):
    expect(button(page, label)).to_be_disabled()
    page.get_by_role(
        "checkbox", name="I reviewed who may see the new label"
    ).dispatch_event("click")
    with exchange(page, "op", op) as result:
        click(page, label)
    if stale:
        assert not result.value.json()["ok"]
    else:
        assert result.value.json()["result"]["saved"]


def standalone(browser, root, app):
    def python(code):
        subprocess.run(
            [
                app,
                "python",
                "-IB",
                "-c",
                "import runpy; ns=runpy.run_path('file.py'); " + code,
            ],
            cwd=root,
            check=True,
            timeout=20,
        )

    python("ns['add']('One','Same'); ns['add']('Two','Same')")
    with visit(browser, root, [app, "hug", "web", "--no-open", "file.py"]) as page:
        expect(button(page, "Choose Activity")).to_be_enabled()
        click(page, "Choose Activity")
        expect(button(page, "Same · ID 1")).to_be_enabled()
        click(page, "Same · ID 2")
        expect(button(page, "Change Activity")).to_be_enabled()
        python("assert not ns['events'].recent().items")
        click(page, "Record")
        expect(page.get_by_text("Recorded", exact=True).first).to_be_attached()
    python("assert [e.activity for e in ns['events'].recent().items]==[2]")
    print(
        "Reopened independently. Duplicate labels retained identity and saved one event against ID 2."
    )


def trial(browser, root, launcher):
    path = root / "file.py"
    path.write_bytes(SOURCE)
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        page.set_viewport_size({"width": 1450, "height": 1350})
        review(page)
        click(page, "Cancel")
        assert path.read_bytes() == SOURCE
        for action, expected in [(None, CHANGED), ("Undo", SOURCE), ("Redo", CHANGED)]:
            save(page, *review(page, action))
            assert path.read_bytes() == expected
        inverse = review(page, "Undo")
        outside = CHANGED + b"# outside\r\n"
        path.write_bytes(outside)
        save(page, *inverse, stale=True)
        assert path.read_bytes() == outside
        assert set(root.iterdir()) == {path}
    print(
        "Verified review, cancel, save, CRLF and comment preservation, undo, redo and external conflict."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("studio", type=Path)
    parser.add_argument("--app-launcher", type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as client:
        browser = client.chromium.launch()
        trial(browser, Path(temp), options.studio.resolve())
        if options.app_launcher:
            standalone(browser, Path(temp), options.app_launcher.resolve())
        browser.close()

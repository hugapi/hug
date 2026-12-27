"""Exercise keyboard confirmation and lazy table updates on an installed app."""

import argparse
import re
import runpy
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

web = runpy.run_path(str(Path(__file__).with_name("test_browser.py")))
SOURCE = """\
from pathlib import Path

import hug

items = ["Blue sample"]

def mark(operation):
    with Path("calls").open("a") as log:
        print(operation, file=log)

def discard():
    mark("write")
    items.clear()
    return "Sample removed."

def history():
    mark("read")
    return [{"sample": item} for item in items]

@hug.page("/")
def home():
    removal = hug.form(discard, button="Remove sample", destructive=True)
    return hug.column(
        removal,
        hug.table(history, columns=["sample"], invalidate_on=removal.success),
    )
"""


def exercise(page, actions, root):
    prompt = page.get_by_text(
        "This action may permanently remove data. Continue?", exact=True
    ).first
    row = page.get_by_role("group", name=re.compile("History .*Blue sample"))
    calls = root / "calls"
    expect(row).to_be_attached()
    expect(
        page.get_by_role("group", name="Destructive action", exact=True)
    ).to_be_attached()

    def review():
        web["click"](page, "Remove sample")
        expect(prompt).to_be_attached()
        web["frames"](page)
        assert actions == ["open", "read"]
        assert calls.read_text().splitlines() == ["read"]

    for key in ("Escape", "Enter"):
        review()
        page.keyboard.press(key)
        expect(prompt).not_to_be_attached()
        expect(row).to_be_attached()

    review()
    page.keyboard.press("Tab")
    web["frames"](page)
    page.keyboard.press("Enter")
    expect(prompt).not_to_be_attached()
    expect(
        page.get_by_role(
            "group", name="New data available. Refresh to update.", exact=False
        )
    ).to_be_attached()
    expect(row).to_be_attached()
    assert actions == ["open", "read", "discard"]
    assert calls.read_text().splitlines() == ["read", "write"]
    web["click"](page, "Refresh")
    expect(page.get_by_role("group", name="History No entries yet.")).to_be_attached()
    expect(row).not_to_be_attached()
    assert actions == ["open", "read", "discard", "read"]
    assert calls.read_text().splitlines() == ["read", "write", "read"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=args.chromium) as browser,
    ):
        root = Path(folder)
        (root / "app.py").write_text(SOURCE, encoding="utf-8")
        command = [args.venv.resolve() / "bin/hug", "web"]
        with web["session"](browser, command, root, "app.py", 360) as (page, actions):
            exercise(page, actions, root)
        print("Confirmed one write, no implicit reload and one deliberate refresh.")

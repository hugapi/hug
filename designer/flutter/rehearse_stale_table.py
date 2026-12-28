"""Exercise a table Undo reviewed before a mapping appeared on disk."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_promotion import approve
from rehearse_visual import click, exchange

SOURCE = b"""import hug
from pathlib import Path

Path(__file__).with_suffix(".imported").touch()

def recent():
    return []

@hug.page("/")
def home():
    return hug.column(hug.table(recent, columns=["entry", "revision", "title"], page_size=20))
"""
LAYOUT = b"""[appearance."work/app.py:home/recent"]
version=1
rules={}
columns=["entry","title","revision"]
result={shared={kind="table"}}
"""


def trial(studio, browser, root):
    file = root / "work" / "app.py"
    file.parent.mkdir()
    file.write_bytes(SOURCE)
    layout = root / "hug.layout.toml"
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        click(page, "Table settings")
        click(page, "Move title up")
        click(page, "Review Python")
        approve(page)
        expect(button(page, "Undo")).to_be_enabled()
        current = file.read_bytes()
        assert current != SOURCE and not layout.exists()
        click(page, "Undo")
        expect(button(page, "Save changes")).to_be_disabled()
        layout.write_bytes(LAYOUT)
        with exchange(page, "op", "reverse") as reply:
            approve(page)
        response = reply.value.json()
        assert not response["ok"], "Stale Undo accepted"
        expect(page.get_by_text(response["error"], exact=True)).to_be_attached()
    assert file.read_bytes() == current and layout.read_bytes() == LAYOUT
    assert not file.with_suffix(".imported").exists()
    print(
        "Stale table Undo refused without imports or overwriting the nested page or newly mapped view."
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(Path(sys.argv[1]).resolve(), browser, Path(tmp))

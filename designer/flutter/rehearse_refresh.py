"""Author and remove an explicit read edge in disposable installed apps."""

import argparse
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, safe

SOURCE = b"""from dataclasses import dataclass
from pathlib import Path
import hug

Path("imported").touch()

@dataclass
class Part:
    label: str

_parts: list[Part] = []

def register(item: str) -> str:
    if item == "bad":
        raise hug.InputError("item", "Choose a valid part.")
    with Path("trace").open("a") as log:
        log.write("w")
    _parts.append(Part(item))
    return "Saved"

def stock() -> list[Part]:
    with Path("trace").open("a") as log:
        log.write("r")
    if Path("interrupt").exists():
        raise RuntimeError("private-example")
    return list(_parts)

# private-example
""".replace(b"\n", b"\r\n")
LINKED = SOURCE + b"hug.refresh(stock, after=register)\r\n"


def connect(page, source, remove=False, stale=False):
    page.set_viewport_size({"width": 1480, "height": 1650})
    click(page, "Stock Result" if remove else "Register Form")
    click(page, "Refresh connections")
    page.get_by_role("checkbox", name="After register succeeds").dispatch_event("click")
    with exchange(page, "op", "adaptive_refresh") as response:
        click(page, "Review Python")
    result = response.value.json()["result"]
    assert "hug.refresh(stock, after=register)" in result["diff"]
    assert "private-example" not in str(result)
    assert source.read_bytes() == (LINKED if remove else SOURCE)
    expect(button(page, "Save changes")).to_be_disabled()
    page.get_by_role("checkbox", name="I reviewed the Python").dispatch_event("click")
    if stale:
        source.write_bytes(SOURCE + b"# external\r\n")
    with exchange(page, "op", "adaptive_refresh") as saved:
        click(page, "Save changes")
    if stale:
        assert not saved.value.json()["ok"]
        assert source.read_bytes() == SOURCE + b"# external\r\n"
        return
    assert saved.value.json()["result"]["saved"]
    assert source.read_bytes() == (SOURCE if remove else LINKED)
    expect(button(page, "Undo")).to_be_enabled()


def app(browser, root, launcher):
    with visit(browser, root, [launcher, "hug", "web", "--no-open", "file.py"]) as page:
        page.set_viewport_size({"width": 1460, "height": 1380})

        def check(text, events):
            deadline = time.monotonic() + 8
            while (
                text not in (snapshot := safe(page))
                or not (root / "trace").exists()
                or (root / "trace").read_text() != events
            ):
                assert time.monotonic() < deadline, (text, snapshot)
                page.wait_for_timeout(40)
            assert (root / "trace").read_text() == events

        check("No entries yet.", "r")
        enter(page, "Item", "bad")
        click(page, "Register")
        check("Choose a valid part.", "r")
        enter(page, "Item", "Oak")
        click(page, "Register")
        check("Oak", "rwr")
        (root / "interrupt").touch()
        enter(page, "Item", "Pine")
        click(page, "Register")
        check("Could not read entries", "rwrwr")
        (root / "interrupt").unlink()
        click(page, "Refresh")
        check("Pine", "rwrwrr")


def trial(root, browser, studio, launcher):
    source = root / "file.py"
    command = [studio, "hug", "design", "--web", "--no-open", "file.py"]
    for stale in [True, False]:
        source.write_bytes(SOURCE)
        with visit(browser, root, command) as page:
            connect(page, source, stale=stale)
            if stale:
                continue
            for action, data in [("Undo", SOURCE), ("Redo", LINKED)]:
                with exchange(page, "op", "adaptive_undo") as reviewed:
                    click(page, action)
                proposal = reviewed.value.json()["result"]
                assert proposal["refresh_history"] and proposal["scope"] == source.name
                assert proposal["review"] and "private-example" not in str(proposal)
                expect(button(page, action + " Python")).to_be_disabled()
                page.get_by_role(
                    "checkbox", name="I reviewed the Python"
                ).dispatch_event("click")
                with exchange(page, "op", "adaptive_undo") as saved:
                    click(page, action + " Python")
                assert saved.value.request.post_data_json == {
                    "op": "adaptive_undo",
                    "acknowledged": True,
                    "digest": proposal["digest"],
                }
                assert saved.value.json()["result"]["saved"]
                expect(
                    button(page, "Redo" if action == "Undo" else "Undo")
                ).to_be_enabled()
                assert source.read_bytes() == data
    assert set(root.iterdir()) == {source}
    app(browser, root, launcher)
    (root / "imported").unlink()
    with visit(browser, root, command) as page:
        connect(page, source, remove=True)
    assert not (root / "imported").exists()
    assert (root / "trace").read_text() == "rwrwrr"
    print(
        "Verified inert connect, stale refusal, undo, redo, independent reads, retry and disconnect."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            trial(
                Path(folder),
                browser,
                args.launcher.resolve(),
                args.app_launcher.resolve(),
            )
        finally:
            browser.close()

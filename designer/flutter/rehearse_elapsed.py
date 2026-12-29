"""Design elapsed intervals in a local loan log; run with only Hug and Flutter."""

import argparse
import re
import sys
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick, safe

MODULE = "loans.py"
SOURCE = b"""from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

Path("imported").touch()


@dataclass
class Loan:
    tool: str
    started: datetime
    finished: datetime | None = None


_start = datetime(2026, 4, 3, 10, tzinfo=UTC)
_loans: list[Loan] = [
    Loan("Gouge", _start, datetime(2026, 4, 3, 10, 15, tzinfo=UTC)),
    Loan("Awl", _start),
]


def lend(loan: Loan):
    Path("submitted").touch()
    _loans.append(loan)


def recent() -> list[Loan]:
    return _loans
"""
VIEW = {
    "shared": {"kind": "table"},
    "targets": {
        "web+narrow": {
            "kind": "table",
            "time": "started",
            "clock": "elapsed",
            "end": "finished",
        }
    },
}


def design(page, root):
    page.set_viewport_size({"width": 1520, "height": 1650})
    review = button(page, "Review changes")
    expect(review).to_be_disabled()
    click(page, "Recent Result")
    click(page, "Table")
    click(page, "Result target Shared")
    pick(page, "Result renderer", "Web")
    pick(page, "Result width", "Narrow")
    pick(page, "Absolute", "Elapsed")
    click(page, "started")
    pick(page, "End field", "finished")
    expect(button(page, "End field finished")).to_be_attached()
    click(page, "Reset end")
    expect(button(page, "End field Until now")).to_be_attached()
    pick(page, "End field", "finished")
    expect(button(page, "End field finished")).to_be_attached()
    with exchange(page, "op", "adaptive_layout") as checked:
        review.click()
    sent = checked.value.request.post_data_json
    assert sent["visual"]["results"] == {f"{MODULE}:recent": VIEW}
    receipt = checked.value.json()["result"]
    save = button(page, "Save changes")
    expect(save).to_be_enabled()
    assert "web+narrow" in receipt["diff"] and "finished" in receipt["diff"]
    assert set(root.iterdir()) == {root / MODULE}
    with exchange(page, "op", "adaptive_layout") as saved:
        save.click()
    assert saved.value.request.post_data_json == {**sent, "digest": receipt["digest"]}
    assert saved.value.json()["result"]["saved"]
    expect(review).to_be_disabled()
    path = root / "hug.layout.toml"
    raw = path.read_bytes()
    assert (
        tomllib.loads(raw.decode())["visual"][MODULE]["results"]
        == sent["visual"]["results"]
    )
    assert set(root.iterdir()) == {root / MODULE, path}
    return raw


def app(page, root):
    page.set_viewport_size({"width": 1350, "height": 1280})
    ended = page.get_by_role("row", name="Tool, Gouge")
    running = page.get_by_role("row", name="Tool, Awl")
    expect(ended).to_have_count(1)
    expect(running).to_have_count(1)
    assert "15 min total" not in safe(page)
    assert (root / "imported").exists()
    calls = []
    page.on(
        "request", lambda req: calls.append("call") if req.method == "POST" else None
    )
    # Only this disposable browser page sees the test clock.
    page.clock.install(time=datetime(2026, 4, 3, 10, 10, 5, tzinfo=UTC))
    page.set_viewport_size({"width": 490, "height": 1520})
    total = ended.get_by_role("cell", name="15 min total")
    expect(total).to_be_attached()
    expect(running.get_by_role("cell", name="10 min elapsed")).to_be_attached()
    page.clock.fast_forward(65_000)
    expect(running.get_by_role("cell", name="11 min elapsed")).to_be_attached()
    expect(total).to_be_attached()
    page.set_viewport_size({"width": 1350, "height": 1280})
    expect(total).to_have_count(0)
    expect(
        ended.get_by_role("cell", name=re.compile("Finished, .*10:15"))
    ).to_be_attached()
    assert not calls and not (root / "submitted").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        (root / MODULE).write_bytes(SOURCE)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                layout = design(page, root)
            assert (root / MODULE).read_bytes() == SOURCE
            with visit(
                browser,
                root,
                [
                    args.app_launcher.resolve(),
                    "hug",
                    "web",
                    "--flutter",
                    "--no-open",
                    MODULE,
                ],
            ) as page:
                app(page, root)
            assert (root / MODULE).read_bytes() == SOURCE
            assert (root / "hug.layout.toml").read_bytes() == layout
        finally:
            browser.close()
    print(
        "Verified a narrow web override, one completed loan and one ongoing loan with no additional requests."
    )


if __name__ == "__main__":
    main()

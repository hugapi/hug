"""Review field context, draft guidance and changed local imports in installed studio."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_focus import prepare, review, running, stop
from rehearse_visual import MODULE, canvas, click, exchange, safe


def exercise(browser, root, start, target):
    original, _ = prepare(root)
    source = "from prices import rate\n" + original
    (root / MODULE).write_text(source, encoding="utf-8")
    prices = root / "prices.py"
    prices.write_text("rate = 2\n\ndef quote() -> int:\n    return rate\n")
    focus = {"kind": "field", "name": "create_activity", "field": "activity.author"}
    with visit(
        browser, root, [start, "hug", "design", "--web", "--no-open", target]
    ) as page:
        if target == ".":
            click(page, f"Design create_activity in app · {MODULE}")
        canvas(page)
        button(page, "Select Field activity.author").first.dispatch_event("click")
        click(page, "Run details")
        expect(page.get_by_text("Run context", exact=True)).to_be_attached()
        details = safe(page)
        assert "activities.py › create_activity › activity.author" in details, details
        assert (
            "list snapshot for activities.py:activities without calling it" in details
        )
        assert "Refresh after success · activities.py:create_activity" in details
        page.keyboard.press("Escape")
        expect(button(page, "Close")).to_have_count(0)
        click(page, "Activities Result")
        expect(button(page, "Move up")).to_be_enabled()
        click(page, "Move up")
        expect(button(page, "Review changes")).to_be_enabled()
        click(page, "Save before Run")
        expect(page.get_by_text("Run uses saved Python", exact=False)).to_be_attached()
        for action in ("Browser", "Desktop", "Trust and run"):
            expect(button(page, action)).to_have_count(0)
        click(page, "Close")
        click(page, "Undo")
        expect(button(page, "Run details")).to_be_enabled()
        button(page, "Select Field activity.author").first.dispatch_event("click")
        token = review(page, focus)
        prompt = page.get_by_role("alertdialog").aria_snapshot()
        assert (
            "direct top-level Python import candidates" in prompt
            and "external imports" in prompt
        ), prompt
        coverage = (
            "in the project inventory" if target == "." else "beside the selected file"
        )
        assert coverage in prompt, prompt
        prices.write_text(prices.read_text().replace("rate = 2", "rate = 3"))
        with exchange(page, "op", "adaptive_run") as stale:
            click(page, "Trust and run")
        assert stale.value.status == 409 and not stale.value.json()["ok"]
        expect(button(page, "Trust and run")).to_have_count(0)
        with exchange(page, "op", "runstatus") as checked:
            click(page, "Check status")
        assert checked.value.json()["result"] == {"running": False}
        click(page, "Close")
        assert review(page, focus) != token
        if target == MODULE:
            (root / "elsewhere.py").write_text(
                'import hug\n@hug.page("/")\ndef other():\n    return hug.text("Unrelated")\n'
            )
        assert not (root / "imported").exists()
        with exchange(page, "op", "adaptive_run") as event:
            click(page, "Trust and run")
        active = event.value.json()["result"]
        running(browser, active, focus)
        stop(page, active, dirty=False)
        assert (root / "imported").exists()
        assert not (root / "submitted").exists() and not (root / "calls").exists()
        assert (root / MODULE).read_text() == source and not (
            root / "hug.layout.toml"
        ).exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for target in (".", MODULE):
                root = Path(directory) / ("directory" if target == "." else "file")
                root.mkdir()
                exercise(browser, root, Path(sys.argv[1]).resolve(), target)
        finally:
            browser.close()
    print(
        "Field context and save guidance stayed inert. Changed dependency blocked launch. Fresh approval opened the field without submission."
    )

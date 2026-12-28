"""Exercise a nested placement split at 600px with one root layout."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick, safe

SOURCE = b"""import hug
from pathlib import Path

Path("loaded").touch()

def note(text: str):
    Path("written").touch()
    return text

@hug.page("/")
def home():
    return hug.column(hug.heading("Workshop"), hug.row(hug.form(note, key="entry")))
"""
FILE = "work/desk.py"
KEY = FILE + ":home/entry"
BASE = b"""# keep private configuration
[appearance.project]
version=1
rules={shared={scale=100}}
[appearance."work/"]
version=1
rules={shared={scale=110}}
[appearance."work/desk.py"]
version=1
rules={shared={scale=120}}
[appearance."work/desk.py:home"]
version=1
rules={shared={scale=130}}
[appearance."work/desk.py:home/entry"]
version=1
rules={narrow={scale=150}}
"""


def trial(browser, studio, root):
    (root / "work").mkdir()
    (root / FILE).write_bytes(SOURCE)
    layout = root / "hug.layout.toml"
    layout.write_bytes(BASE)
    with visit(
        browser, root, [studio, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        page.set_viewport_size({"width": 1580, "height": 1590})

        def compare(parent, local):
            click(page, "Compare page sizes")
            pick(page, "Select layer", "form note · 0.1.0")
            for n, scale in [(1, parent), (2, 150 if local else parent)]:
                click(page, f"Preview {n} style sources")
                count = 5 if local and n == 2 else 4
                click(page, f"Show all {count} text size sources")
                expect(button(page, "Hide earlier text size sources")).to_be_attached()
                text = safe(page)
                for fact in (
                    "100% from project · shared",
                    "110% from work/ · shared",
                    f"Text size · {scale}%",
                    "120% from work/desk.py · shared",
                ):
                    assert fact in text, text
                assert (KEY + " · narrow" in text) == (count == 5), text
                assert f"{FILE}:home · shared" in text, text
                click(page, "Close")
            click(page, "Close page preview")

        compare(130, True)
        changed = BASE.replace(b"scale=130", b"scale=90")
        layout.write_bytes(changed)
        with exchange(page, "op", "open") as opened:
            click(page, "Reload from disk")
        assert (
            opened.value.json()["result"]["appearance"][-1]["rules"]["shared"]["scale"]
            == 90
        )
        expect(button(page, "Compare page sizes")).to_be_enabled()
        compare(90, True)
        click(page, "Style form · entry")
        click(page, "Reset control styles")
        click(page, "Review styles")
        page.get_by_role("checkbox", name="I reviewed the page styles").dispatch_event(
            "click"
        )
        click(page, "Save changes")
        expect(button(page, "Undo")).to_be_enabled()
        reset = layout.read_bytes()
        assert reset == changed.replace(b"{narrow={scale=150}}", b"{  }"), reset
        compare(90, False)
        assert not (root / "loaded").exists()
        assert (root / FILE).read_bytes() == SOURCE
    runtime = studio.with_name("app-only")
    sizes = []
    for rules in [BASE, changed, reset]:
        layout.write_bytes(rules)
        out = subprocess.check_output(
            [
                runtime,
                "hug",
                "library",
                "work.desk",
                "--root",
                ".",
                "--project",
                "--json",
            ],
            cwd=root,
        )
        revision = json.loads(out)["module_review"]
        with visit(
            browser,
            root,
            [
                runtime,
                "hug",
                "web",
                "--no-open",
                "--project-review",
                revision,
                "--page",
                "/",
                FILE,
            ],
        ) as app:
            field = app.get_by_role("textbox", name="Text")
            expect(field).to_be_attached()
            field.fill("Clay")
            heights = []
            for width in [900, 390, 600, 599, 900]:
                app.set_viewport_size({"width": width, "height": 950})
                app.wait_for_timeout(200)
                expect(field).to_have_value("Clay")
                heights.append(field.bounding_box()["height"])
            sizes.append(heights)
            print("Independent heights", heights, flush=True)
            assert heights[0] == heights[2] == heights[4] and heights[1] == heights[3]
            assert (heights[1] > heights[0]) == (rules != reset)
            assert not (root / "written").exists()

    assert (
        sizes[0][0] > sizes[1][0] == sizes[2][0]
        and sizes[0][1] == sizes[1][1] > sizes[2][1]
    ), sizes


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(browser, Path(sys.argv[1]).resolve(), Path(tmp))

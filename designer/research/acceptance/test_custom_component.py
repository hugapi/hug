"""Trace one shared print collection notice from two layouts back to Python."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

DESIGNER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DESIGNER / "tests"))
from test_runtime import HUG, RUNTIME, SUFFIX, server

STUDIO = (DESIGNER / "examples/studio/app.py").read_text(encoding="utf-8").encode()
# The same misplaced subheading appears below two different H2s.
COMPONENT = b'''def collection(*, desk: str, hours: str):
    """Internal draft notes.

    Designer: Tell visitors where to collect dry prints.
    Designer.hours: Give staffed times after the ink has dried.
    """
    return hug.column(
        hug.heading(desk, level=4),
        hug.text(hours),
        hug.text("Keep prints flat on the way home."),
    )


'''
START = b'@hug.page("/")'
END = b'    )\n\n\n@hug.page("/studio")'
FIRST = b'        collection(desk="Workshop pickup", hours="Saturday from noon"),\n'
SECOND = b'        collection(desk="Member pickup", hours="Tuesday from 16:00"),\n'
APP = (
    STUDIO.replace(b"import hug\n", b'import hug\n\nopen("imported", "w").close()\n')
    .replace(START, COMPONENT + START)
    .replace(END, FIRST + END)
)
PLACED = APP.removesuffix(b"    )\n") + SECOND + b"    )\n"
FIXED = PLACED.replace(b"heading(desk, level=4)", b"heading(desk, level=2)")
RULE = "Carry dry prints in a flat folder."
FINAL = FIXED.replace(b"Keep prints flat on the way home.", RULE.encode())
LINE = APP[: APP.index(b"def collection(")].count(b"\n") + 1


class PrintCollection(unittest.TestCase):
    def test_debug_shared_heading(self):
        self.assertNotEqual(
            Path(RUNTIME), Path(sys.executable), "Set GUIBUILDER_HUG_ONLY_PYTHON"
        )
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = root / "app.py"
        app.write_bytes(APP)
        pw = self.enterContext(sync_playwright())
        browser = getattr(pw, os.getenv("GUIBUILDER_BROWSER", "chromium")).launch()
        self.addCleanup(browser.close)
        with (
            server(
                root, HUG, "design", "app.py", "--no-open", python=sys.executable
            ) as url,
            browser.new_page() as p,
        ):
            p.set_default_timeout(6000)
            p.goto(url.geturl())
            d = p.get_by_role("dialog")
            preview = p.frame_locator("#preview")
            proposed = d.frame_locator("iframe").locator(
                "[data-hug-section=collection]"
            )

            def approve(before, after):
                self.assertEqual(app.read_bytes(), before)
                save = d.get_by_role("button", name="Save page change")
                expect(save).to_be_disabled()
                d.get_by_role("checkbox").press("Space")
                save.press("Enter")
                expect(d).to_be_hidden()
                self.assertEqual(app.read_bytes(), after)

            d.get_by_role("button", name=re.compile(r"^studio\b")).press("Enter")
            search = p.get_by_label("Search components")
            search.fill("staffed")
            search.press("Tab")
            add = p.get_by_role("button", name="Add section · collection")
            expect(add).to_be_focused()
            expect(add).to_contain_text("Tell visitors where to collect dry prints.")
            p.keyboard.press("Enter")
            expect(d.get_by_label("Section function")).to_have_value("collection")
            expect(d).not_to_contain_text("Internal draft notes")
            review = d.get_by_role("button", name="Review insertion")
            desk = d.get_by_label("desk · Heading")
            desk.fill(" ")
            expect(review).to_be_disabled()
            desk.fill("Member pickup")
            desk.press("Tab")
            hours = d.get_by_label("hours · Text")
            expect(hours).to_be_focused()
            expect(hours).to_have_accessible_description(
                "Give staffed times after the ink has dried."
            )
            p.keyboard.type("Tuesday from 16:00")
            review.press("Enter")
            expect(d.locator("pre")).to_contain_text(SECOND.decode().strip())
            expect(proposed.locator("h4")).to_have_text("Member pickup")
            approve(APP, PLACED)

            report = p.get_by_role("button", name="Accessibility and behavior")
            selected = p.locator('#tree [data-key="0.4"]')
            info = p.locator("#properties")

            def inspect(title, level):
                expect(preview.locator(f"h{level}", has_text=title)).to_have_count(1)
                report.press("Enter")
                expect(
                    d.get_by_role("button", name=f"H{level} · {title}")
                ).to_contain_text("Shared section")
                warning = d.get_by_role("button", name="Check heading level")
                if level == 4:
                    expect(warning).to_contain_text("H2 is followed by H4")
                    expect(warning).to_contain_text(title)
                    warning.press("Enter")
                else:
                    expect(warning).to_have_count(0)
                    d.get_by_role("button", name=f"H2 · {title}").press("Enter")
                expect(selected).to_be_focused()
                expect(selected).to_have_attribute("aria-current", "true")
                expect(info).to_contain_text(f"app.py:{LINE}")
                expect(info).to_contain_text(title)

            inspect("Member pickup", 4)
            source = info.get_by_role("button", name="View section source")
            source.press("Enter")
            expect(d.get_by_label("Source location")).to_have_value(f"app.py:{LINE}")
            p.keyboard.press("Escape")
            expect(source).to_be_focused()
            info.get_by_role("button", name="welcome · 0.4").press("Enter")
            expect(selected).to_be_focused()
            inspect("Workshop pickup", 4)
            app.write_bytes(FIXED)
            expect(p.locator("#status")).to_have_text(
                "Reloaded from disk", timeout=10000
            )
            expect(selected).to_be_focused()
            expect(selected).to_have_attribute("aria-current", "true")
            inspect("Workshop pickup", 2)
            info.get_by_role("button", name="studio · 0.4").press("Enter")
            expect(selected).to_be_focused()
            inspect("Member pickup", 2)

            # Stay in the same editor after the Python repair. Review both calls.
            info.get_by_role("button", name="Edit shared text").press("Enter")
            d.get_by_label("Shared text", exact=True).fill(RULE)
            d.get_by_role("button", name="Review shared change").press("Enter")
            expect(d.locator("pre")).to_contain_text(RULE)
            expect(proposed.locator("h2")).to_have_text("Member pickup")
            expect(proposed).to_contain_text(RULE)
            pages = d.get_by_label("Preview affected page")
            expect(pages.locator("option")).to_have_count(2)
            pages.press("End")
            expect(proposed.locator("h2")).to_have_text("Workshop pickup")
            expect(proposed).to_contain_text(RULE)
            approve(FIXED, FINAL)
            self.assertEqual(list(root.iterdir()), [app])

        with (
            server(
                root,
                Path(RUNTIME).with_name("hug" + SUFFIX),
                "dev",
                "app.py",
                python=RUNTIME,
            ) as url,
            browser.new_page(java_script_enabled=False) as p,
        ):
            for path, title, hours in [
                ("/", "Workshop pickup", "Saturday from noon"),
                ("/studio", "Member pickup", "Tuesday from 16:00"),
            ]:
                self.assertEqual(p.goto(url.geturl().rstrip("/") + path).status, 200)
                expect(p.get_by_role("heading", level=2, name=title)).to_be_visible()
                expect(
                    p.get_by_role("heading", name=re.compile("pickup$"))
                ).to_have_count(1)
                expect(p.get_by_text(hours, exact=True)).to_be_visible()
                expect(p.get_by_text(RULE, exact=True)).to_be_visible()
                expect(p.get_by_role("heading", level=4)).to_have_count(0)
                expect(p.get_by_text("Botanical posters", exact=True)).to_be_visible()
                expect(p.locator("body")).not_to_contain_text("Give staffed times")
                expect(p.locator("body")).not_to_contain_text("Internal draft notes")
            self.assertTrue((root / "imported").exists())
            self.assertEqual(app.read_bytes(), FINAL)


if __name__ == "__main__":
    unittest.main()

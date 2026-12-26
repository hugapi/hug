"""Author an orchard journal, then follow the saved pages using Hug alone."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import test_manage_runtime
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

SOURCE = (HERE / "blog/app.py").read_bytes()
PRIVATE = "held-for-fact-checking"
PRIVATE_SOURCE = f'\n_private_draft = "{PRIVATE}"\n'.encode()
TRIPWIRE = PRIVATE_SOURCE + b'open("imported", "w").close()\n'
ADDITION = b"""

@hug.page("/archive")
def archive():
    return hug.column(
        hug.heading("November notebook"),
    )
"""
FIRST = ("A shelf of stars", "24 November", "Rows of dew caught the beam of my lamp.")
SECOND = (
    "Moths & <moonlight>",
    "9 November",
    "Three winter moths rested on the shed door.",
)
REVISION = "Four winter moths rested on the shed door."
CREDIT = "Field notes by Kit Lark."
BYLINE = "Field notes by Kit Lark. Edited by Inez Vale."
MENU = [("Journal", "/"), ("November", "/archive"), ("About", "/about")]
SITE = b"""hug.site(
    navigation=[
        ("Journal", "/"),
        ("November", "/archive"),
        ("About", "/about"),
    ],
    accent="#245c90",
    font="serif-headings",
    spacing="spacious",
)
"""


def append_entry(data, values):
    title, date, text = map(json.dumps, values)
    line = f"        entry(headline={title}, dateline={date}, story={text}),\n"
    assert data.endswith(b"    )\n")
    return data[:-6] + line.encode() + data[-6:]


ATTACHED = SOURCE + ADDITION
EARLY = append_entry(ATTACHED, FIRST)
LATE = append_entry(EARLY, SECOND)
EDITION = LATE.replace(b"import hug\n", b"import hug\n" + SITE)
CORRECTED = EDITION.replace(SECOND[2].encode(), REVISION.encode())
CREDITED = CORRECTED.replace(CREDIT.encode(), BYLINE.encode())
REDESIGN = (
    CREDITED.replace(b"#245c90", b"#175348")
    .replace(b"serif-headings", b"serif")
    .replace(b"spacious", b"compact")
    .replace(b'"November",', b'"Earlier notes",')
)


class OrchardJournal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Night shift "))
        )
        self.source = self.root / "app.py"

    def files(self, expected):
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["app.py"])
        self.assertEqual(self.source.read_bytes(), expected)

    def launch(self):
        return server(
            self.root, HUG, "design", "app.py", "--no-open", python=sys.executable
        )

    def open_page(self, url, page, name):
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda req: (
                errors.append("unexpected origin")
                if not req.url.startswith(f"http://{url.netloc}/")
                else None
            ),
        )
        page.set_default_timeout(6500)
        page.goto(url.geturl())
        self.page = page
        self.dialog = page.get_by_role("dialog")
        self.dialog.get_by_role("button", name=name).press("Enter")
        expect(page.locator("#function")).to_have_text(name)
        self.frame = page.frame_locator("#preview")
        self.inert(self.frame)

    def inert(self, frame):
        expect(frame.locator("h1")).to_be_visible()
        expect(
            frame.locator("form, [href], script, img, iframe, moonlight")
        ).to_have_count(0)
        expect(frame.locator("body")).not_to_contain_text(PRIVATE)

    def manage(self, name):
        self.page.get_by_role("button", name="Manage page").press("Enter")
        self.dialog.get_by_role("button", name=name, exact=True).press("Enter")

    def approve(self, before, after, save="Save page change"):
        panel = self.dialog
        button = panel.get_by_role("button", name=save, exact=True)
        expect(button).to_be_disabled()
        patch = "\n".join(panel.locator("pre > span").all_text_contents()) + "\n"
        self.assertNotIn(PRIVATE, patch)
        self.assertEqual(
            test_manage_runtime.ManageRuntime.replay(self, before, patch), after
        )
        self.files(before)
        panel.get_by_role("checkbox").press("Space")
        expect(button).to_be_enabled()
        button.press("Enter")
        expect(panel).to_be_hidden()
        expect(self.page.locator("#status")).to_have_text("Saved")
        self.files(after)
        self.inert(self.frame)

    def new_archive(self):
        self.manage("Add page to this file")
        self.page.get_by_label("Page heading").fill("November notebook")
        create = self.dialog.get_by_role("button", name="Create draft")
        # The choice of identity provider is loaded asynchronously.
        expect(create).to_be_enabled()
        create.press("Enter")
        expect(self.frame.locator("h1")).to_have_text("November notebook")
        self.inert(self.frame)
        self.page.keyboard.press("Control+s")
        self.approve(SOURCE, ATTACHED, "Save changes")

    def post(self, values, before, after, position):
        self.page.get_by_label("Search components").fill("story")
        self.page.get_by_role("button", name="Add section · entry").press("Enter")
        panel = self.dialog
        panel.get_by_label("Position").select_option(str(position))
        review = panel.get_by_role("button", name="Review insertion")
        expect(review).to_be_disabled()
        for field, value in zip(
            ("headline · Heading", "dateline · Text", "story · Text"), values
        ):
            panel.get_by_label(field).fill(value)
        review.press("Enter")
        self.approve(before, after)
        expect(self.frame.locator("h2").last).to_have_text(values[0])

    def theme(self, redesign):
        self.manage("Site appearance")
        d = self.dialog
        review = d.get_by_role("button", name="Review site changes")
        if redesign:
            d.get_by_label("Label for /archive").fill("Earlier notes")
            d.get_by_label("Typography").select_option("serif")
            d.get_by_label("Spacing").select_option("compact")
            d.get_by_label("Accent color").fill("#175348")
        else:
            d.get_by_label("Accent color").fill("#eeeeee")
            expect(d.locator(".warning")).to_contain_text("darker")
            expect(review).to_be_disabled()
            d.get_by_role("button", name="Classic blue").press("Enter")
            d.get_by_label("Spacing").select_option("spacious")
            for label, path in MENU:
                d.get_by_label("Page to link").select_option(path)
                d.get_by_role("button", name="Add link").press("Enter")
                d.get_by_label("Label for " + path, exact=True).fill(label)
        sample = self.page.frame_locator("iframe[title='Site preview']")
        expect(sample.locator("nav span")).to_have_text(
            ["Journal", "Earlier notes" if redesign else "November", "About"]
        )
        self.inert(sample)
        expect(review).to_be_enabled()
        review.press("Enter")
        if redesign:
            self.approve(CREDITED, REDESIGN)
        else:
            self.approve(LATE, EDITION)

    def test_build_and_redesign(self):
        self.source.write_bytes(SOURCE)
        with self.launch() as url, self.browser.new_page() as page:
            self.open_page(url, page, "about")
            self.new_archive()
            self.post(FIRST, ATTACHED, EARLY, 1)
            self.post(SECOND, EARLY, LATE, 2)
            self.theme(False)

        self.visit(EDITION)
        with self.launch() as url, self.browser.new_page() as page:
            self.open_page(url, page, "archive")
            self.revise()
            self.theme(True)
        self.visit(REDESIGN)

    def revise(self):
        d = self.dialog
        self.frame.get_by_text(SECOND[0]).click()
        self.page.get_by_role("button", name="Edit this use").press("Enter")
        d.get_by_label("Input to change").select_option(index=2)
        story = d.get_by_label("Text for this use")
        expect(story).to_have_value(SECOND[2])
        story.fill(REVISION)
        d.get_by_role("button", name="Review this use").press("Enter")
        self.approve(EDITION, CORRECTED)
        self.frame.get_by_text(SECOND[0]).click()
        self.page.get_by_role("button", name="Edit shared text").press("Enter")
        expect(d.locator("select option")).to_have_count(1)
        d.get_by_label("Shared text", exact=True).fill(BYLINE)
        d.get_by_role("button", name="Review shared change").press("Enter")
        affected = d.get_by_label("Preview affected page")
        preview = self.page.frame_locator("iframe[title='Proposed page layout']")
        expect(affected.locator("option")).to_have_count(2)
        for name, count in (("journal", 1), ("archive", 2)):
            affected.select_option(label=name)
            expect(preview.get_by_text(BYLINE, exact=True)).to_have_count(count)
            self.inert(preview)
        self.approve(CORRECTED, CREDITED)
        self.page.locator("#reverse").press("Enter")
        self.approve(CREDITED, CORRECTED, "Undo page change")
        self.page.locator("#reverse").press("Enter")
        self.approve(CORRECTED, CREDITED, "Redo page change")

    def visit(self, expected):
        self.files(expected)
        second = expected == REDESIGN
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        self.assertNotEqual(Path(RUNTIME), Path(sys.executable))
        self.assertEqual(worker.read_bytes(), HUG.read_bytes())
        pages = [
            ("Journal", "Night shift", 1),
            ("Earlier notes" if second else "November", "November notebook", 2),
            ("About", "About the orchard", 0),
        ]
        with (
            server(self.root, worker, "dev", "app.py", python=RUNTIME) as url,
            self.browser.new_page(java_script_enabled=False) as page,
        ):
            for width in (320, 1280):
                page.set_viewport_size({"width": width, "height": 820})
                page.goto(url.geturl())
                for index, (label, heading, count) in enumerate(pages):
                    if index:
                        page.get_by_role("link", name=label, exact=True).press("Enter")
                    expect(page.locator("h1")).to_have_text(heading)
                    expect(page).to_have_title(
                        heading if index else "Night shift | Orchard journal"
                    )
                    expect(page.locator("nav [aria-current=page]")).to_have_text(label)
                    expect(page.locator("nav a")).to_have_text([p[0] for p in pages])
                    expect(
                        page.get_by_text(BYLINE if second else CREDIT, exact=True)
                    ).to_have_count(count)
                    expect(page.locator("moonlight")).to_have_count(0)
                    self.assertTrue(
                        page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        )
                    )
                    self.assertEqual(
                        page.locator("body").evaluate(
                            "b=>getComputedStyle(b).getPropertyValue('--hug-accent').trim()"
                        ),
                        "#175348" if second else "#245c90",
                    )
                    expect(page.locator(".column").first).to_have_css(
                        "gap", "16px" if second else "32px"
                    )
                    if index == 1:
                        expect(page.locator("h2")).to_have_text([FIRST[0], SECOND[0]])
                        expect(page.locator("body")).to_contain_text(
                            REVISION if second else SECOND[2]
                        )
            if axe := os.environ.get("HUG_AXE_JS"):
                # axe needs script timers. Keep the reading exercise above script-free.
                with self.browser.new_page() as scan:
                    for _, path in MENU:
                        scan.goto(url._replace(path=path).geturl())
                        scan.evaluate(Path(axe).read_text(encoding="utf-8"))
                        for width in (320, 1280):
                            scan.set_viewport_size({"width": width, "height": 820})
                            violations = scan.evaluate(
                                "async () => (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                            )
                            self.assertEqual(violations, [])

    def test_private_source_note_has_no_route(self):
        fixture = EDITION + PRIVATE_SOURCE
        self.source.write_bytes(fixture)
        worker = Path(RUNTIME).with_name("hug" + SUFFIX)
        with server(self.root, worker, "dev", "app.py", python=RUNTIME) as url:
            for _, path in MENU:
                self.assertNotIn(PRIVATE, request(url, path)[0])
            for path in ("/app.py", "/draft"):
                self.assertNotIn(PRIVATE, request(url, path, status=404)[0])

    def test_design_refusals_keep_drafts_private(self):
        data = EDITION + TRIPWIRE
        self.source.write_bytes(data)
        with self.launch() as url:
            targets = api(url, "project")["targets"]
            [target] = [i for i, t in enumerate(targets) if t["name"] == "archive"]
            opened = api(url, "open", target=target)
            self.assertNotIn(PRIVATE, json.dumps(opened))
            operation = {
                "kind": "set_section_text",
                "section": "entry",
                "path": [3],
                "value": BYLINE,
            }
            draft = {
                "target": target,
                "revision": opened["revision"],
                "operation": operation,
            }
            review = api(url, "manage", mode="review", **draft)
            self.assertNotIn(PRIVATE, json.dumps(review))
            for page in review["affected"]:
                self.assertNotIn("href=", page["html"])
                self.assertNotIn("<script", page["html"])
            for change in (
                dict(operation, path=[0]),
                {"kind": "site", "site": {"navigation": [["Draft", "/draft"]]}},
            ):
                api(
                    url,
                    "manage",
                    mode="review",
                    status=409,
                    **(draft | {"operation": change}),
                )
            self.files(data)
            # Someone else corrects the story after the byline review.
            other = CORRECTED + TRIPWIRE
            self.source.write_bytes(other)
            api(
                url,
                "manage",
                mode="save",
                digest=review["digest"],
                acknowledged=True,
                status=409,
                **draft,
            )
            self.files(other)


if __name__ == "__main__":
    unittest.main()

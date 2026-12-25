"""Exercise the documented action labels and native keyboard behavior."""

from pathlib import Path

from playwright.sync_api import expect

if __package__:
    from .dev_server import DevServerTests
else:
    from dev_server import DevServerTests


class ActionIntent(DevServerTests):
    def exercise(self, *, scripts):
        guide = Path(__file__).resolve().parents[1] / "docs/actions.md"
        sample = (
            guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        )
        if scripts:
            # Keep the no-JS example verbatim. Instrument the enhanced run
            # to detect accidental invocation on render or a duplicate submit.
            sample += """
from pathlib import Path
_simulate = remove

def remove(draft: str):
    with Path("calls").open("a") as out:
        print(draft, file=out)
    return _simulate(draft)
"""
        self.start_dev(sample)
        calls = self.root / "calls"
        page = self.browser.new_page(
            java_script_enabled=scripts,
            forced_colors="none" if scripts else "active",
            viewport={"width": 320, "height": 740},
        )
        dialogs = []
        posts = []

        def dismiss(dialog):
            dialogs.append(dialog.type)
            dialog.dismiss()

        page.on("dialog", dismiss)
        page.on(
            "request",
            lambda req: posts.append(req.url) if req.method == "POST" else None,
        )
        page.goto(self.url)
        expect(page.get_by_role("heading", level=1, name="Notebook")).to_be_visible()
        expect(page.get_by_role("heading", level=2, name="Drafts")).to_be_visible()
        normal = page.get_by_role("form", name="Preview title")
        danger = page.get_by_role("form", name="Remove draft")
        preview = normal.get_by_role("button", name="Preview title", exact=True)
        remove = danger.get_by_role("button", name="Remove draft", exact=True)
        cue = "Destructive action"
        expect(normal.get_by_text(cue)).to_have_count(0)
        expect(danger.get_by_text(cue, exact=True)).to_be_visible()
        expect(remove).to_have_accessible_description(cue)
        expect(preview).to_have_accessible_description("")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)

        if scripts:
            page.evaluate("""() => {
                document.body.style.setProperty("--hug-danger", "#82132c");
                document.body.style.setProperty("--hug-accent", "#024a71");
            }""")
            expect(remove).to_have_css("background-color", "rgb(130, 19, 44)")
            expect(preview).to_have_css("background-color", "rgb(2, 74, 113)")
        else:
            expect(remove).to_have_css("border-top-style", "double")
            self.assertTrue(
                page.evaluate("matchMedia('(forced-colors: active)').matches")
            )

        for control in (
            normal.get_by_role("textbox"),
            preview,
            danger.get_by_role("textbox", name="Draft"),
        ):
            page.keyboard.press("Tab")
            expect(control).to_be_focused()
        page.keyboard.type("Orchard")
        page.keyboard.press("Tab")
        expect(remove).to_be_focused()
        expect(remove).not_to_have_css("outline-style", "none")
        self.assertFalse(calls.exists())
        self.assertEqual(posts, [])
        page.keyboard.press("Enter")
        expect(
            danger.get_by_text("Demo only. Kept Orchard.", exact=True)
        ).to_be_visible()
        expect(remove).to_have_accessible_description(cue)
        self.assertEqual(posts, [self.url])
        self.assertEqual(dialogs, [])
        if scripts:
            self.assertEqual(calls.read_text().splitlines(), ["Orchard"])

    def test_no_javascript_forced_colors(self):
        self.exercise(scripts=False)

    def test_enhanced_with_theme_overrides(self):
        self.exercise(scripts=True)

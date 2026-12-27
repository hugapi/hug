"""Import-free checked record hints in the installed studio and independent app."""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit

BATCH = """from dataclasses import dataclass
from typing import Literal
import hug

@hug.required_if("state", equals="Done", field="note", message="Attach a report.")
@dataclass
class Job:
    state: Literal["Open","Done"]
    note: str = ""
    _private: str = "never-display"

def save(jobs: list[Job]) -> int:
    return len(jobs)
"""

LOOKUP = """from dataclasses import dataclass
from typing import Annotated
import hug
@dataclass
class Bench:
    name: str
store=hug.store.sqlite("demo.sqlite3")
benches=store.collection("benches", Bench)
BenchID=Annotated[int,hug.Reference(benches,label="name")]

def choose(bench: BenchID) -> str:
    return "Checked"
"""


def preview(browser, launcher, root, source, required, leaf):
    original = 'from pathlib import Path as _Path\n_Path("imported").touch()\n' + source
    (root / "file.py").write_text(original)
    for target in ("file.py", f"file.py:{leaf}"):
        with visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", target]
        ) as page:
            page.set_viewport_size({"width": 1450, "height": 1180})
            if target == "file.py":
                expect(button(page, "Close canvas")).to_be_attached()
            else:
                expect(page.get_by_role("textbox", name="Form title")).to_be_attached()
            text = page.locator("body").aria_snapshot()
            for message in required:
                assert message.lower() in text.lower(), (target, message, text[:2200])
            assert "_private" not in text and "never-display" not in text
        assert list(root.iterdir()) == [root / "file.py"]
        assert (root / "file.py").read_text() == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        app = Path(sys.argv[1]).resolve()
        browser = playwright.chromium.launch()
        try:
            source = (
                Path(__file__).resolve().parents[2] / "examples/workshop_rules/file.py"
            ).read_text()
            preview(
                browser,
                app,
                root,
                source,
                [
                    "Required when job.status is Done.",
                    "Cannot be earlier than job.started.",
                ],
                "save",
            )
            preview(
                browser,
                app,
                root,
                BATCH,
                ["Required when state is Done.", "Add"],
                "save",
            )
            preview(browser, app, root, LOOKUP, ["Choose bench"], "choose")
        finally:
            browser.close()
    print(
        "Verified static relationship, conditional hints and repeated inputs in six inert previews."
    )

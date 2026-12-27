"""Run the record calculation in the offline manual with installed Flutter web."""

import argparse
import runpy
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    from playwright.sync_api import expect, sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path, required=True)
    args = parser.parse_args()
    hug = (args.venv / "bin/hug").resolve(strict=True)
    guide = (HERE.parent / "docs/records.md").read_text(encoding="utf-8")
    example = (
        guide.split("## Show a calculation", 1)[1]
        .split("```python\n", 1)[1]
        .split("```", 1)[0]
    )
    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        tempfile.TemporaryDirectory() as folder,
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=args.chromium) as browser,
    ):
        root = Path(folder)
        (root / "file.py").write_text(example, encoding="utf-8")
        with web["session"](browser, [hug, "web"], root, ".", 430) as (page, actions):
            expect(page.get_by_role("textbox")).to_have_count(2)
            web["type_in"](page, "Batch · Pieces", "6")
            web["type_in"](page, "Batch · Unit", "7")
            web["click"](page, "Record")
            expect(
                page.get_by_role("group", name="Recent").get_by_text("Total 42")
            ).to_be_attached()
            if actions != ["open", "read", "record", "read"]:
                raise AssertionError(actions)


if __name__ == "__main__":
    main()

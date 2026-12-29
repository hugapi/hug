"""Installed Studio, Tasks, Flutter and MCP. Run against the unpacked task examples."""

import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, server

ADAPTERS = {
    "python": "Python",
    "cli": "CLI",
    "http": "HTTP",
    "native": "Desktop",
    "browser": "Browser",
    "tui": "Terminal",
    "flutter": "Flutter",
    "flutter_web": "Flutter web",
    "mcp": "MCP",
}


def exercise(examples):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "manage.py"
        source.write_bytes((examples / source.name).read_bytes())
        fixture = root / "manage.manage.hug.json"
        cases = json.loads((examples / fixture.name).read_bytes())
        cases["cases"][1]["adapters"] = list(ADAPTERS)
        fixture.write_text(json.dumps(cases))
        before = {f.name: f.read_bytes() for f in root.iterdir()}
        with (
            server(
                root,
                HUG,
                "design",
                "manage",
                "--web",
                "--no-open",
                python=sys.executable,
            ) as url,
            sync_playwright() as driver,
            driver.chromium.launch() as browser,
            browser.new_page() as page,
        ):
            page.set_default_timeout(6000)
            page.goto(url.geturl())
            dialog = page.get_by_role("dialog")
            checks = page.get_by_role("button", name="Check interfaces")
            for key, label in ADAPTERS.items():
                checks.click()
                dialog.get_by_role("combobox", name="Case").select_option("2")
                picker = dialog.get_by_role("combobox", name="Adapter")
                picker.select_option(key)
                trust = dialog.get_by_role("checkbox")
                expect(trust).not_to_be_checked()
                run = dialog.get_by_role("button", name="Trust and test")
                expect(run).to_be_disabled()
                trust.check()
                run.click()
                expect(dialog.get_by_role("status")).to_have_text(
                    f"Case 2 · {label} passed.", timeout=90000
                )
                expect(dialog).not_to_contain_text("private")
                expect(dialog).not_to_contain_text("3 rows")
                dialog.get_by_role("button", name="Back to editor").click()
                print("Passed", label, flush=True)
        assert before == {f.name: f.read_bytes() for f in root.iterdir()}


if __name__ == "__main__":
    exercise(Path(sys.argv[1]))

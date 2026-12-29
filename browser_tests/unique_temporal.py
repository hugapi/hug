"""Exercise Bloom's care window against the installed ASGI binder."""

import argparse
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug.surface.web import build

sys.path.insert(0, str(Path(__file__).resolve().parent))
from unique_projection import serve


def check(project, output, engine):
    subprocess.run([sys.executable, "-I", "visit_design.py"], cwd=project, check=True)
    site = project / "visit-site"
    build(project / "visit", site)
    routes = runpy.run_path(str(project / "visit.py"))["routes"]
    with serve(routes, site) as url, sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        page = browser.new_page(
            timezone_id="America/Los_Angeles", viewport={"width": 390, "height": 844}
        )
        posts = []
        endpoint = url + "/api/visit"
        page.on(
            "request",
            lambda req: (
                posts.append(req.post_data_json)
                if req.url == endpoint and req.method == "POST"
                else None
            ),
        )
        page.goto(url)
        page.set_default_timeout(4500)
        day = page.get_by_label("Visit day", exact=True)
        start = page.get_by_label("Start time", exact=True)
        mode = page.get_by_role("combobox", name="Finish by mode", exact=True)
        end = page.get_by_label("Finish by", exact=True)
        submit = page.get_by_role("button", name="Check window")
        result = page.locator('div[role="status"]')
        submit.click()
        expect(day).to_be_focused()
        day.fill("2028-02-29")
        assert not posts
        submit.press("Enter")
        expect(result).to_contain_text("2028-02-29T09:30:00.000")
        assert posts == [{"day": "2028-02-29"}]
        mode.select_option("value")
        day.fill("2024-03-10")
        start.fill("01:30:01.125")
        # This wall time falls in a DST gap. Keep it local even on this host.
        finish = "2024-03-10T02:30:01.456"
        end.fill(finish)
        mode.select_option("none")
        assert len(posts) == 1
        submit.click()
        expect(result).to_contain_text("2024-03-10T01:30:01.125")
        assert posts[-1] == {"day": "2024-03-10", "at": "01:30:01.125", "until": None}
        mode.select_option("value")
        expect(end).to_have_value(finish)
        submit.press("Enter")
        expect(result).to_contain_text(finish)
        expect(result).to_contain_text('"Minutes available":60')
        assert posts[-1]["until"] == finish
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / "phone.png", full_page=True)
        page.set_viewport_size({"width": 1280, "height": 920})
        page.screenshot(path=output / "desktop.png", full_page=True)
        end.fill("2024-03-10T01:29")
        submit.click()
        expect(result).to_contain_text("Entry rejected")
        expect(start).to_have_value("01:30:01.125")
        assert len(posts) == 4
        for invalid in (
            {"day": "2100-02-29"},
            {"at": "13:29Z"},
            {"until": finish + "-07:00"},
        ):
            response = page.request.post(
                endpoint, data={"day": "2028-02-29", **invalid}, headers={"Origin": url}
            )
            assert response.status in (400, 422), response.text()
        browser.close()
    print(
        engine,
        "passed calendar, milliseconds, DST gap, omission, null, keyboard and Python rejection",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--browser", choices=("chromium", "firefox"), default="chromium"
    )
    args = parser.parse_args()
    args.output.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("visit.py", "visit.hug.toml", "visit_design.py"):
            shutil.copy(args.source / name, tmp)
        check(Path(tmp), args.output, args.browser)

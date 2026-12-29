"""Check six built examples from a disposable copy. Provide a local axe.min.js."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from unique_workflows import serve


def audit(browser, url, name, output, axe):
    errors = []
    for width in (390, 1320):
        page = browser.new_page(
            viewport={"width": width, "height": 844},
            service_workers="block",
            reduced_motion="reduce",
        )
        page.goto(url)
        page.locator("h1").wait_for()
        if name == "ledger":
            page.get_by_role("searchbox").wait_for()
            assert page.locator(".register input[placeholder]").evaluate_all(
                """inputs => inputs.length >= 2 && inputs.every(input => {
                  const hint = getComputedStyle(input, "::placeholder");
                  return hint.color === getComputedStyle(input).color &&
                    Number(hint.opacity) >= 0.8;
                })"""
            )
            assert page.locator(".register form input").evaluate_all(
                """inputs => inputs.length >= 2 && inputs.every(input =>
                    input.getBoundingClientRect().width >=
                    input.parentElement.getBoundingClientRect().width - 1)"""
            )
        if name == "pulse":
            page.get_by_text("● Live").wait_for()
        page.keyboard.press("Tab")
        page.screenshot(path=output / f"{name}-{width}.png", full_page=True)
        page.evaluate(axe)
        report = page.evaluate("""async()=> ({
          violations:(await axe.run(document)).violations.map(v=>[v.id,v.impact,v.nodes.map(n=>n.target)]),
          overflow:document.documentElement.scrollWidth-innerWidth
        })""")
        print(name, width, report)
        (output / f"{name}-{width}.json").write_text(json.dumps(report, indent=2))
        if report["violations"] or report["overflow"] > 0:
            errors.append(f"{name} at {width}px")
        page.close()
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("axe", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    script = options.axe.read_text()
    options.output.mkdir(parents=True)
    failures = []
    with sync_playwright() as pw:
        chromium = pw.chromium.launch()
        for i, app in enumerate(
            ("ledger", "pulse", "ink", "bloom", "canvas", "pocket")
        ):
            with serve(app, 8731 + i) as origin:
                failures.extend(audit(chromium, origin, app, options.output, script))
    if failures:
        raise SystemExit("Check " + ", ".join(failures))

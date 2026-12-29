"""In a disposable example copy, after installing the plugin wheel."""

import shutil
import subprocess
import sys

from ledger_stamp import badge, stamp
from playwright.sync_api import sync_playwright

from unique_workflows import serve


def main():
    key = ("ledger-stamp", "cli")
    props = {"currency": "USD"}
    assert (
        stamp.render("cli", props, bindings={key: badge}, allowed=set())
        == stamp.fallback
    )
    assert (
        stamp.render("cli", props, bindings={key: badge}, allowed={key})
        == "Journal • USD"
    )
    subprocess.run([sys.executable, "-I", "plugin_build.py"], cwd="ledger", check=True)
    shutil.copyfile("ledger/client.html", "ledger/site/client.html")
    with serve("ledger", 8731) as url, sync_playwright() as p:
        page = p.chromium.launch().new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.get_by_text("JOURNAL / USD").wait_for()
        page.goto(url + "/client.html")
        page.get_by_label("Memo").fill("Book")
        page.get_by_label("Signed cents").fill("42")
        page.get_by_text("Check", exact=True).click()
        page.get_by_text("Book · 0.42").wait_for()
        page.get_by_label("Signed cents").fill("0")
        page.get_by_text("Check", exact=True).click()
        page.get_by_text("Entry rejected").wait_for()
        print("Installed CLI and web plugin and independent client passed")


if __name__ == "__main__":
    main()

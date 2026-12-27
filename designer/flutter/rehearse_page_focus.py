"""Follow a field, submit action and idle result from the editor into a saved page."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_visual import click, exchange, pick

SOURCE = """from dataclasses import dataclass
from pathlib import Path
import hug

Path("loaded").touch()

@dataclass
class Task:
    title: str
    code: str


def record(task: Task):
    Path("called").touch()
    return task.code


@hug.page("/")
def desk():
    return hug.column(
        hug.heading("Work orders"),
        hug.row(hug.form(record, key="log")),
    )
"""


def trial(root, browser, launcher):
    module = root / "desk.py"
    module.write_text(SOURCE)
    for part, role, label in [
        ("field/task.code", "textbox", "Task · Code"),
        ("action", "button", "Record"),
        ("result", "heading", "Submit to see a result."),
    ]:
        with visit(
            browser,
            root,
            [launcher, "hug", "design", "--web", "--no-open", module.name],
        ) as page:
            page.set_viewport_size({"width": 1550, "height": 1450})
            click(page, "Compare page sizes")
            pick(
                page, "Select layer", part.replace("/", " ") + " · form record · 0.1.0"
            )
            click(page, "Show in page")
            launch = "Run from component 0.1.0 · " + part.replace("/", " ")
            expect(button(page, launch)).to_be_enabled()
            click(page, launch)
            with exchange(page, "op", "runreview") as event:
                click(page, "Browser")
            data = event.value.json()["result"]
            assert data["focus_node"] == "0.1.0/" + part and data["route"] == "/"
            focus = data["page_context"]["focus"]
            assert focus["key"] == "log" and focus["part"] == part.split("/")[0]
            assert focus.get("field") == ("task.code" if role == "textbox" else None)
            expect(button(page, "Trust and run")).to_be_enabled()
            assert set(root.iterdir()) == {module}
            with exchange(page, "op", "run") as launched:
                click(page, "Trust and run")
            running = launched.value.json()["result"]
            expect(button(page, "Stop app")).to_be_enabled()
            try:
                assert urlsplit(running["url"]).hostname == "127.0.0.1"
                with page.context.expect_page() as opened:
                    button(page, "Open app in browser").click()
                app = opened.value
                try:
                    app.wait_for_load_state()
                    assert urlsplit(app.url).netloc == urlsplit(running["url"]).netloc
                    expect(app.get_by_role(role, name=label)).to_be_focused(
                        timeout=14000
                    )
                    assert (root / "loaded").exists() and not (root / "called").exists()
                finally:
                    app.close()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert stopped.value.json()["result"] == {"running": False}
        assert module.read_text() == SOURCE and not (root / "called").exists()
        (root / "loaded").unlink()
        print(f"Verified {part} on the saved log form with no submission.")


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        trial(Path(directory), browser, Path(sys.argv[1]).resolve())

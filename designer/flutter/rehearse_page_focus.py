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
        hug.row(hug.form(record, key="log"), hug.heading("Row companion", level=2)),
    )
"""


def trial(root, browser, launcher):
    module = root / "desk.py"
    module.write_text(SOURCE)
    for part, role, label in [
        ("field/task.code", "textbox", "Task · Code"),
        ("action", "button", "Record"),
        ("result", "heading", "Submit to see a result."),
        ("form", None, "Record"),
        ("heading", None, "Work orders"),
        ("row", None, "Record"),
    ]:
        with visit(
            browser,
            root,
            [launcher, "hug", "design", "--web", "--no-open", module.name],
        ) as page:
            page.set_viewport_size({"width": 1550, "height": 1450})
            click(page, "Compare page sizes")
            node = {"heading": "0.0", "row": "0.1"}.get(part, "0.1.0")
            name = {"form": "form record", "heading": "heading", "row": "row"}.get(
                part, part.replace("/", " ") + " · form record"
            )
            pick(page, "Select layer", f"{name} · {node}")
            click(page, "Show in page")
            launch = f"Run from component {node}" + (
                " · " + part.replace("/", " ") if role else ""
            )
            expect(button(page, launch)).to_be_enabled()
            click(page, launch)
            with exchange(page, "op", "runreview") as event:
                click(page, "Browser")
            data = event.value.json()["result"]
            assert (
                data["focus_node"] == node + ("/" + part if role else "")
                and data["route"] == "/"
            )
            focus = data["page_context"]["focus"]
            assert focus["kind"] == ("form" if role else part)
            if focus["kind"] == "form":
                assert focus["key"] == "log"
            assert focus.get("part") == (part.split("/")[0] if role else None)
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
                    if part == "heading":
                        expect(
                            app.get_by_role("heading", name=label, exact=True, level=1)
                        ).to_be_focused(timeout=14000)
                    elif role:
                        expect(app.get_by_role(role, name=label)).to_be_focused(
                            timeout=14000
                        )
                    else:
                        focused = app.locator("flt-semantics:focus")
                        expect(
                            focused.get_by_role("button", name=label, exact=True)
                        ).to_be_attached(timeout=14000)
                        expect(
                            focused.get_by_role("textbox", name="Task · Code")
                        ).to_be_attached()
                        expect(focused).not_to_contain_text("Work orders")
                        expect(
                            app.get_by_role("heading", name="Row companion", exact=True)
                        ).to_be_attached()
                        expect(
                            focused.get_by_role(
                                "heading", name="Row companion", exact=True
                            )
                        ).to_have_count(int(part == "row"))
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

"""Launch a particular shared form inside two separately authorized page uses."""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import button, visit
from rehearse_correction import sign_in
from rehearse_visual import click, exchange, pick

SOURCE = """import hug
from pathlib import Path

Path("loaded").touch()

def identify(request) -> str:
    if request.authorization != "fictional" or Path("revoked").exists():
        raise PermissionError
    return "Ada"

def save_note(item: str, note: str, *, _actor: str) -> str:
    Path("called").touch()
    return "Saved"


def note_form(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.form(save_note, key="note", button="Save & continue"),
    )


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Desk"), note_form(title="Loan notes"))


@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.column(hug.heading("Returns"), hug.text("Check tools"), note_form(title="Return notes"))


@hug.page("/shelf", provide={"_actor": identify})
def shelf(*, _actor):
    return hug.column(hug.heading("Shelf"), note_form(title="Shelf notes"))
"""


def review(page, name, part, host="Browser", *, compare=False):
    address = {"desk": "0.1.1", "returns": "0.2.1", "shelf": "0.1"}[name]
    label = "Run from component " + address
    if compare:
        click(page, "Compare page sizes")
        label_part = part.replace("/", " ")
        pick(
            page,
            "Select layer",
            f"{label_part} · note_form › form save_note · {address}",
        )
        click(page, "Show in page")
        label += " · " + label_part
    elif part:
        pick(
            page,
            "Run focus ·",
            {
                "field/note": "Field · note",
                "action": "Submit button",
                "result": "Result",
            }[part],
        )
        label += " · " + part.replace("/", " ")
    click(page, label)
    with exchange(page, "op", "runreview") as event:
        click(page, host)
    data = event.value.json()["result"]
    assert data["route"] == "/" + name and data["sign_in"]
    assert data["focus_node"] == address + ("/" + part if part else "")
    ctx = data["page_context"]
    assert ctx["actor"]["name"] == "identify"
    focus = ctx["focus"]
    if name == "shelf":
        assert focus["kind"] == "form_section" and focus["section"] == "note_form"
        assert not focus.get("part") and not focus.get("key")
        assert "fictional" not in str(data)
        expect(button(page, "Trust and run")).to_be_enabled()
        return
    assert focus["kind"] == "form" and focus["key"] == "note"
    assert focus["target"] == "save_note" and focus["section"] == "note_form"
    assert focus.get("part") == (part.split("/")[0] or None)
    assert focus.get("field") == ("note" if part == "field/note" else None)
    assert "fictional" not in str(data)
    expect(button(page, "Trust and run")).to_be_enabled()


def exercise(root, browser, start):
    source = root / "app.py"
    source.write_text(SOURCE)
    for name, part in [
        ("shelf", ""),
        ("desk", "field/note"),
        ("returns", "field/note"),
        ("desk", "action"),
        ("returns", "action"),
        ("returns", "result"),
        ("desk", ""),
    ]:
        with visit(
            browser, root, [start, "hug", "design", "--web", "--no-open", source.name]
        ) as page:
            page.set_viewport_size({"width": 1500, "height": 1700})
            expect(button(page, "Open page desk · app.py")).to_be_enabled()
            if name != "desk":
                button(page, "Open page desk · app.py").click()
                page.get_by_role(
                    "menuitem", name=f"{name} · app.py", exact=True
                ).click()
            outer = (
                "Run from component 0.1"
                if name != "returns"
                else "Run from component 0.2"
            )
            expect(button(page, outer)).to_be_enabled()
            review(page, name, part, compare=part == "field/note")
            assert set(root.iterdir()) == {source}
            if name == "desk" and part == "field/note":
                source.write_text(SOURCE.replace('key="note"', 'key="changed"'))
                with exchange(page, "op", "run") as refused:
                    click(page, "Trust and run")
                assert not refused.value.json()["ok"]
                assert set(root.iterdir()) == {source}
                source.write_text(SOURCE)
                click(page, "Check status")
                expect(button(page, "Browser")).to_be_enabled()
                click(page, "Close")
                review(page, name, part)
            with exchange(page, "op", "run") as event:
                click(page, "Trust and run")
            active = event.value.json()["result"]
            assert active["running"] and urlsplit(active["url"]).hostname == "127.0.0.1"
            try:
                with page.context.expect_page() as opened:
                    button(page, "Open app in browser").click()
                app = opened.value
                app.set_default_timeout(8000)
                try:
                    app.wait_for_load_state()
                    assert urlsplit(app.url).netloc == urlsplit(active["url"]).netloc
                    expect(
                        app.get_by_role("textbox", name="Authorization")
                    ).to_be_attached()
                    assert "Save & continue" not in app.locator("body").aria_snapshot()
                    if name == "returns" and part == "field/note":
                        revoked = root / "revoked"
                        revoked.touch()
                        entry = app.get_by_role("textbox", name="Authorization")
                        entry.click()
                        app.keyboard.type("fictional", delay=25)
                        click(app, "Sign in")
                        expect(
                            app.get_by_text("Sign-in failed.", exact=False).first
                        ).to_be_attached()
                        assert "Return notes" not in app.locator("body").aria_snapshot()
                        revoked.unlink()
                        entry.click()
                        app.keyboard.press("Control+a")
                        app.keyboard.press("Backspace")
                    sign_in(app, "fictional")
                    title = {
                        "desk": "Loan notes",
                        "returns": "Return notes",
                        "shelf": "Shelf notes",
                    }[name]
                    expect(app.get_by_role("heading", name=title)).to_be_attached()
                    if part:
                        role, label = {
                            "field/note": ("textbox", "Note"),
                            "action": ("button", "Save & continue"),
                            "result": ("heading", "Submit to see a result."),
                        }[part]
                        expect(app.get_by_role(role, name=label)).to_be_focused()
                    else:
                        panel = app.locator("flt-semantics:focus")
                        expect(
                            panel.get_by_role(
                                "textbox", name="Note (required)", exact=True
                            )
                        ).to_be_attached()
                        if name == "shelf":
                            expect(
                                panel.get_by_role("heading", name=title, exact=True)
                            ).to_have_count(1)
                            expect(
                                panel.get_by_role("heading", name="Shelf", exact=True)
                            ).to_have_count(0)
                        button_in_panel = panel.get_by_role(
                            "button", name="Save & continue", exact=True
                        )
                        expect(button_in_panel).to_be_attached()
                        expect(button_in_panel).not_to_be_focused()
                finally:
                    app.close()
            finally:
                with exchange(page, "op", "stop") as stopped:
                    click(page, "Stop app")
                assert not stopped.value.json()["result"]["running"]
        assert source.read_text() == SOURCE and not (root / "called").exists()
        (root / "loaded").unlink()
        print(
            "Verified",
            name,
            part or ("section" if name == "shelf" else "form"),
            flush=True,
        )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as directory,
        sync_playwright() as client,
        client.chromium.launch() as browser,
    ):
        exercise(Path(directory), browser, Path(sys.argv[1]).resolve())

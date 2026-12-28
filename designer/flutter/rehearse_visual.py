"""Exercise a saved visual design in studio and an independent Flutter web app.

Use disposable launcher wrappers as in rehearse.py. Each wrapper gets 'hug'
followed by CLI arguments and runs in a fresh project owned by this rehearsal.
"""

import argparse
import re
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit

MODULE = "activities.py"
READER = "activities.py:activities"
EXPORT = "activities.py:export_activity"
HEADING = "Workshop journal"
HELP = "Add a title and your name."
VIEWS = {
    "wide": {"kind": "table", "fields": ["title", "timestamp", "author"]},
    "narrow": {"kind": "cards", "title": "title", "subtitle": "author"},
}


def fixture(root):
    # Instrument this trusted fixture before discovery. Keep the passive
    # reader exactly as declared, so its classification cannot depend on us.
    code = (HERE / "fixtures" / MODULE).read_text(encoding="utf-8")
    write = "_activities.append(activity)"
    assert code.count(write) == 1
    # Plain Python str accepts "". Add the local domain rule explicitly
    # to this copy and make each accepted write observable without PII.
    code = code.replace(
        write,
        """if not activity.author.strip():
        raise hug.InputError("activity.author", "Enter your name.")
    _activities.append(activity)
    with _Path("calls").open("a") as log:
        log.write("saved\\n")""",
    )
    code = code.replace(
        "from datetime import datetime",
        'from datetime import datetime\nfrom pathlib import Path as _Path\n\nimport hug\n\n_Path("imported").touch()',
    )
    source = root / MODULE
    source.write_text(code, encoding="utf-8")
    return source.read_bytes()


def safe(page):
    text = page.locator("body").aria_snapshot()
    assert "_internal" not in text and "private-example" not in text
    return text


def click(page, name):
    button(page, name).dispatch_event("click")


def pick(page, label, value):
    page.get_by_role("button", name=label).first.dispatch_event("click")
    page.get_by_role("menuitem", name=value, exact=True).dispatch_event("click")


def exchange(page, key, name):
    return page.expect_response(
        lambda r: (
            r.request.method == "POST" and r.request.post_data_json.get(key) == name
        )
    )


def compare(page):
    toggle = button(page, "Compare")
    single = button(page, "Single canvas")
    expect(toggle.or_(single)).to_have_count(1)
    if toggle.count():
        toggle.dispatch_event("click")
    expect(single).to_be_attached()


def panes(page):
    compare(page)
    shown = button(page, "Select Activities result")
    expect(shown).to_have_count(2)
    expect(
        shown.first.get_by_role(
            "row", name=re.compile("^title timestamp author$", re.IGNORECASE)
        )
    ).to_be_attached()
    expect(shown.last.get_by_role("table")).to_have_count(0)
    cards = shown.last.aria_snapshot().lower()
    assert (
        cards.index("title, morning walk")
        < cards.index("author, robin lee")
        < cards.index("timestamp")
    )
    expect(button(page, "Select Export Activity")).to_have_count(0)
    expect(button(page, "Select " + HEADING)).to_have_count(2)
    expect(button(page, "Select " + HELP)).to_have_count(2)


def canvas(page):
    page.set_viewport_size({"width": 1450, "height": 1120})
    expect(button(page, "Close canvas")).to_be_attached()
    expect(button(page, "Review changes")).to_be_disabled()
    if button(page, "Compare").count():
        expect(button(page, "Select Activities result")).to_have_count(1)
    compare(page)
    first = safe(page)
    assert "Simulated" in first and "Wide web" in first and "iPhone" in first
    assert all(label in first.lower() for label in ("title", "author", "timestamp"))
    expect(button(page, "Select Activities result")).to_have_count(2)


def design(browser, root, launcher):
    command = [launcher, "hug", "design", "--web", "--no-open"]
    layout = root / "hug.layout.toml"
    started = time.monotonic()
    with visit(browser, root, [*command, "."]) as page:
        canvas(page)
        opened = time.monotonic()
        click(page, "Exclude Export Activity")
        expect(button(page, "Restore Export Activity")).to_be_attached()
        click(page, "Undo")
        expect(button(page, "Exclude Export Activity")).to_be_attached()
        click(page, "Redo")
        expect(button(page, "Restore Export Activity")).to_be_attached()
        click(page, "Add heading")
        enter(page, "Heading text", HEADING)
        click(page, "Insert content")
        click(page, "Paragraph")
        enter(page, "Paragraph", HELP)
        click(page, "Activities Result")
        expect(page.get_by_role("checkbox", name="Shared")).to_be_checked()
        click(page, "Move up")
        page.get_by_role("checkbox", name="Wide", exact=True).dispatch_event("click")
        click(page, "Table")
        # Flutter exposes column controls as the inspector scrolls into view.
        button(page, "Table").hover()
        page.mouse.wheel(0, 290)
        click(page, "Move timestamp up")
        page.get_by_role("checkbox", name="Narrow", exact=True).dispatch_event("click")
        click(page, "Cards")
        pick(page, "Title field", "title")
        pick(page, "Subtitle field", "author")
        expect(button(page, "Subtitle field author")).to_be_attached()
        panes(page)
        with exchange(page, "op", "adaptive_layout") as reviewed:
            click(page, "Review changes")
        reply = reviewed.value.json()["result"]
        sent = reviewed.value.request.post_data_json
        assert sent["visual"]["results"] == {READER: VIEWS}
        assert sent["organization"]["hidden"] == [EXPORT]
        assert "digest" not in sent
        expect(button(page, "Save changes")).to_be_enabled()
        review = safe(page)
        assert "hug.layout.toml" in review and HEADING in review and EXPORT in review
        assert set(root.iterdir()) == {root / MODULE}
        assert (
            "private-example" not in reply["diff"] and "_internal" not in reply["diff"]
        )
        with exchange(page, "op", "adaptive_layout") as saved:
            click(page, "Save changes")
        assert saved.value.request.post_data_json == {**sent, "digest": reply["digest"]}
        assert saved.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
        saved_at = time.monotonic()
        print(
            f"Automated Chromium run, startup {opened - started:.2f}s, canvas to save {saved_at - opened:.2f}s.",
            flush=True,
        )
        content = layout.read_text(encoding="utf-8")
        reviewed_lines = reply["diff"].splitlines()
        assert reviewed_lines[:2] == ["--- /dev/null", "+++ hug.layout.toml"]
        assert [
            line[1:] for line in reviewed_lines[3:] if line.startswith("+")
        ] == content.splitlines()
        parsed = tomllib.loads(content)
        assert parsed["modules"][MODULE]["hidden"] == [EXPORT]
        visual = parsed["visual"][MODULE]
        assert visual["results"] == {READER: VIEWS}
        assert [b.get("text", b.get("target")) for b in visual["blocks"]] == [
            HEADING,
            HELP,
            READER,
        ]
    # Repeat through a new studio process. An explicit function target still
    # opens the standalone editor, even after exclusion from this module view.
    with visit(browser, root, [*command, MODULE]) as page:
        canvas(page)
        expect(button(page, "Restore Export Activity")).to_be_attached()
        panes(page)
    with visit(browser, root, [*command, EXPORT]) as page:
        expect(page.get_by_role("textbox", name="Form title")).to_be_attached()
        expect(button(page, "Close canvas")).to_have_count(0)
        assert "Export Activity" in safe(page)
    assert set(root.iterdir()) == {root / MODULE, layout}
    return content


def app(browser, root, launcher):
    with visit(
        browser, root, [launcher, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        page.set_viewport_size({"width": 1350, "height": 1030})
        submit = button(page, "Create Activity")
        expect(submit).to_be_enabled()
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached()
        initial = safe(page)
        assert (
            HEADING in initial and HELP in initial and "Export Activity" not in initial
        )
        expect(page.get_by_role("textbox")).to_have_count(2)
        assert "Timestamp (required)" not in initial
        assert (
            initial.index(HEADING)
            < initial.index(HELP)
            < initial.index("Activities")
            < initial.index("Create Activity")
        )
        assert (root / "imported").exists()
        calls = root / "calls"
        assert not calls.exists()
        seen = []
        page.on(
            "request",
            lambda r: (
                seen.append(r.post_data_json["action"]) if r.method == "POST" else None
            ),
        )
        enter(page, "Title (required)", "Restore bench")
        with exchange(page, "action", "submit") as invalid:
            submit.click()
        assert invalid.value.json()["errors"] == {"activity.author": "Enter your name."}
        expect(page.get_by_text("Enter your name.", exact=True)).to_be_attached()
        expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
            "Restore bench"
        )
        assert not calls.exists()
        assert seen == ["submit"]
        enter(page, "Author (required)", "Maya")
        with exchange(page, "action", "read") as refreshed:
            submit.click()
        assert refreshed.value.request.post_data_json == {
            "action": "read",
            "id": "activities",
        }
        rows = refreshed.value.json()["rows"]
        assert len(rows) == 1 and rows[0][:2] == ["Restore bench", "Maya"]
        stamp = rows[0][2]
        assert len(rows[0]) == 3 and re.fullmatch(
            r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp
        )
        expect(
            page.locator("flt-semantics").get_by_text("Saved.", exact=True)
        ).to_be_attached()
        expect(page.get_by_role("row", name="Title Timestamp Author")).to_be_attached()
        expect(
            page.get_by_role(
                "row", name=f"Title, Restore bench Timestamp, {stamp} Author, Maya"
            )
        ).to_have_count(1)
        safe(page)
        enter(page, "Title (required)", "Next job")
        page.set_viewport_size({"width": 390, "height": 1000})
        expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
            "Next job"
        )
        expect(page.get_by_role("table")).to_have_count(0)
        narrow = safe(page)
        assert (
            narrow.index("Title, Restore bench")
            < narrow.index("Author, Maya")
            < narrow.index(stamp)
        )
        assert calls.read_text() == "saved\n"
        assert seen == ["submit", "submit", "read"]

        # Drop only the next refresh response after the server has read the
        # saved record. A retry must not repeat the successful mutation.
        def lose_refresh(route):
            req = route.request
            if (
                req.method == "POST"
                and req.post_data_json.get("action") == "read"
                and req.url == refreshed.value.url
            ):
                actual = route.fetch()
                assert actual.json()["rows"][0][0] == "Next job"
                route.fulfill(response=actual, json={})
            else:
                route.fallback()

        page.route("**/*", lose_refresh)
        submit.click()
        expect(
            page.get_by_role(
                "group",
                name="Activities Could not read entries. Try refreshing.",
                exact=True,
            )
        ).to_be_attached()
        page.unroute("**/*", lose_refresh)
        assert seen[-2:] == ["submit", "read"]
        assert calls.read_text() == "saved\nsaved\n"
        enter(page, "Title (required)", "Unsaved note")
        with exchange(page, "action", "read") as retry:
            button(page, "Refresh").click()
        assert [row[0] for row in retry.value.json()["rows"]] == [
            "Next job",
            "Restore bench",
        ]
        expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
            "Unsaved note"
        )
        assert seen == ["submit", "submit", "read", "submit", "read", "read"]
        assert calls.read_text() == "saved\nsaved\n"


def hand_edit(browser, root, launcher, content):
    # A separate text editor changes exactly one phrase in the saved file.
    # Reading it back in both previews must not rewrite, import or submit.
    path = root / "hug.layout.toml"
    revised = "Add a title and the maker’s name."
    assert content.count(HELP) == 1
    updated = content.replace(HELP, revised)
    started = time.monotonic()
    path.write_text(updated, encoding="utf-8")
    with visit(
        browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
    ) as page:
        canvas(page)
        expect(button(page, "Select " + revised)).to_have_count(2)
        expect(button(page, "Select " + HELP)).to_have_count(0)
        print(
            f"Simulated hand edit to both reopened previews {time.monotonic() - started:.2f}s.",
            flush=True,
        )
    assert set(root.iterdir()) == {root / MODULE, path}
    assert path.read_text(encoding="utf-8") == updated
    return updated


def repair(browser, root, launcher):
    # An editor renamed the generated timestamp. Only the wide table uses it.
    source = root / MODULE
    edited = source.read_bytes().replace(b"timestamp: datetime", b"logged_at: datetime")
    source.write_bytes(edited)
    layout = root / "hug.layout.toml"
    before = layout.read_bytes()
    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    with visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1450, "height": 1120})
        expect(button(page, "Review changes")).to_be_enabled()
        assert "saved wide result" in safe(page)
        with exchange(page, "op", "adaptive_layout") as reviewed:
            click(page, "Review changes")
        expect(button(page, "Save changes")).to_be_enabled()
        assert layout.read_bytes() == before
        diff = reviewed.value.json()["result"]["diff"]
        assert "timestamp" in diff and "private-example" not in diff
        click(page, "Save changes")
        expect(button(page, "Review changes")).to_be_disabled()
    expected = tomllib.loads(before.decode())
    del expected["visual"][MODULE]["results"][READER]["wide"]
    assert tomllib.loads(layout.read_text(encoding="utf-8")) == expected
    with visit(browser, root, command) as page:
        expect(button(page, "Review changes")).to_be_disabled()
        assert "saved wide result" not in safe(page)
    assert source.read_bytes() == edited and not (root / "imported").exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument(
        "--app-launcher",
        type=Path,
        required=True,
        help="Hug and Flutter environment without studio",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            content = design(browser, root, args.launcher.resolve())
            assert (root / MODULE).read_bytes() == original
            app(browser, root, args.app_launcher.resolve())
            with tempfile.TemporaryDirectory() as fresh:
                copy = Path(fresh)
                (copy / MODULE).write_bytes(original)
                (copy / "hug.layout.toml").write_text(content, encoding="utf-8")
                hand_edit(browser, copy, args.launcher.resolve(), content)
                assert (copy / MODULE).read_bytes() == original
                repair(browser, copy, args.launcher.resolve())
            assert (root / MODULE).read_bytes() == original
            assert (root / "hug.layout.toml").read_text(encoding="utf-8") == content
        finally:
            browser.close()
    print(
        "Verified inert visual editing, reviewed save, reopen, validation, one write and one refresh, wide table and narrow cards."
    )


if __name__ == "__main__":
    main()

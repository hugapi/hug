"""From Blank canvas to a running Flutter app, using only a temporary directory.

Pass a studio launcher and --app-launcher for a separate Hug + Flutter install.
The fake Vim adapter accepts just the expected project, source and body line.
"""

import argparse
import os
import shlex
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_visual as activities
from rehearse import button, enter, visit
from rehearse_visual import click, exchange, pick

MODULE = "repairs.py"
HEADING = "Mending log"
ERROR = "Enter at least one repair."
STUB = """from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Repair:
    title: str
    count: int
    timestamp: datetime = field(default_factory=datetime.now, init=False)


_items: list[Repair] = []


def create_repair(repair: Repair):
    raise NotImplementedError


def repairs() -> list[Repair]:
    return _items
"""
IMPLEMENTED = (
    STUB.replace(
        "    raise NotImplementedError",
        f'''    import hug
    if repair.count < 1:
        raise hug.InputError("repair.count", "{ERROR}")
    repair.title = repair.title.upper()
    _items.append(repair)''',
    )
    + """
from pathlib import Path as _Path
_Path("imported").touch()
"""
)


@dataclass(frozen=True)
class Collection:
    module: str
    heading: str
    writer: str
    stub: str
    implemented: str

    @property
    def line(self):
        return self.stub.splitlines().index("    raise NotImplementedError") + 1


REPAIRS = Collection(MODULE, HEADING, "create_repair", STUB, IMPLEMENTED)


def adapter(root, record):
    # A disposable editor lives outside the project and never executes its code.
    # Only a successful user-initiated jump to this exact stub can change it.
    editor = root.parent / "fixture-editor"
    editor.write_text(
        f"""#!/bin/sh
exec {shlex.quote(sys.executable)} -IB - "$@" <<'PY'
from pathlib import Path
import sys

source=Path({str(root / record.module)!r})
if sys.argv[1:] != ["+{record.line}", "--", str(source)]:
    raise SystemExit(1)
if source.is_symlink() or source.read_bytes()!={record.stub.encode()!r}:
    raise SystemExit(2)
source.write_bytes({record.implemented.encode()!r})
PY
""",
        encoding="utf-8",
    )
    editor.chmod(0o700)
    return patch.dict(
        os.environ, HUG_DESIGNER_EDITOR=str(editor), HUG_DESIGNER_EDITOR_KIND="vim"
    )


def review_sketch(page, record):
    with exchange(page, "op", "sketch") as reviewed:
        click(page, "Review changes")
    change = reviewed.value.request.post_data_json
    assert change["mode"] == "review"
    assert "acknowledged" not in change and "digest" not in change
    info = reviewed.value.json()["result"]
    assert info["body_line"] == record.line and info["source"] == record.stub
    expect(button(page, "Save changes")).to_be_enabled()
    review = page.locator("body").aria_snapshot()
    for note in (
        record.module,
        "hug.layout.toml",
        "raise NotImplementedError",
        "Nothing persists",
        record.heading,
    ):
        assert note in review, note
    return change, info


def save(page, change, info):
    with exchange(page, "op", "sketch") as saved:
        click(page, "Save changes")
    assert saved.value.request.post_data_json == {
        **change,
        "mode": "save",
        "digest": info["digest"],
        "acknowledged": True,
    }
    return saved.value.json()


def sketch(page, root):
    page.set_viewport_size({"width": 1470, "height": 1170})
    button(page, "Blank canvas").first.dispatch_event("click")
    click(page, "Add heading")
    enter(page, "Heading text", HEADING)
    click(page, "Add collection")
    enter(page, "Record name", "Repair")
    click(page, "Add field")
    enter(page, "Field 2 name", "count")
    pick(page, "Field 2 type", "Integer · int")
    expect(page.get_by_role("checkbox", name="Generated timestamp")).to_be_checked()
    with exchange(page, "op", "sketch") as preview:
        click(page, "Open canvas")
    assert preview.value.request.post_data_json["mode"] == "preview"
    assert preview.value.json()["result"]["source"] == STUB
    expect(button(page, "Edit collection")).to_be_attached()
    expect(button(page, "Run app")).to_have_count(0)
    assert not list(root.iterdir())
    click(page, "Repairs Result")
    expect(page.get_by_role("checkbox", name="Shared")).to_be_checked()
    click(page, "Table")
    change, info = review_sketch(page, REPAIRS)
    assert not list(root.iterdir())

    # Change a dependency during the review. The paired write must be refused
    # in full and the user must have a fresh review before trying again.
    layout = root / "hug.layout.toml"
    prior = b"# Keep this unrelated project note.\n"
    layout.write_bytes(prior)
    refused = save(page, change, info)
    assert refused["ok"] is False and refused["error"]
    expect(page.get_by_text(refused["error"], exact=True)).to_be_attached()
    assert set(root.iterdir()) == {layout} and layout.read_bytes() == prior
    fresh, reviewed = review_sketch(page, REPAIRS)
    assert fresh == change and reviewed["digest"] != info["digest"]
    assert save(page, fresh, reviewed)["result"]["saved"]
    expect(button(page, "Implement create_repair")).to_be_enabled()
    expect(button(page, "Run app")).to_have_count(0)
    source = root / MODULE
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == STUB.encode() and prior in layout.read_bytes()
    # The layout hunk appends to the reviewed baseline. Unrelated comments
    # must not be echoed in the review or lost from the saved file.
    assert prior.decode().strip() not in reviewed["diff"]
    expected = {}
    for line in reviewed["diff"].splitlines(keepends=True):
        if line.startswith("+++ "):
            name = line[4:].strip()
            expected[name] = prior.decode() if name == layout.name else ""
        elif line.startswith((" ", "+")):
            expected[name] += line[1:]
    assert expected == {f.name: f.read_text(encoding="utf-8") for f in (source, layout)}
    visual = tomllib.loads(layout.read_text(encoding="utf-8"))["visual"][MODULE]
    assert visual["blocks"][0]["text"] == HEADING
    assert visual["results"] == {"repairs.py:repairs": {"shared": {"kind": "table"}}}
    return layout.read_bytes()


def implement(page, root, record):
    source = root / record.module
    with exchange(page, "op", "location") as location:
        click(page, "Implement " + record.writer)
    assert location.value.json()["result"] == {
        "file": record.module,
        "line": record.line,
        "editor": "Vim",
    }
    expect(button(page, "Open in Vim")).to_be_enabled()
    assert "Only open projects you trust" in page.locator("body").aria_snapshot()
    assert source.read_bytes() == record.stub.encode()
    with exchange(page, "op", "jump") as jump:
        click(page, "Open in Vim")
    assert jump.value.json()["result"]["opened"]
    expect(button(page, "Open in Vim")).to_have_count(0)
    # A launcher may return before its editor finishes writing.
    deadline = time.monotonic() + 5
    while source.read_bytes() != record.implemented.encode():
        if time.monotonic() >= deadline:
            raise AssertionError(
                "The temporary editor did not implement the reviewed stub."
            )
        time.sleep(0.02)
    click(page, "Close")
    with exchange(page, "op", "rescan"):
        click(page, "Refresh from disk")
    expect(button(page, "Run app")).to_be_enabled()
    expect(button(page, "Implement " + record.writer)).to_have_count(0)
    assert not (root / "imported").exists()


def run_app(browser, root, launcher):
    with visit(
        browser, root, [launcher, "hug", "web", "--flutter", "--no-open", MODULE]
    ) as page:
        page.set_viewport_size({"width": 1390, "height": 1060})
        expect(page.get_by_role("heading", name=HEADING)).to_be_attached()
        expect(
            page.get_by_role("group", name="Repairs No entries yet.")
        ).to_be_attached()
        assert (root / "imported").exists()
        expect(page.get_by_role("textbox")).to_have_count(2)
        actions = []
        page.on(
            "request",
            lambda r: (
                actions.append(r.post_data_json["action"])
                if r.method == "POST"
                else None
            ),
        )
        enter(page, "Title (required)", "Sketchbook")
        enter(page, "Count (required)", "0")
        with exchange(page, "action", "submit") as refused:
            button(page, "Create Repair").click()
        assert refused.value.json()["errors"] == {"repair.count": ERROR}
        expect(page.get_by_text(ERROR, exact=True)).to_be_attached()
        expect(page.get_by_role("textbox", name="Title (required)")).to_have_value(
            "Sketchbook"
        )
        assert actions == ["submit"]
        enter(page, "Count (required)", "2")
        with exchange(page, "action", "read") as updated:
            button(page, "Create Repair").click()
        (row,) = updated.value.json()["rows"]
        title, count, stamp = row
        assert (title, count) == ("SKETCHBOOK", "2") and stamp
        expect(
            page.get_by_role(
                "row", name=f"Title, {title} Count, {count} Timestamp, {stamp}"
            )
        ).to_have_count(1)
        assert actions == ["submit", "submit", "read"]


def activity_record(scratch):
    # Same public annotations and passive reader as the original fixture.
    # Its private field, implementation, local validation, exporter and test
    # sentinels belong to the developer's explicit Python edit only.
    stub = """from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Activity:
    title: str
    author: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)


_items: list[Activity] = []


def create_activity(activity: Activity):
    raise NotImplementedError


def activities() -> list[Activity]:
    return _items
"""
    # Implement the stub in place. Keep both public signatures, field order
    # and timestamp logic intact. The existing fixture is a separate oracle.
    edited = (
        stub.replace(
            "from datetime import datetime",
            """from datetime import datetime
from pathlib import Path as _Path

import hug

_Path("imported").touch()""",
        )
        .replace(
            "\n\n\n_items:",
            '\n    _internal: str = field(default="private-example", init=False)\n\n\n_items:',
        )
        .replace("_items", "_activities")
        .replace(
            "    raise NotImplementedError",
            """    if not activity.author.strip():
        raise hug.InputError("activity.author", "Enter your name.")
    _activities.append(activity)
    with _Path("calls").open("a") as log:
        log.write("saved\\n")""",
        )
        + """

def export_activity(title: str) -> str:
    return title.upper()
"""
    )
    # The fixture adds a docstring before the imports.
    reference = scratch / "reference"
    reference.mkdir()
    assert activities.fixture(reference).endswith(edited.encode())
    return Collection(
        activities.MODULE, activities.HEADING, "create_activity", stub, edited
    )


def blank_activities(browser, scratch, command, app_launcher):
    record = activity_record(scratch)
    root = scratch / "activities"
    root.mkdir()
    layout = root / "hug.layout.toml"
    source = root / record.module
    results = {activities.READER: activities.VIEWS}
    with adapter(root, record), visit(browser, root, command) as page:
        page.set_viewport_size({"width": 1470, "height": 1170})
        button(page, "Blank canvas").first.dispatch_event("click")
        click(page, "Add heading")
        enter(page, "Heading text", record.heading)
        click(page, "Insert content")
        click(page, "Paragraph")
        enter(page, "Paragraph", activities.HELP)
        click(page, "Add collection")
        enter(page, "Record name", "Activity")
        click(page, "Add field")
        enter(page, "Field 2 name", "author")
        with exchange(page, "op", "sketch") as preview:
            click(page, "Open canvas")
        assert preview.value.request.post_data_json["mode"] == "preview"
        assert preview.value.json()["result"]["source"] == record.stub
        click(page, "Activities Result")
        expect(page.get_by_role("checkbox", name="Shared")).to_be_checked()
        click(page, "Move up")
        page.get_by_role("checkbox", name="Wide", exact=True).dispatch_event("click")
        click(page, "Table")
        click(page, "Move timestamp up")
        page.get_by_role("checkbox", name="Narrow", exact=True).dispatch_event("click")
        click(page, "Cards")
        pick(page, "Title field", "title")
        pick(page, "Subtitle field", "author")
        expect(button(page, "Subtitle field author")).to_be_attached()
        activities.panes(page)
        change, reviewed = review_sketch(page, record)
        assert change["visual"]["results"] == results
        assert not list(root.iterdir())
        assert save(page, change, reviewed)["result"]["saved"]
        expect(button(page, "Implement " + record.writer)).to_be_enabled()
        expect(button(page, "Run app")).to_have_count(0)
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == record.stub.encode()
        original = layout.read_bytes()
        visual = tomllib.loads(original.decode())["visual"][record.module]
        assert visual["results"] == results
        assert [b.get("text", b.get("target")) for b in visual["blocks"]] == [
            record.heading,
            activities.HELP,
            activities.READER,
        ], visual["blocks"]
        implement(page, root, record)
        # Refresh must keep the design while discovering the new public tool.
        expect(button(page, "Exclude Export Activity")).to_be_attached()
        click(page, "Exclude Export Activity")
        activities.panes(page)
        with exchange(page, "op", "adaptive_layout") as review:
            click(page, "Review changes")
        sent = review.value.request.post_data_json
        info = review.value.json()["result"]
        assert sent["organization"]["hidden"] == [activities.EXPORT]
        assert sent["visual"]["results"] == results
        assert "digest" not in sent and activities.EXPORT in info["diff"]
        assert layout.read_bytes() == original
        with exchange(page, "op", "adaptive_layout") as saved:
            click(page, "Save changes")
        assert saved.value.request.post_data_json == {**sent, "digest": info["digest"]}
        assert saved.value.json()["result"]["saved"]
        expect(button(page, "Review changes")).to_be_disabled()
        final = layout.read_bytes()
        parsed = tomllib.loads(final.decode())
        assert parsed["modules"][record.module]["hidden"] == [activities.EXPORT]
        assert parsed["visual"][record.module] == visual
    with visit(browser, root, command) as reopened:
        activities.canvas(reopened)
        expect(button(reopened, "Restore Export Activity")).to_be_attached()
        activities.panes(reopened)
    assert set(root.iterdir()) == {source, layout}
    assert source.read_bytes() == record.implemented.encode()
    activities.app(browser, root, app_launcher)
    assert source.read_bytes() == record.implemented.encode()
    assert layout.read_bytes() == final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as playwright:
        root = Path(scratch).resolve() / "project"
        root.mkdir()
        browser = playwright.chromium.launch()
        try:
            command = [
                args.launcher.resolve(),
                "hug",
                "design",
                "--web",
                "--no-open",
                ".",
            ]
            with adapter(root, REPAIRS), visit(browser, root, command) as page:
                original = sketch(page, root)
                implement(page, root, REPAIRS)
            with visit(browser, root, command) as reopened:
                expect(button(reopened, "Close canvas")).to_be_enabled()
                expect(button(reopened, "Run app")).to_be_enabled()
                assert HEADING in reopened.locator("body").aria_snapshot()
                assert not (root / "imported").exists()
            run_app(browser, root, args.app_launcher.resolve())
            assert (root / MODULE).read_bytes() == IMPLEMENTED.encode()
            assert (root / "hug.layout.toml").read_bytes() == original
            blank_activities(browser, root.parent, command, args.app_launcher.resolve())
        finally:
            browser.close()
    print(
        "Verified blank canvas, stale review refusal, reviewed Python and layout, explicit source jump, external edit, reload, standalone rejection and corrected save. "
        "Verified activity creation with wide table and narrow cards, new tool exclusion, reopen and independent app."
    )


if __name__ == "__main__":
    main()

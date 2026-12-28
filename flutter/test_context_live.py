"""Exercise installed contextual launches and a foreground clock in isolation.

Use --venv PATH to an installed pair, plus --chromium PATH under Playwright
or --native under system Python. --follow waits for a real minute tick.
"""

import argparse
import json
import runpy
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = """\
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import hug

Path("imported").touch()


@dataclass
class Task:
    title: str
    code: str
    started: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))
    completed: datetime | None = field(init=False, default=None)


def record(task: Task):
    Path("called").touch()
    return task.code


def recent() -> list[Task]:
    with Path("reads").open("a") as stream:
        print("read", file=stream)
    task = Task("Cut wood", "015")
    task.started -= timedelta(minutes=3, seconds=3)
    past = Task("Saw panels", "017")
    past.started = datetime.fromisoformat("2028-03-01T00:01:00.000001+12:00")
    past.completed = datetime.fromisoformat("2028-02-29T12:02:00Z")
    return [task, past]


hug.refresh(recent, after=record)
"""
LAYOUT = """\
[modules."file.py"]
layout = "stack"

[visual."file.py"]
version = 1
blocks = [
  { kind = "heading", text = "Warehouse", id = "welcome" },
  { kind = "tool", target = "file.py:record", id = "save" },
  { kind = "card", label = "Workshop", id = "banner", children = [
    { kind = "heading", text = "History", id = "history" },
  ] },
  { kind = "tool", target = "file.py:recent", id = "tasks" },
]

[visual."file.py".results."file.py:recent"]
shared = { kind = "timeline", title = "title", fields = ["title", "started", "completed"], time = "started", end = "completed", clock = "elapsed" }
"""
PAGE = """\
import hug

@hug.page("/")
def home():
    return hug.column(hug.heading("Desk"), hug.text("Second section"))
"""
LABELS = {
    "field": "Task · Code",
    "action": "Record",
    "result": "Submit to see a result.",
    "block": "History",
    "node": "Second section",
    "clock": "3 min elapsed",
}


def write(root, hug):
    (root / "file.py").write_text(SOURCE, encoding="utf-8")
    (root / "hug.layout.toml").write_text(LAYOUT, encoding="utf-8")
    response = subprocess.check_output(
        [hug, "library", "file", "--root", ".", "--json"], cwd=root, timeout=12
    )
    if (root / "imported").exists():
        raise AssertionError("Review imported the module")
    return json.loads(response)["module_review"]


def cases(root, revision, hug):
    review = ["--project-review", revision]
    tool = [*review, "--focus-tool", "record"]
    yield "field", [*tool, "--focus-field", "task.code"]
    yield "action", [*tool, "--focus-action"]
    yield "result", [*tool, "--focus-result"]
    yield "block", [*review, "--focus-block", "history"]
    yield "clock", [*review, "--focus-tool", "recent", "--focus-result"]
    (root / "file.py").write_text(PAGE, encoding="utf-8")
    (root / "hug.layout.toml").unlink()
    yield "node", ["--page", "/", "--focus-node", "0.1"]
    (root / "file.py").write_text(
        SOURCE.split("def recent")[0]
        + PAGE.replace(
            'hug.text("Second section")', 'hug.row(hug.form(record, key="log"))'
        ),
        encoding="utf-8",
    )
    catalog = subprocess.check_output(
        [hug, "library", "file", "--root", ".", "--json"], cwd=root, timeout=12
    )
    node = [
        "--project-review",
        json.loads(catalog)["module_review"],
        "--page",
        "/",
        "--focus-node",
        "0.1.0",
    ]
    yield "field", [*node, "--focus-field", "task.code"]
    yield "action", [*node, "--focus-action"]
    yield "result", [*node, "--focus-result"]
    (root / "file.py").write_text(
        SOURCE.split("def recent")[0]
        + """
@hug.page("/books/{book_id}")
def book(book_id: int):
    return hug.column(hug.heading("History"), hug.form(record, key="review"), hug.text(str(book_id)))
""",
        encoding="utf-8",
    )
    catalog = subprocess.check_output(
        [hug, "library", "file", "--root", ".", "--json"], cwd=root, timeout=12
    )
    numeric = [
        "--project-review",
        json.loads(catalog)["module_review"],
        "--page",
        "/books/{book_id}",
        "--page-param",
        "book_id=7",
        "--focus-node",
    ]
    yield "block", [*numeric, "0.0"]
    yield "field", [*numeric, "0.1", "--focus-field", "task.code"]
    yield "action", [*numeric, "0.1", "--focus-action"]
    yield "result", [*numeric, "0.1", "--focus-result"]


def browser_check(root, hug, revision, chrome, follow):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chrome) as browser,
    ):
        for case, flags in cases(root, revision, hug):
            with web["session"](
                browser, [hug, "web", *flags], root, "file.py", 375
            ) as (page, actions):
                try:
                    if "--page" not in flags:
                        expect(
                            page.get_by_role("group", name="3 min elapsed").first
                        ).to_be_attached()
                    elif case == "node":
                        expect(
                            page.get_by_text(LABELS[case], exact=False).first
                        ).to_be_attached()
                    web["frames"](page)
                    if case == "clock":
                        # The focused result group contains its live fields.
                        expect(
                            page.locator("flt-semantics:focus").get_by_role(
                                "group", name="3 min elapsed"
                            )
                        ).to_be_attached()
                    elif case == "block":
                        expect(
                            page.get_by_role(
                                "heading", name=LABELS[case], level=1, exact=True
                            )
                        ).to_be_focused()
                    elif case == "node":
                        expect(page.locator("flt-semantics:focus")).to_contain_text(
                            LABELS[case]
                        )
                    else:
                        role = {"field": "textbox", "action": "button"}.get(
                            case, "heading"
                        )
                        expect(
                            page.get_by_role(role, name=LABELS[case])
                        ).to_be_focused()
                    if case == "clock" and follow:
                        expect(
                            page.get_by_role("group", name="4 min elapsed").first
                        ).to_be_attached(timeout=70000)
                    if "--page" not in flags:
                        expect(
                            page.get_by_role("group", name="59 sec total").first
                        ).to_be_attached()
                    if actions != (["open"] if "--page" in flags else ["open", "read"]):
                        raise AssertionError(actions)
                except Exception:
                    print(page.locator("body").aria_snapshot(), actions)
                    raise


def native_check(root, hug, revision, follow):
    native = runpy.run_path(str(HERE / "native_smoke.py"))
    with ExitStack() as stack:
        native["isolate"](root, stack)
        controls = native["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        wait = native["wait"]

        def contains(label):
            return any(label in (n.get_name() or "") for n in controls.nodes())

        def focused(label):
            return any(
                label in (n.get_name() or "")
                and n.get_state_set().contains(Atspi.StateType.FOCUSED)
                for n in controls.nodes()
            )

        for case, flags in cases(root, revision, hug):
            with native["running"](hug, "ui", *flags, "file.py"):
                try:
                    if "--page" not in flags:
                        wait(lambda: contains("3 min elapsed"), "clock")
                    wait(lambda case=case: contains(LABELS[case]), case)
                    if case == "clock":
                        # Linux exposes the launch container as an unnamed focused
                        # panel. Its children carry the user-visible labels.
                        def container_focused(label=LABELS[case]):
                            for node in controls.nodes():
                                if label in (node.get_name() or ""):
                                    # The toolkit inserts anonymous layout panels
                                    # inside the focused launch container.
                                    parent = node.get_parent()
                                    for _ in range(3):
                                        if not parent:
                                            break
                                        if parent.get_state_set().contains(
                                            Atspi.StateType.FOCUSED
                                        ):
                                            return True
                                        parent = parent.get_parent()
                            return False

                        wait(container_focused, f"Focused {case} container")
                    else:
                        wait(lambda case=case: focused(LABELS[case]), f"Focus {case}")
                    if case == "clock" and follow:
                        time.sleep(58)
                        wait(lambda: contains("4 min elapsed"), "elapsed minute")
                    if "--page" not in flags:
                        wait(lambda: contains("59 sec total"), "fixed duration")
                except Exception:
                    print([(n.get_role_name(), n.get_name()) for n in controls.nodes()])
                    raise
            wait(lambda: not list(controls.nodes()), "Close")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    parser.add_argument("--follow", action="store_true")
    args = parser.parse_args()
    hug = args.venv.resolve(strict=True) / "bin" / "hug"
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="ctx-") as folder:
        root = Path(folder)
        revision = write(root, hug)
        (root / "file.py").write_text(
            SOURCE.replace("code: str", "count: int"), encoding="utf-8"
        )
        denied = subprocess.run(
            [
                hug,
                "web",
                "--no-open",
                "--project-review",
                revision,
                "--focus-tool",
                "record",
                "--focus-field",
                "task.code",
                "file.py",
            ],
            cwd=root,
            capture_output=True,
            timeout=10,
            check=False,
        )
        if denied.returncode != 2 or (root / "imported").exists():
            raise AssertionError(f"Stale review unexpectedly allowed: {denied}")
        revision = write(root, hug)
        if args.native:
            native_check(root, hug, revision, args.follow)
        else:
            browser_check(root, hug, revision, args.chromium, args.follow)
        if (root / "called").exists() or (root / "reads").read_text().splitlines() != [
            "read"
        ] * 5:
            raise AssertionError("Launch submitted a form or read more than once")
    print("No dispatch. One read per automatic module and none for page forms.")


if __name__ == "__main__":
    main()

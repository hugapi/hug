"""Run 2, 5, 6, 10 in one temporary board. Use fresh copies for repair2/repair10."""

import argparse
import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import monotonic
from urllib.parse import unquote_plus

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "trials"))
from equivalent import DRAFT, EMAIL, call, params, read, require, serve, submit, visit
from test_board_maintenance import START, STEPS, TABLE, Maintenance, edit
from test_runtime import SUFFIX

SEEDS = [f"Seed {i}" for i in range(20)]
POSTS = {step: f"Saved at edit {step} <b>literal</b>" for step in TABLE}


def fixture(step, repair=False):
    files = START.copy()
    for i, change in enumerate(STEPS[:step], 1):
        name = "posts.py" if i in (1, 8, 9) else "app.py"
        files[name] = edit(files[name], *change)
    if repair:
        for name, old, new in (
            ("posts.py", "text: Annotated", "message: Annotated"),
            ("posts.py", "Post(email, text,", "Post(email, message,"),
            ("app.py", '["text"]', '["message"]'),
            ("app.py", 'focus_on_success="text"', 'focus_on_success="message"'),
        ):
            files[name] = edit(files[name], old, new)
    return files


def guard(root, step, repair):
    files = fixture(step, repair)
    expected = set(files)
    if not repair and step != 2:
        expected.add("board.sqlite3")
    require(
        not root.is_symlink()
        and Path(tempfile.gettempdir()).resolve() in root.resolve().parents,
        "Use a disposable project under the system temporary directory.",
    )
    require(
        {p.name for p in root.iterdir()} == expected, "Unexpected checkpoint files."
    )
    for path in root.iterdir():
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            "Use ordinary private files.",
        )
    for name, text in files.items():
        require((root / name).read_bytes() == text.encode(), "Unexpected board source.")


def check_reader(root, worker, names, *args):
    rows = read(root, worker, False, *args)
    require([r["text"] for r in rows["items"]] == names, "Unexpected reader history.")
    if args:
        require(not rows.get("next_cursor"), "Unexpected older records.")


def watch(peer, step, message, opened, reads):
    if step == 10:
        # A missing timer attribute alone would not rule out a background request.
        peer.wait_for_timeout(16_000)
        require(not reads, "Manual mode issued a background request.")
        expect(peer.locator("tbody")).not_to_contain_text(message)
    expect(peer.get_by_label("Text")).to_be_focused()
    with peer.expect_response(
        lambda r: r.request.headers.get("x-hug-table") == "recent_posts", timeout=22_000
    ) as update:
        if step == 10:
            peer.get_by_role("link", name="Refresh", exact=True).press("Enter")
    response = update.value
    require(response.status == 200 and EMAIL not in response.text(), "Unsafe refresh.")
    require(len(reads) == 1 and reads[0].method == "GET", "Unexpected peer requests.")
    require(DRAFT not in unquote_plus(reads[0].url), "Draft transmitted.")
    expect(peer.locator("tbody")).to_contain_text(message)
    expect(peer.get_by_label("Text")).to_have_value(DRAFT)
    if step == 6:
        require(monotonic() - opened >= 14, "Poll arrived too early.")
        expect(peer.get_by_label("Text")).to_be_focused()


def checkpoint(root, worker, browser, step):
    prior = [POSTS[n] for n in TABLE if n < step][::-1] + SEEDS[::-1]
    if step != 2:
        check_reader(root, worker, prior, "--limit", "50")
    message = POSTS[step]
    names = [message, *prior]
    with ExitStack() as stack:
        url = stack.enter_context(serve(root, worker, False))
        if step == 2:
            seed_page = visit(stack, browser, url)
            fields = params(seed_page) | {"email": EMAIL}
            for seed in SEEDS:
                res = seed_page.request.post(
                    url.geturl(), form=fields | {"text": seed}, max_redirects=0
                )
                require(res.status == 303, "Seeding failed.")
        # A fresh session must never receive the seeding writer's retained email.
        p = visit(stack, browser, url)
        require(EMAIL not in p.content(), "Private address in public page.")
        expect(p.locator("h1")).to_have_text(
            "Neighborhood board" if step == 2 else "Dispatches"
        )
        expect(p.locator("th")).to_have_text(
            ["Created", "Text"] if step == 2 else ["Text", "Created"]
        )
        seconds = {2: "30", 5: "30", 6: "15", 10: None}[step]
        require(
            p.locator("[data-hug-table]").get_attribute("data-seconds") == seconds,
            "Unexpected polling setting.",
        )
        text, email = p.get_by_label("Text"), p.get_by_label("Email")
        caption = "Share a post" if step == 2 else "Share"
        expect(text).to_have_attribute("rows", "7" if step == 10 else "5")
        email.fill("invalid")
        submit(p, "   ", 400, caption)
        summary = p.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(summary.get_by_role("link")).to_have_count(2)
        expect(text).to_have_value("   ")
        expect(email).to_have_value("invalid")
        check_reader(root, worker, prior, "--limit", "50")
        if step in (6, 10):
            opened = monotonic()
            peer = visit(stack, browser, url)
            reads = []
            peer.on("request", reads.append)
            peer.get_by_label("Text").fill(DRAFT)
        email.fill(EMAIL)
        submit(p, message, 303, caption)
        expect(p.locator("tbody")).to_contain_text(message)
        expect(p.locator("tbody b")).to_have_count(0)
        expect(email).to_have_value(EMAIL)
        expect(text).to_have_value("")
        expect(text).to_be_focused()
        expect(p.locator('.errors,.issue,[aria-invalid="true"]')).to_have_count(0)
        if step in (6, 10):
            watch(peer, step, message, opened, reads)
        column = "last-child" if step == 2 else "first-child"
        for offset in range(0, len(names), 10):
            if offset:
                p.get_by_role("link", name="Older").press("Enter")
            expect(p.locator("tbody td:" + column)).to_have_text(
                names[offset : offset + 10]
            )
            require(
                EMAIL not in p.locator("tbody").inner_html(), "Private email in table."
            )
    check_reader(root, worker, names[: 5 if step == 10 else 20])
    check_reader(root, worker, names, "--limit", "50")
    return len(names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("step", choices=["2", "5", "6", "10", "repair2", "repair10"])
    args = parser.parse_args()
    root = args.project.absolute()
    step = int(args.step.removeprefix("repair"))
    repair = args.step.startswith("repair")
    guard(root, step, repair)
    worker = Path(os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]).absolute()
    call(
        root,
        worker,
        "-IB",
        "-c",
        "import hug, importlib.util; assert importlib.util.find_spec('hug_studio') is None",
    )
    with sync_playwright() as pw, pw.chromium.launch() as browser:
        if repair:
            case = Maintenance()
            case.worker, case.hug, case.browser = (
                worker,
                worker.with_name("hug" + SUFFIX),
                browser,
            )
            case.verify_renamed(root)
            count = 1
        else:
            count = checkpoint(root, worker, browser, step)
    print(
        json.dumps(
            {
                "step": args.step,
                "count": count,
                "peer": {6: "poll", 10: "manual"}.get(step) if not repair else None,
            }
        )
    )


if __name__ == "__main__":
    main()

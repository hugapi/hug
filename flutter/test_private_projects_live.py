"""Exercise owner-scoped references with two users in three installed Flutter web sessions."""

import argparse
import os
import re
import runpy
import secrets
import select
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

helpers = runpy.run_path(str(Path(__file__).with_name("test_browser.py")))
click, frames = helpers["click"], helpers["frames"]

APP = """from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
import hug


def identify(request) -> str:
    member = request.member_from_env({"Kim": "WORKSHOP_KIM", "Jo": "WORKSHOP_JO"})
    if Path(f"{member}.revoked").exists():
        raise PermissionError
    return member


@dataclass
class Project:
    title: str
    _owner: str
    archived: bool = False


db = hug.store.sqlite("private.sqlite3")
projects = db.collection("projects", Project)
ProjectID = Annotated[int, hug.Reference(
    projects, label="title", owner="_owner", archived="archived"
)]


@dataclass
class Session:
    project: ProjectID
    _author: str
    note: str


sessions = db.collection("sessions", Session, reference_owner="_author")


def _mark(*parts):
    with open("calls", "a") as log:
        print(*parts, file=log)


def start(project: ProjectID, *, _actor):
    _mark("start", _actor, project)
    sessions.add(Session(project, _actor, "First draft"))
    return "Started"


def revise(entry: int, revision: int, note: str, *, _actor):
    try:
        with db.transaction():
            sessions.get_many([entry], where={"_author": _actor})
            sessions.update(entry, revision, note=note)
    except hug.store.Conflict:
        raise hug.InputError("revision", "Review your latest sessions.") from None
    _mark("revised", _actor)
    return "Saved"


def recent(cursor=None, limit=5, *, _actor):
    _mark("read", _actor)
    page = sessions.snapshots(cursor, limit, where={"_author": _actor})
    related = projects.get_many(
        (item.record.project for item in page.items), where={"_owner": _actor}
    )
    return page.map(lambda item: {
        "entry": item.id, "revision": item.revision, "note": item.record.note,
        "title": related[item.record.project].record.title,
    })


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    create = hug.form(start)
    edit = hug.form(revise)
    return hug.column(
        hug.heading(f"Workshop for {_actor}"),
        create,
        hug.table(recent, columns=["entry", "revision", "title", "note"],
                  refresh_on=(create.success, edit.success), notify_peers=_actor),
        edit,
    )
"""


def exercise(browser, root, venv, url, env):
    origin = urlsplit(url)
    assert origin.hostname == "127.0.0.1" and origin.fragment
    host = "http://" + origin.netloc
    outbound = []

    def calls():
        return (root / "calls").read_text().splitlines()

    def member(actor, width):
        page = browser.new_page(
            service_workers="block",
            viewport={"width": width, "height": 844},
            is_mobile=width < 600,
            has_touch=width < 600,
        )
        page.set_default_timeout(8000)

        def local_only(route):
            if route.request.url.startswith(host + "/"):
                return route.continue_()
            outbound.append(route.request.method)
            route.abort()

        page.route("**/*", local_only)
        page.goto(url)
        expect(page.locator("input[type=password]")).to_be_focused()
        frames(page)
        page.keyboard.type(env["WORKSHOP_" + actor.upper()], delay=25)
        with page.expect_request(
            lambda r: (
                r.url == host + "/session" and r.post_data_json["action"] == "read"
            )
        ) as first:
            click(page, "Sign in")
        access = first.value.post_data_json["access"]
        expect(
            page.get_by_role("group", name="Recent No entries yet.")
        ).to_be_attached()
        click(page, "Choose Project")

        def send(action, target, **fields):
            response = page.request.post(
                host + "/session",
                headers={"Origin": host, "X-Hug-Session": origin.fragment},
                data={"action": action, "access": access, "id": target, **fields},
            )
            assert response.ok
            return response.json()

        return page, send

    kim, first = member("Kim", 360)
    other, mirror = member("Kim", 1280)
    jo, second = member("Jo", 1280)
    for page, ids in ((kim, [3, 2, 1]), (jo, [4])):
        buttons = page.get_by_role("button", name=re.compile(" · ID "))
        expect(buttons).to_have_text([f"Desk · ID {n}" for n in ids])
    click(kim, "Desk · ID 3")
    frames(kim)
    click(jo, "Desk · ID 4")
    frames(jo)
    # A separate writer retires the selected project after the picker read.
    admin(root, venv, "projects.update(3, 1, archived=True)")
    click(kim, "Start")
    expect(
        kim.locator("flt-semantics").get_by_text("Choose an available record")
    ).to_be_attached()
    for send, other_id in ((first, "4"), (second, "1")):
        denied = send("submit", "start", values={"project": other_id})
        assert "project" in denied["errors"]
        for unavailable in ("3", "999"):
            assert send("submit", "start", values={"project": unavailable}) == denied
    assert calls() == ["read Kim", "read Kim", "read Jo"]
    click(kim, "Change Project")
    click(kim, "Desk · ID 2")
    expect(
        kim.locator("flt-semantics").get_by_text("Choose an available record")
    ).not_to_be_attached()
    frames(kim)
    click(kim, "Start")
    expect(
        kim.get_by_role("group", name=re.compile("Recent .*Entry 5 Revision 1"))
    ).to_be_attached()
    assert mirror("check_changes", "recent") == {"stale": True}
    assert second("check_changes", "recent") == {"stale": False}
    click(jo, "Start")
    expect(
        jo.get_by_role("group", name=re.compile("Recent .*Entry 6 Revision 1"))
    ).to_be_attached()
    assert first("check_changes", "recent") == {"stale": False}
    assert calls() == [
        "read Kim",
        "read Kim",
        "read Jo",
        "start Kim 2",
        "read Kim",
        "start Jo 4",
        "read Jo",
    ]

    def revise(send, entry, note):
        return send(
            "submit", "revise", values={"entry": entry, "revision": "1", "note": note}
        )

    refused = revise(second, "5", "Wrong owner")
    assert "revision" in refused["errors"]
    assert refused == revise(first, "6", "Wrong owner")
    assert mirror("read", "recent")["rows"] == [["5", "1", "Desk", "First draft"]]
    assert "result" in revise(first, "5", "Kim only")
    assert refused == revise(mirror, "5", "Stale")
    assert calls().count("revised Kim") == 1 and "revised Jo" not in calls()
    assert first("read", "recent")["rows"] == [["5", "2", "Desk", "Kim only"]]
    assert second("read", "recent")["rows"] == [["6", "1", "Desk", "First draft"]]
    admin(
        root,
        venv,
        """assert sessions.get(5).record.project == 2
try:
    sessions.add(Session(2, "Jo", "Wrong owner"))
except hug.store.Conflict:
    pass
else:
    raise AssertionError("Cross-owner storage link accepted")
""",
    )

    before = calls()
    (root / "Kim.revoked").touch()
    click(kim, "Start")
    expect(kim.locator("flt-semantics").get_by_text("Access ended.")).to_be_attached()
    expect(kim.get_by_text("Desk", exact=False)).to_have_count(0)
    assert mirror("check_changes", "recent")["denied"]
    assert first("lookup", "start", field="project", query="")["denied"]
    assert first("read", "recent")["denied"]
    assert first("submit", "start", values={"project": "2"})["denied"]
    assert calls() == before and not outbound
    assert "result" in revise(second, "6", "Jo only")
    kim.close()
    other.close()
    jo.close()


def admin(root, venv, statement):
    subprocess.run(
        [
            venv / "python",
            "-IB",
            "-c",
            "from runpy import run_path; globals().update(run_path('app.py'))\n"
            + statement,
        ],
        cwd=root,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    venv = args.venv.resolve() / "bin"
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as driver:
        root = Path(folder)
        (root / "app.py").write_text(APP)
        admin(
            root,
            venv,
            "for owner in ['Kim'] * 3 + ['Jo']: projects.add(Project('Desk', owner))",
        )
        env = {
            **os.environ,
            "HUG_PYTHON": str(venv / "python"),
            "WORKSHOP_KIM": secrets.token_hex(16),
            "WORKSHOP_JO": secrets.token_hex(16),
        }
        with (
            driver.chromium.launch(executable_path=args.chromium) as browser,
            subprocess.Popen(
                [venv / "hug", "web", "--sign-in", "--no-open", "app.py"],
                cwd=root,
                env=env,
                stdout=subprocess.PIPE,
                text=True,
            ) as app,
        ):
            try:
                if not select.select([app.stdout], [], [], 15)[0]:
                    raise TimeoutError("Private workshop did not start.")
                url = app.stdout.readline().strip()
                try:
                    exercise(browser, root, venv, url, env)
                except (Error, AssertionError) as exc:
                    report = str(exc).partition("Aria snapshot:")[0]
                    for value in [
                        env["WORKSHOP_JO"],
                        env["WORKSHOP_KIM"],
                        urlsplit(url).fragment,
                    ]:
                        if value:
                            report = report.replace(value, "[redacted]")
                    raise AssertionError(report) from None
                print(
                    "Verified private project choices, edits, peer isolation and revocation."
                )
            finally:
                app.terminate()

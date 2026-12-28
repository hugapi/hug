"""Use Chromium studio to review, start and stop real Linux applications.

Run with the isolated launcher and Playwright interpreter as in
rehearse_page_run_native.py. The browser receives no desktop credentials.
"""

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse_page_run_native import CASES, SOURCE, accessibility, focused_placement

ROOT = Path("/projects")


def drive(chrome, launcher, group):
    import rehearse_numeric_page as numeric
    from playwright.sync_api import expect
    from rehearse import button, visit
    from rehearse_visual import click, exchange, pick

    root = ROOT / group
    root.mkdir()
    file = "app.py"
    if group == "form":
        (root / file).write_bytes(SOURCE)
        cases = list(CASES)
    elif group == "numeric":
        (root / file).write_text(numeric.SOURCE)
        cases = ["numeric"]
    elif group == "tools":
        file = "activities.py"
        code = (
            Path("/trial/activities.py")
            .read_text()
            .replace(
                "from datetime import datetime",
                'from datetime import datetime\nfrom pathlib import Path\nPath("imports").open("a").write("1")',
            )
        )
        for statement in ("_activities.append(activity)", "return title.upper()"):
            assert code.count(statement) == 1
            code = code.replace(
                statement, 'Path("submitted").touch()\n    ' + statement
            )
        (root / file).write_text("from prices import rate\n" + code)
        (root / "prices.py").write_text("rate = 2\n")
        (root / "hug.layout.toml").write_bytes(
            (HERE / "linked_style.toml").read_bytes()
        )
        cases = [
            "module",
            "block annex",
            "block main",
            "field activity.author",
            "action export_activity",
            "tool export_activity",
            "result activities",
            "result export_activity",
        ]
    else:
        file = "."
        for package in ("pkg", "pkg/nested", "pkg/other"):
            folder = root / package
            folder.mkdir()
            prefix = 'from pathlib import Path\nPath("imported").touch()\n'
            (folder / "__init__.py").write_text(prefix)
            if package != "pkg":
                (folder / "rates.py").write_text(
                    prefix + "def cost(count:int)->int: return count * 3\n"
                )
        cases = ["project", "package"]

    def snapshot():
        return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    before = snapshot()
    with visit(
        chrome, root, [launcher, "hug", "design", "--web", "--no-open", file]
    ) as page:
        page.set_viewport_size({"width": 1500, "height": 1400})
        for index, case in enumerate(cases):
            initial = snapshot()
            op = "run"
            accept = "Trust and run"
            if group == "numeric":
                approval = numeric.review(page, "Desktop", malformed=True)
            else:
                review = "runreview"
                if group == "form":
                    leaf = case not in {"form", "heading"}
                    node = "0.0" if case == "heading" else "0.1"
                    location = node + (" · " + case if leaf else "")
                    click(page, "Compare page sizes")
                    label = (
                        case + " · form writer"
                        if leaf
                        else ("heading" if case == "heading" else "form writer")
                    )
                    pick(page, "Select layer", label + " · " + node)
                    click(page, "Show in page")
                    click(page, "Run from component " + location)
                elif group == "tools":
                    review = "adaptive_run_review"
                    op = "adaptive_run"
                    if case == "module":
                        click(page, "Run app")
                    else:
                        layer = {
                            "block annex": "Select Annex",
                            "block main": "Select Main",
                            "field activity.author": "Select Field activity.author",
                            "action export_activity": "Export Activity Form",
                            "tool export_activity": "Export Activity Form",
                            "result activities": "Activities Result",
                            "result export_activity": "Select Export Activity result",
                        }[case]
                        button(page, layer).first.dispatch_event("click")
                        click(
                            page,
                            "Run from "
                            + (
                                "field create_activity.activity.author"
                                if case == "field activity.author"
                                else case
                            ),
                        )
                else:
                    op = "project_browser_start"
                    review = "project_browser_review"
                    accept = "Open picker"
                    if case == "package":
                        click(page, "Packages and modules (1)")
                        for package in ("pkg", "pkg/nested"):
                            click(page, package)
                            expect(
                                page.get_by_role(
                                    "heading", name=package.split("/")[-1], exact=True
                                )
                            ).to_be_attached()
                    click(page, f"Run {case} browser")
                with exchange(page, "op", review) as reviewed:
                    click(page, "Desktop")
                data = reviewed.value.json()["result"]
                assert data["kind"] == "flutter_native"
                approval = data["approval"]
                if group == "form":
                    assert data["route"] == "/desk" and data["focus_node"] == node + (
                        "/" + case.replace(" ", "/") if leaf else ""
                    )
                    if case != "heading":
                        assert data["page_context"]["focus"]["key"] == "entry"
                if group == "tools":
                    if case == "module":
                        assert not data.get("focus")
                    elif case == "field activity.author":
                        assert data["focus"] == {
                            "kind": "field",
                            "name": "create_activity",
                            "field": "activity.author",
                        }
                    else:
                        kind, name = case.split()
                        assert data["focus"] == {"kind": kind, "name": name}
                if group == "picker":
                    assert data["package"] == (
                        "pkg.nested" if case == "package" else ""
                    )
            expect(button(page, accept)).to_be_enabled()
            assert snapshot() == initial
            if case == "module":
                dependency = root / "prices.py"
                dependency.write_text("rate = 3\n")
                with exchange(page, "op", op) as stale:
                    click(page, accept)
                assert stale.value.status == 409 and not stale.value.json()["ok"]
                assert snapshot() == {**initial, dependency: b"rate = 3\n"}
                dependency.write_bytes(initial[dependency])
                with exchange(page, "op", "runstatus") as checked:
                    click(page, "Check status")
                assert checked.value.json()["result"] == {"running": False}
                click(page, "Close")
                click(page, "Run app")
                with exchange(page, "op", review) as fresh:
                    click(page, "Desktop")
                previous = approval
                approval = fresh.value.json()["result"]["approval"]
                assert approval != previous and snapshot() == initial
            with exchange(page, "op", op) as launched:
                click(page, accept)
            assert launched.value.request.post_data_json["approval"] == approval
            running = launched.value.json()["result"]
            assert running["running"] and not running.get("url")
            expect(button(page, "Stop app")).to_be_enabled()
            print(group, case, flush=True)
            assert sys.stdin.readline().strip() == "stop"
            with exchange(page, "op", "stop") as stopped:
                click(page, "Stop app")
            assert stopped.value.request.post_data_json["id"] == running["id"]
            assert stopped.value.json()["result"] == {"running": False}
            print("closed", flush=True)
            assert sys.stdin.readline().strip() == "next"
            click(page, "Close")
            expect(button(page, "Stop app")).to_have_count(0)
            expected = dict(before)
            if group == "numeric":
                expected[root / "loaded"] = b""
                expected[root / "calls"] = b"int 7\n"
            elif group != "picker":
                expected[root / "imports"] = b"1" * (index + 1)
            assert snapshot() == expected, case


def desktop(launcher):
    import gi
    from native_smoke import controls, isolate, wait

    gi.require_version("Atspi", "2.0")

    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        accessibility(stack)
        app = controls("org.hugapi.hug_flutter")

        with subprocess.Popen(
            ["/trial/python", "-IB", __file__, "--drive", launcher],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as driver:
            try:
                for line in driver.stdout:
                    group, case = line.strip().split(" ", 1)
                    if group == "form":
                        wait(
                            lambda case=case: focused_placement(app, *CASES[case][1:]),
                            case,
                        )
                    elif group == "tools" and case != "module":
                        role, label = {
                            "block annex": ("group", "Annex"),
                            "block main": ("group", "Main"),
                            "field activity.author": ("text", "Activity · Author"),
                            "action export_activity": ("button", "Export Activity"),
                            "tool export_activity": ("panel", "Export Activity"),
                            "result activities": ("panel", "Refresh"),
                            "result export_activity": (
                                "heading",
                                "Submit to see a result.",
                            ),
                        }[case]
                        wait(
                            lambda role=role, label=label: focused_placement(
                                app, role, label
                            ),
                            case,
                        )
                    else:
                        label = {
                            "numeric": "Book details",
                            "module": "Create Activity",
                            "project": "Project",
                            "package": "pkg / nested",
                        }[case]
                        wait(
                            lambda label=label: any(
                                label in (n.get_name() or "") for n in app.nodes()
                            ),
                            case,
                        )
                    driver.stdin.write("stop\n")
                    driver.stdin.flush()
                    assert driver.stdout.readline().strip() == "closed"
                    wait(lambda: not list(app.nodes()), "Stop")
                    driver.stdin.write("next\n")
                    driver.stdin.flush()
                    print("Verified", group, case, flush=True)
                assert driver.wait(timeout=8) == 0
            except Exception:
                print(
                    [(n.get_role_name(), n.get_name()) for n in app.nodes()][:26],
                    flush=True,
                )
                raise
            finally:
                if driver.poll() is None:
                    driver.terminate()


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] == "--drive":
        from playwright.sync_api import Error, sync_playwright

        try:
            with (
                sync_playwright() as pw,
                pw.chromium.launch(
                    executable_path="/trial/headless/chrome-headless-shell"
                ) as chrome,
            ):
                for name in ("form", "tools", "numeric", "picker"):
                    drive(chrome, Path(sys.argv[2]), name)
        except (AssertionError, Error) as exc:
            raise AssertionError(re.sub(r"#[0-9a-f]{64}", "#…", str(exc))) from None
    elif HERE == Path("/trial"):
        desktop(Path(sys.argv[1]))
    else:
        from rehearse_interrupt_native import sandbox

        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("launcher", type=Path)
        parser.add_argument("--chromium", type=Path, required=True)
        args = parser.parse_args()
        launcher = args.launcher.resolve(strict=True)
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(
                launcher,
                folder,
                scenario="cross_run",
                chromium=args.chromium.resolve(strict=True),
            )

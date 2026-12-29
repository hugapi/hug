"""Navigate inside two installed Flutter apps on loopback and private KWin.

Supply an isolated studio launcher with its sibling app-only launcher.
Only the latter runs this exercise on disposable files.
"""

import argparse
import os
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MODULE = "desk.py"
TARGET = ("--page", "/desk", "--sign-in", MODULE)
DRAFT = "Keep these wheels"
DESK = "Repair desk"
HISTORY = "Repair history"


def fixture(root):
    source = (HERE / "fixtures" / "guarded_navigation.py").read_text()
    # Only the runtime variation observes the destination factory.
    at = "def history(*, _actor):\n"
    assert source.count(at) == 1
    module = root / MODULE
    observe = (
        '    with Path("opened").open("a") as log:\n        print("visit", file=log)\n'
    )
    write = (
        'with Path("called").open("a") as log:\n        print(_actor, note, file=log)'
    )
    module.write_text(
        source.replace(at, at + observe).replace('Path("called").touch()', write)
    )


def exercise(root, marker, driver):
    def checks():
        return (root / "checks").read_text().splitlines().count("check")

    original = (root / MODULE).read_bytes()
    driver.wait("Sign in to /desk")
    assert DESK not in driver.labels() and HISTORY not in driver.labels()
    assert not (root / "checks").exists()
    driver.sign_in()
    driver.wait(DESK)
    assert HISTORY not in driver.labels() and "Other department" not in driver.labels()
    driver.unavailable()
    before = checks()
    assert before > 0
    driver.enter()
    driver.tap("View history")
    driver.tap("Cancel")
    driver.note(DRAFT)
    driver.tap("View history")
    driver.wait("Leave page")
    assert not (root / "opened").exists() and checks() == before
    driver.tap("Leave page")
    driver.wait(HISTORY)
    assert checks() > before and (root / "opened").exists()
    assert DRAFT not in driver.labels() and DESK not in driver.labels()
    before = checks()
    driver.tap("Back")
    driver.wait(DESK)
    assert checks() > before
    driver.note("")
    assert HISTORY not in driver.labels()
    called = root / "called"
    assert not called.exists()
    if marker == "changed":
        driver.enter("Approved")
        driver.tap("Save note")
        driver.wait("Saved")
        assert called.read_text().splitlines() == ["Ari Approved"]
    driver.enter()
    before = checks()
    driver.tap("View history")
    driver.wait("Leave page")
    opened = (root / "opened").read_bytes()
    (root / marker).touch()
    driver.tap("Leave page")
    driver.wait("Access ended.")
    assert checks() > before and (root / "opened").read_bytes() == opened
    assert all(
        v not in driver.labels()
        for v in (DESK, HISTORY, DRAFT, "Save note", "View history")
    )
    assert not (root / "other-provider").exists()
    writes = called.read_text().splitlines() if called.exists() else []
    assert writes == (["Ari Approved"] if marker == "changed" else [])
    assert (root / MODULE).read_bytes() == original


def browser_trial(browser, launcher, root, marker):
    from playwright.sync_api import expect
    from rehearse import button, enter, visit
    from rehearse_correction import sign_in

    fixture(root)
    command = [launcher, "hug", "web", "--no-open", *TARGET]
    with visit(browser, root, command) as page:

        class Browser:
            def labels(self):
                return page.locator("body").aria_snapshot()

            def wait(self, text):
                expect(page.get_by_text(text, exact=False).first).to_be_attached()

            def sign_in(self):
                sign_in(page, "fictional")

            def tap(self, name):
                button(page, name).click()

            def unavailable(self):
                expect(button(page, "Manager (unavailable)")).to_be_disabled()

            def enter(self, value=DRAFT):
                enter(page, "Note", value)

            def note(self, value):
                box = page.get_by_role("textbox", name="Note")
                box.click()
                expect(box).to_have_value(value)

        url = page.url
        recorded = []
        page.on(
            "response",
            lambda r: recorded.append(r) if r.request.method == "POST" else None,
        )
        exercise(root, marker, Browser())
        assert page.url == url
        # Record actions without printing any session payload on failure.
        assert [
            r.request.post_data_json["action"]
            for r in recorded
            if r.request.post_data_json["action"] != "open"
        ] == [
            "sign_in",
            "navigate",
            "back",
            *(["submit"] if marker == "changed" else []),
            "navigate",
        ]
        for response in recorded:
            body = response.text()
            for path in ("/private", "/history"):
                assert path not in body and path not in response.request.post_data
            assert "Other department" not in body
            assert "fictional" not in body and DRAFT not in body
            if response.request.post_data_json["action"] != "sign_in":
                assert "authorization" not in response.request.post_data_json
                assert DRAFT not in response.request.post_data


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        os.chdir(root)
        with running(launcher, "hug", "ui", *TARGET) as child:
            os.chdir(tmp)
            app = controls("org.hugapi.hug_flutter")
            from gi.repository import Atspi

            class Desktop:
                def labels(self):
                    return " ".join(n.get_name() or "" for n in app.nodes())

                def wait(self, text):
                    wait(lambda: text in self.labels(), text)

                def sign_in(self):
                    entry = wait(
                        lambda: next(
                            (
                                n
                                for n in app.nodes()
                                if "Authorization" in (n.get_name() or "")
                                and n.get_state_set().contains(Atspi.StateType.FOCUSED)
                            ),
                            None,
                        ),
                        "Authorization",
                    )
                    assert Atspi.EditableText.set_text_contents(entry, "fictional")
                    time.sleep(0.25)
                    self.tap("Sign in")

                def tap(self, name):
                    app.tap("button", name)
                    time.sleep(0.3)

                def unavailable(self):
                    other = app.find("button", "Manager (unavailable)")
                    assert other and not other.get_n_actions()

                def enter(self, value=DRAFT):
                    app.enter("Note", value)

                def note(self, value):
                    assert app.value("Note") == value

            exercise(root, "revoked", Desktop())
            close_window(next(app.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
    print("KWin verified guarded navigation, cancel, return and revocation.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--host", choices=("native", "web", "both"), default="both")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep Python assertions enabled.")
    launcher = args.launcher.resolve(strict=True)
    if HERE == Path("/trial"):
        desktop(launcher.with_name("app-only"))
        return
    if args.host != "native":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as driver, driver.chromium.launch() as browser:
            for marker in ("changed", "revoked"):
                with tempfile.TemporaryDirectory() as directory:
                    browser_trial(
                        browser, launcher.with_name("app-only"), Path(directory), marker
                    )
                print(
                    f"Chromium verified guarded navigation, cancel, return and {marker} actor.",
                    flush=True,
                )
    if args.host != "web":
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as directory:
            fixture(Path(directory))
            sandbox(launcher, directory, scenario="guarded_navigation")


if __name__ == "__main__":
    main()

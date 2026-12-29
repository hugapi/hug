"""Use a disposable installed studio and the fictional Household Clock example."""

import os
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def web(launcher, root):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_visual import click, exchange, pick

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        with visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "app.py"]
        ) as page:
            page.set_viewport_size({"width": 1680, "height": 1450})

            def label(s):
                return button(page, s)

            def text():
                return page.locator("body").aria_snapshot()

            try:
                expect(label("Terminal preview")).to_be_enabled()
                previous = "home"
                for name in ["home", "journal", "history", "manage", "home"]:
                    if previous != name:
                        click(page, f"Open page {previous} · app.py")
                        page.get_by_role(
                            "menuitem", name=name + " · app.py", exact=True
                        ).click()
                        previous = name
                        expect(label(f"Open page {name} · app.py")).to_be_enabled()
                    expect(label("Terminal preview")).to_be_enabled()
                    click(page, "Terminal preview")
                    expect(label("80×24")).to_be_enabled()
                    expect(
                        button(page, "1 Home  2 Journal  3 Timeline  4 Activities")
                    ).to_be_visible()
                    click(page, "40×16")
                    assert "No actions run" in text()
                    click(page, "Close page preview")
                assert set(root.iterdir()) == {root / "app.py"}
                click(page, "Page styles")
                click(page, "Target filters")
                pick(page, "Renderer Any", "Terminal")
                pick(page, "Emphasis By role", "Emphasis Bold")
                click(page, "Terminal preview")
                click(page, "Terminal style sources")
                expect(label("Close")).to_be_enabled()
                assert "emphasis · bold" in text()
                click(page, "Close")
                click(page, "Close page preview")
                layout = root / "hug.layout.toml"
                for action in ["Review styles", "Undo", "Redo"]:
                    op = (
                        "page_style" if action == "Review styles" else "page_style_undo"
                    )
                    with exchange(page, "op", op) as r:
                        click(page, action)
                    info = r.value.json()["result"]
                    assert "terminal" in info["diff"]
                    expect(label("Save changes")).to_be_disabled()
                    page.get_by_role(
                        "checkbox", name="I reviewed the page styles"
                    ).dispatch_event("click")
                    with exchange(page, "op", op) as save:
                        click(page, "Save changes")
                    assert save.value.request.post_data_json["digest"] == info["digest"]
                    expect(label("Page styles")).to_be_enabled()
                    if action == "Undo":
                        assert not layout.exists() or not layout.read_bytes()
                    else:
                        assert tomllib.loads(layout.read_text())["appearance"][
                            "app.py:home"
                        ]["rules"] == {"terminal": {"emphasis": "bold"}}
                click(page, "Run app")
                click(page, "Terminal")
                expect(label("Trust and run")).to_be_enabled()
                with (root / "app.py").open("a") as stream:
                    stream.write("\n# external edit\n")
                click(page, "Trust and run")
                expect(label("Trust and run")).to_have_count(0)
                assert not (root / "imported").exists()
                print(
                    "Chromium simulated all four routes, reviewed terminal style, undo/redo and stale refusal"
                )
            except Exception:
                print(text()[:1150], text()[-950:])
                raise
        browser.close()


def ttys():
    for file in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if b"--project-review" in file.read_bytes() and os.readlink(
                file.parent / "fd/0"
            ).startswith("/dev/pts/"):
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue
    return False


def browser_terminal(launcher):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_visual import click, exchange

    root = Path("/projects")
    with (
        sync_playwright() as pw,
        pw.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
        visit(
            chrome, root, [launcher, "hug", "design", "--web", "--no-open", "app.py"]
        ) as page,
    ):
        page.set_viewport_size({"width": 1680, "height": 1450})
        expect(button(page, "Terminal preview")).to_be_enabled()
        click(page, "Terminal preview")
        expect(button(page, "40×16")).to_be_enabled()
        click(page, "Close page preview")
        click(page, "Open page home · app.py")
        page.get_by_role("menuitem", name="journal · app.py", exact=True).click()
        expect(button(page, "Open page journal · app.py")).to_be_enabled()
        click(page, "Run app")
        with exchange(page, "op", "runreview") as review:
            click(page, "Terminal")
        info = review.value.json()["result"]
        assert info["kind"] == "terminal" and info["route"] == "/journal"
        assert not (root / "imported").exists()
        click(page, "Trust and run")
        expect(button(page, "Stop app")).to_be_enabled()
        for _ in range(100):
            if ttys() and (root / "imported").exists():
                break
            page.wait_for_timeout(100)
        else:
            raise AssertionError("expected a reviewed terminal on a PTY")
        with exchange(page, "op", "stop") as stopped:
            click(page, "Stop app")
        assert stopped.value.json()["result"] == {"running": False}
        for _ in range(100):
            if not ttys():
                break
            page.wait_for_timeout(100)
        assert not ttys()
        assert (root / "imported").read_text() == "opened"
        print("Chromium launched and stopped /journal on a real terminal")


def desktop(launcher):
    from native_smoke import controls, isolate, running, wait

    root = Path("/projects")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        if Path("/trial/headless").is_dir():
            subprocess.run(
                ["/trial/python", "-IB", __file__, launcher, "--drive"],
                check=True,
                timeout=70,
            )
            return
        os.chdir(root)
        with running(launcher, "hug", "design", "app.py"):
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tap(s):
                ui.tap("button", s)
                time.sleep(0.4)

            def text():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            try:
                tap("Terminal preview")
                assert "1 Home 2 Journal 3 Timeline 4 Activities" in text()
                tap("40×16")
                assert "No actions run" in text()
                tap("80×24")
                tap("Close page preview")
                tap("Run app")
                tap("Terminal")
                assert not (root / "imported").exists()
                tap("Trust and run")
                wait((root / "imported").exists, "approved import")
                wait(lambda: ui.find("button", "Stop app"), "terminal launched")

                wait(ttys, "real pty")
                tap("Stop app")
                wait(lambda: not ttys(), "terminal closed")
                assert (root / "imported").read_text() == "opened"
                print(
                    "KWin simulated 40 and 80 columns, approved one real terminal launch, then stopped it"
                )
            except Exception:
                print(text()[:1250], text()[-850:])
                raise


if __name__ == "__main__":
    launcher = Path(sys.argv[1]).resolve()
    if HERE == Path("/trial"):
        if "--drive" in sys.argv:
            browser_terminal(launcher)
        else:
            desktop(launcher)
    else:
        with tempfile.TemporaryDirectory(dir=launcher.parent) as d:
            project = Path(d)
            (project / "app.py").write_text(
                Path(sys.argv[2]).read_text()
                + '\nfrom pathlib import Path as _Path\n_Path("imported").open("a").write("opened")\n'
            )
            if "--native" in sys.argv or "--chromium" in sys.argv:
                from rehearse_interrupt_native import sandbox

                sandbox(
                    launcher,
                    d,
                    scenario="terminal",
                    chromium=Path(sys.argv[-1]).resolve(strict=True)
                    if "--chromium" in sys.argv
                    else None,
                )
            else:
                web(launcher, project)

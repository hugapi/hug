"""Run --venv PATH with --native or --chromium PATH on an installed pair."""

import argparse
import base64
import runpy
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOT = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNQcGgAAAFkAOHHE8n2AAAAAElFTkSuQmCC"
PNG = base64.b64decode(DOT)
SOURCE = """\
import hug

hug.assets("/icons", directory="icons")

def identify(request):
    if request.authorization != "Fiction":
        raise PermissionError
    return "member"

@hug.page("/")
def public():
    return hug.column(
        hug.image("/icons/dot.png", alt="Workbench"),
        hug.image("/icons/dot.png", alt=""),
        hug.image("/icons/missing.png", alt="Hinge"),
    )

@hug.page("/member", provide={"_actor": identify})
def member(*, _actor):
    return hug.image("/icons/dot.png", alt="Approved diagram")
"""


GUARDED = ["--page", "/member", "--sign-in"]


def browser(root, hug, chrome):
    from playwright.sync_api import expect, sync_playwright

    web = runpy.run_path(str(HERE / "test_browser.py"))
    with sync_playwright() as p, p.chromium.launch(executable_path=chrome) as client:
        for flags in ([], GUARDED):
            with web["session"](client, [hug, "web", *flags], root, "app.py", 375) as (
                page,
                actions,
            ):
                if not flags:
                    expect(page.get_by_role("img", name="Workbench")).to_be_attached()
                    expect(
                        page.get_by_text("Image unavailable. Hinge", exact=False)
                    ).to_be_attached()
                    expect(page.get_by_role("img")).to_have_count(1)
                    assert actions == ["open"]
                    continue
                for token in ("Other", "Fiction"):
                    expect(page.locator("input[type=password]")).to_be_focused()
                    expect(page.get_by_role("img")).to_have_count(0)
                    web["frames"](page)
                    page.keyboard.type(token, delay=25)
                    web["click"](page, "Sign in")
                    if token == "Other":
                        expect(
                            page.get_by_text("Sign-in failed.", exact=False).first
                        ).to_be_attached()
                expect(
                    page.get_by_role("img", name="Approved diagram")
                ).to_be_attached()
                web["click"](page, "Sign out")
                expect(page.get_by_role("img")).to_have_count(0)
                assert actions == ["open", "sign_in", "sign_in", "sign_out"]


def native(root, hug):
    helpers = runpy.run_path(str(HERE / "native_smoke.py"))
    wait = helpers["wait"]
    with ExitStack() as stack:
        helpers["isolate"](root, stack)
        controls = helpers["controls"]("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def visible(label):
            return any(label in (n.get_name() or "") for n in controls.nodes())

        for flags in ([], GUARDED):
            with helpers["running"](hug, "ui", *flags, "app.py"):
                try:
                    if not flags:
                        wait(
                            lambda: visible("Image unavailable. Hinge"), "Missing image"
                        )
                        wait(lambda: visible("Workbench"), "Alt")
                        assert not visible("Image unavailable. Workbench")
                    else:
                        for token in ("Other", "Fiction"):
                            assert not visible("Approved diagram")
                            node = wait(
                                lambda: controls.find("password text", "Authorization"),
                                "Access prompt",
                            )
                            assert Atspi.EditableText.set_text_contents(node, token)
                            controls.tap("button", "Sign in")
                            if token == "Other":
                                wait(lambda: visible("Sign-in failed."), "Denied")
                        wait(lambda: visible("Approved diagram"), "Approved")
                        assert not visible("Image unavailable. Approved")
                except Exception:
                    print([(n.get_role_name(), n.get_name()) for n in controls.nodes()])
                    raise
            wait(lambda: not list(controls.nodes()), "Close")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--native", action="store_true")
    host.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    hug = args.venv.resolve(strict=True) / "bin" / "hug"
    scratch = HERE.parent / "target" / "views-tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="image-") as folder:
        root = Path(folder)
        (root / "icons").mkdir()
        (root / "icons" / "dot.png").write_bytes(PNG)
        (root / "app.py").write_text(SOURCE, encoding="utf-8")
        if args.native:
            native(root, hug)
        else:
            browser(root, hug, args.chromium)
    print("Mounted image, decorative image, missing image and guarded image passed.")

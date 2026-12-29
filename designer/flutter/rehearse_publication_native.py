"""Exercise a matched installed Flutter Studio on a private Wayland display."""

import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flutter"))
from native_smoke import controls, isolate, running, wait


def check(cli):
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        isolate(root, stack, width=1360, height=1100)
        os.environ["TMPDIR"] = folder
        os.environ["PATH"] = str(cli.parent) + os.pathsep + os.environ["PATH"]
        project = root / "site"
        project.mkdir()
        os.chdir(project)
        file = project / "app.py"
        source = """import hug
from pathlib import Path
Path(__file__).with_name("executed").touch()
@hug.page("/")
def index():
    return hug.column(hug.heading("Coast"), hug.text("Tide table"))  # handwritten
"""
        file.write_text(source)
        with running(cli, "design", ".", "--site", "--native"):
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.value("heading") == "Coast", "Open saved page")
            assert ui.value("text") == "Tide table"
            ui.enter("heading", "Shore")
            wait(
                lambda: any(
                    "Shore" in (n.get_name() or "")
                    for n in ui.nodes()
                    if n.get_role_name() != "text"
                ),
                "Inert preview",
            )
            ui.tap("button", "Save changes")
            expected = source.replace('"Coast"', "'Shore'")
            wait(lambda: file.read_text() == expected, "Preserve handwritten bytes")
            wait(lambda: ui.find("button", "Reopen").get_n_actions(), "Saved")
            ui.tap("button", "Reopen")
            wait(lambda: ui.value("heading") == "Shore", "Reopen edited heading")
            assert not Path("executed").exists()
            assert not ui.find("button", "Export static website").get_n_actions()
            wait(lambda: ui.find("check box", "I trust").get_n_actions(), "Trust ready")
            ui.tap("check box", "I trust this project")
            wait(
                lambda: ui.find("button", "Export static website").get_n_actions(),
                "Confirm trust",
            )
            ui.tap("button", "Export static website")
            page = Path("dist/index.html")
            wait(page.exists, "Export installed website")
            assert "Shore" in page.read_text()
            assert Path("executed").exists()
            print(
                "Native Studio saved, reopened and explicitly exported a handwritten page."
            )


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())

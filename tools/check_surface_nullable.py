"""Build a plain function with an installed Hug and exercise it on private KWin."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flutter"))
from native_smoke import controls, isolate, running, wait

APP = """from typing import Annotated, Literal
import hug


def proof(
    note: str | None,
    copies: Annotated[int, hug.Range(ge=1)] | None = 3,
    finish: Literal["none", "gloss"] | None = "gloss",
):
    return dict(note=note, copies=copies, finish=finish)


if __name__ == "__main__":
    from hug.surface.web import application
    import uvicorn

    routes = hug.Group()
    routes.post("/api/proof")(proof)
    uvicorn.run(
        application(routes, "site", host="127.0.0.1:8731"), host="127.0.0.1", port=8731
    )
"""
SETUP = """from hug.surface import save
import json, subprocess

doc = json.loads(
    subprocess.check_output(["hug", "inspect", "app.py:proof", "--surface"])
)
form = doc["root"]["children"][1]
assert all(f["nullable"] for f in form["fields"])
doc["appId"] = "org.hugtrial.proof"
doc["title"] = "Pressroom"
doc["tokens"] = {
    "paper": "#fcf9ed",
    "ink": "#17231c",
    "accent": "#126442",
    "gap": "24px",
}
form["action"] = "/api/proof"
form["button"] = "Review proof"
save(doc, "surface.json")
"""


def build(out, python):
    project = out / "proof"
    project.mkdir(parents=True)
    (project / "app.py").write_text(APP)
    subprocess.run([python, "-I", "-c", SETUP], check=True, cwd=project)
    subprocess.run(
        ["hug", "build", ".", "--platform", "web", "--output", "site"],
        check=True,
        cwd=project,
    )
    subprocess.run(
        [
            "hug",
            "build",
            ".",
            "--platform",
            "linux",
            "--output",
            out / "proof-linux",
            "--trusted-action",
            "http://127.0.0.1:8731/api/proof",
        ],
        check=True,
        cwd=project,
    )


def check(out, python, capture):
    root = out / "proof-linux"
    artifact = json.loads((root / "build.json").read_text())["artifact"]
    binary = root / artifact / "proof"
    capture.mkdir()

    def ready():
        try:
            with urlopen("http://127.0.0.1:8731/", timeout=1) as res:
                return res.status == 200
        except OSError:
            return False

    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        isolate(Path(d), stack, width=1320, height=1024)
        os.environ["TMPDIR"] = d
        ui = controls("org.hugtrial.proof")
        log = capture / "service.log"
        stream = stack.enter_context(log.open("w"))
        server = stack.enter_context(
            subprocess.Popen(
                [python, "-I", "app.py"],
                cwd=out / "proof",
                stdout=stream,
                stderr=stream,
            )
        )
        stack.callback(server.terminate)
        wait(lambda: server.poll() is None and ready(), "server unavailable")

        def snap(name):
            time.sleep(0.4)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", capture / f"{name}.png"],
                check=True,
                timeout=12,
            )

        with running(binary):

            def pick(name, which):
                ui.tap("button", name)
                wait(lambda: ui.find("panel", "Popup menu"), "menu")
                ui.tap("button", which)
                wait(lambda: ui.find("button", "Review proof"), "back to form")

            wait(lambda: ui.find("button", "Default: 3"), "numeric hint")
            snap("proof-start")
            ui.tap("button", "Review proof")
            wait(
                lambda: any("Required" in (n.get_name() or "") for n in ui.nodes()),
                "required choice",
            )
            pick("Note mode", "Enter value")
            ui.enter("Note", "Draft")
            pick("Note mode", "Send None")
            pick("Copies mode", "Enter value")
            ui.enter("Copies", "0")
            ui.tap("button", "Review proof")
            wait(lambda: ui.find("panel", "Outside limits."), "bounds")
            assert "POST /api/proof HTTP" not in log.read_text()
            snap("proof-limits")
            pick("Copies mode", "Send None")
            ui.tap("button", "Review proof")
            wait(
                lambda: ui.find("panel", '"copies":null,"finish":"gloss","note":null'),
                "null response",
            )
            snap("proof-after")
            pick("Note mode", "Enter value")
            pick("Copies mode", "Enter value")
            wait(
                lambda: ui.value("Note") == "Draft" and ui.value("Copies") == "0",
                "draft restored",
            )
            ui.enter("Copies", "2")
            pick("Finish mode", "Enter value")
            pick("Choose an option", "none")
            ui.tap("button", "Review proof")
            wait(
                lambda: ui.find("panel", '"copies":2,"finish":"none","note":"Draft"'),
                "literal response",
            )
            snap("proof-restored")
            assert log.read_text().count("POST /api/proof HTTP") == 2
            print(
                "Local validation, default, nulls, retained drafts and literal choice passed"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python", type=Path, help="Installed Hug interpreter")
    parser.add_argument("output", type=Path, help="Disposable project directory")
    parser.add_argument(
        "--capture",
        type=Path,
        help="Test an existing build and capture on a private display",
    )
    args = parser.parse_args()
    if args.capture:
        check(args.output.absolute(), args.python.absolute(), args.capture.absolute())
    else:
        build(args.output.absolute(), args.python.absolute())

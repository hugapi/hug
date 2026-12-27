"""Exercise installed Linux Flutter studio and app on an isolated Wayland desktop."""

import argparse
import os
import runpy
import tempfile
from contextlib import ExitStack
from pathlib import Path

# Keep working under system python -IB, outside the venv under test.
smoke = runpy.run_path(str(Path(__file__).with_name("native_smoke.py")))
running = smoke["running"]
wait = smoke["wait"]
controls = smoke["controls"]

SOURCE = """from pathlib import Path

Path("imported").touch()


def calculate_shipping(weight: float, international: bool = False):
    with Path("calls").open("a") as log:
        print(weight, international, file=log)
    return weight * (4.50 if international else 1.25)
"""


def check(hug):
    source = Path("file.py")
    source.write_text(SOURCE, encoding="utf-8")
    imported = Path("imported")
    calls = Path("calls")
    settings = Path("file.hug.toml")
    studio = controls("com.example.hug_studio_flutter")
    with running(hug, "design", "calculate_shipping"):
        studio.enter("Label for weight", "Parcel weight")
        studio.tap("button", "Review changes")
        wait(
            lambda: studio.find("button", "Save changes"), "Review studio label change"
        )
        if settings.exists():
            raise AssertionError("Studio wrote presentation settings before approval")
        studio.tap("button", "Save changes")
        wait(settings.exists, "Save presentation settings")
    wait(lambda: not list(studio.nodes()), "Close studio")
    if (
        imported.exists()
        or calls.exists()
        or source.read_text(encoding="utf-8") != SOURCE
    ):
        raise AssertionError("Studio imported, called or changed application code")

    app = controls("org.hugapi.hug_flutter")
    with running(hug, "ui", "calculate_shipping"):
        app.enter("Parcel weight", "10")
        if not imported.exists() or calls.exists():
            raise AssertionError("Expected an imported app with no calls before submit")
        app.tap("button", "Calculate Shipping")
        wait(
            lambda: any("12.5" in (node.get_name() or "") for node in app.nodes()),
            "Domestic shipping quote",
        )
    wait(lambda: not list(app.nodes()), "Close application")
    if calls.read_text(encoding="utf-8").splitlines() != ["10.0 False"]:
        raise AssertionError("Expected exactly one shipping call")
    print("Flutter studio saved an inert edit. Native app returned 12.5 in one call.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path, help="Installed venv hug executable")
    hug = parser.parse_args().hug.resolve(strict=True)
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="hug-pair-") as tmp,
        ExitStack() as stack,
    ):
        smoke["isolate"](Path(tmp), stack)
        os.environ["HUG_APP_RENDERER"] = "flutter"
        Path("project").mkdir()
        os.chdir("project")
        check(hug)

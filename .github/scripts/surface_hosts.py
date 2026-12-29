"""Exercise packaged Canvas on disposable GitHub-hosted runners only."""

import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

APP = "org.hugtrial.canvas"
BOARD = Path("hug/canvas/trip.json")
MARKER = b'[{"title":"Retained card","detail":"Host trial","x":22,"y":31}]'


def run(*args, cwd=None):
    subprocess.run(args, check=True, cwd=cwd, timeout=1200)


def verify_document(bundle, expected):
    assets = {
        p.resolve()
        for p in bundle.rglob("surface.json")
        if p.parent.name == "flutter_assets"
    }
    if len(assets) != 1 or json.loads(assets.pop().read_bytes()) != expected:
        raise RuntimeError(
            "The installed Flutter document differs from the requested build"
        )


def retained(file, first=False):
    if first:
        # Flutter must have reached its application storage initialization.
        # Never create the parent on its behalf or overwrite an existing record.
        with file.open("xb") as stream:
            stream.write(MARKER)
    if file.read_bytes() != MARKER:
        raise RuntimeError("The installed application changed the previous board")


def ready(locations, signal, index, timeout=90, *, process=None):
    """A stale process or file cannot satisfy a new launch."""
    expected = ("1:fixture", "2:retained", "1:retained")[index]
    deadline = time.monotonic() + timeout
    while True:
        if process is not None and (code := process.poll()) is not None:
            raise RuntimeError(f"Canvas exited during launch ({code})")
        for board in locations:
            path = board.with_name("ready-" + signal)
            if path.is_file() and path.read_bytes():
                if path.read_text() != expected:
                    raise RuntimeError("Wrong Canvas build or card rendered")
                return board
        if time.monotonic() >= deadline:
            raise RuntimeError("Canvas did not render the expected card")
        time.sleep(0.25)


def instrument(platform, source, root, version):
    from hug.surface import load, save
    from hug.surface.extensions import Extension

    shutil.copytree(
        Path(__file__).resolve().parents[2] / "examples/unique/canvas", source
    )
    document = source / "surface.json"
    model = load(document)
    probe = Extension("board-probe", ("flutter",), {"version": "int"}, "No signal")
    model["root"]["children"].append(probe.widget(version=version))
    save(model, document)
    code = Path(__file__).resolve().with_name("board_probe.dart")
    run(
        "hug",
        "build",
        source,
        "--platform",
        platform,
        "--output",
        root,
        "--build-number",
        str(version),
        "--trusted-widget",
        f"board-probe={code}",
    )


def desktop(platform, first, second):
    windows = platform == "windows"
    if windows:
        home = Path(os.environ["LOCALAPPDATA"])
        bundle = home / "Programs" / APP
        executable = bundle / "canvas.exe"
        locations = [home / BOARD]
    else:
        name = Path(json.loads((first / "build.json").read_bytes())["artifact"]).name
        if name.lower() != "canvas.app":
            raise RuntimeError("Unexpected application bundle")
        bundle = Path("/Applications") / name
        support = Path("Library/Application Support") / BOARD
        locations = [
            Path.home() / support,
            Path.home() / "Library/Containers" / APP / "Data" / support,
        ]
    if bundle.exists() or any(path.parent.exists() for path in locations):
        raise RuntimeError("Expected an unused Canvas installation and profile")

    board = None
    for index, root in enumerate([first, second, first, Path("trial").absolute()]):
        receipt = json.loads((root / "build.json").read_bytes())
        version = 2 if index == 1 else 1
        suffix = "exe" if windows else "pkg"
        installer = root / f"canvas-{version}.{suffix}"
        if (
            receipt["installer"] != installer.name
            or receipt["appId"] != APP
            or receipt["platform"] != platform
        ):
            raise RuntimeError("Unexpected installation receipt")
        if board is not None:
            retained(board)
        if windows:
            run(
                installer,
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                f"/DIR={bundle}",
            )
        else:
            run(
                "/usr/bin/sudo",
                "-n",
                "/usr/sbin/installer",
                "-pkg",
                installer,
                "-target",
                "/",
            )
            info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
            if info["CFBundleIdentifier"] != APP:
                raise RuntimeError("Unexpected installed bundle identifier")
            executable = bundle / "Contents/MacOS" / info["CFBundleExecutable"]
        verify_document(bundle, json.loads((root / "runner/surface.json").read_bytes()))
        if board is not None:
            retained(board)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "HUG_"))
        }
        signal = secrets.token_hex(16)
        if index < 3:
            env["HUG_CANVAS_TRIAL"] = signal
        env["PATH"] = ""
        with subprocess.Popen([executable], cwd=bundle, env=env) as process:
            try:
                if index == 3:
                    # The normal build has no probe. This is a survival check
                    # only, separate from the three instrumented launches.
                    try:
                        code = process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        retained(board)
                        print("Ordinary installer verified, process alive after 10s")
                        continue
                    raise RuntimeError(f"Ordinary Canvas exited during launch ({code})")
                current = ready(locations, signal, index, process=process)
                if board is not None and current != board:
                    raise RuntimeError("Canvas changed profile")
                board = current
                if process.poll() is not None:
                    raise RuntimeError(
                        f"Canvas exited during launch ({process.returncode})"
                    )
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=20)
        retained(board, first=index == 0)
        print(
            f"{platform} build {version} launched, packaged document and retained board verified"
        )


def sim(*args, env=None):
    return subprocess.check_output(
        ["xcrun", "simctl", *args],
        text=True,
        env=env,
        timeout=900 if args[0] == "bootstatus" else 300,
    ).strip()


@contextmanager
def simulator():
    devices = json.loads(sim("list", "devices", "available", "--json"))["devices"]
    models = [
        (runtime, d["deviceTypeIdentifier"])
        for runtime, devices_for_runtime in devices.items()
        if ".iOS-" in runtime
        for d in devices_for_runtime
        if "iPhone-" in d.get("deviceTypeIdentifier", "")
    ]
    if not models:
        raise RuntimeError("A provisioned iPhone simulator runtime is required")
    runtime, model = models[-1]
    device = sim("create", "Canvas CI", model, runtime)
    try:
        sim("bootstatus", device, "-b")
        yield device
    finally:
        try:
            sim("shutdown", device)
        finally:
            sim("delete", device)


def ios(first, second):
    # An unsigned device .app cannot run in the simulator. Preserve it.
    for version, root in enumerate([first, second], 1):
        runner = root / "runner"
        run(
            "flutter",
            "build",
            "ios",
            "--simulator",
            "--debug",
            "--no-pub",
            f"--build-number={version}",
            cwd=runner,
        )
    with simulator() as device:
        for index, root in enumerate([first, second, first]):
            (bundle,) = (root / "runner/build/ios/iphonesimulator").glob("*.app")
            sim("install", device, str(bundle))
            installed = Path(sim("get_app_container", device, APP, "app"))
            verify_document(
                installed, json.loads((root / "runner/surface.json").read_bytes())
            )
            # Simulator upgrades can relocate the data container.
            board = (
                Path(sim("get_app_container", device, APP, "data"))
                / "Library/Application Support"
                / BOARD
            )
            if index:
                retained(board)
            signal = secrets.token_hex(16)
            sim(
                "launch",
                device,
                APP,
                env={**os.environ, "SIMCTL_CHILD_HUG_CANVAS_TRIAL": signal},
            )
            try:
                ready([board], signal, index)
            except Exception:
                try:
                    sim("terminate", device, APP)
                except subprocess.SubprocessError:
                    pass
                raise
            sim("terminate", device, APP)
            retained(board, first=index == 0)
            print(f"Simulator installation {index + 1} launched and board verified")


def main(platform):
    expected = {"windows": "win32", "macos": "darwin", "ios": "darwin"}
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("HUG_HOSTED_RUNNER") != "github-hosted"
        or sys.platform != expected[platform]
    ):
        raise RuntimeError(
            "This installation trial requires a disposable hosted runner"
        )
    first, second = Path("first-install").absolute(), Path("upgrade").absolute()
    instrument(platform, Path("canvas-first"), first, 1)
    instrument(platform, Path("canvas-update"), second, 2)
    if platform == "ios":
        ios(first, second)
    else:
        desktop(platform, first, second)


if __name__ == "__main__":
    main(sys.argv[1])

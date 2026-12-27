"""Rehearse two trusted pairs in a fresh disposable Linux beta home.

For a Flutter update with the pinned SDK, supply two trial directories
containing verified.json, dist/ and renderer/. The Studio wheel directory can
be shared when its exact archive is pinned by both receipts.

python3.12 -IB tools/beta/rehearse.py --flutter CURRENT CANDIDATE \
    --studio-wheels STUDIO --aws-sdk SDK --check-samples

Legacy preview rehearsal:

python3.12 -IB tools/beta/rehearse.py target/trial-6258079f \
    target/paired28-{reviewed,selection}/extracted/wheelhouse \
    target/paired25/with-qt/qt-wheels
"""

import argparse
import json
import os
import runpy
import select
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

STAGE = Path(__file__).with_name("stage.py").resolve()
PROBE = """
import subprocess
import sys
from pathlib import Path
import hug, hug_studio
import json
import os
from importlib.metadata import version
modules = [hug, hug_studio]
receipt = json.loads((Path(sys.prefix) / 'pair.json').read_bytes())
if 'aws_sdk' in receipt:
    import hug_flutter
    modules.append(hug_flutter)
    assert os.environ['HUG_APP_RENDERER'] == 'flutter'
    for wheel in receipt['aws_sdk']:
        package, expected, *_ = wheel.split('-')
        assert version(package) == expected, package
for _ in sys.stdin:
    assert all(Path(m.__file__).is_relative_to(sys.prefix) for m in modules)
    quote = subprocess.check_output(["hug", "run", "calculate_shipping", "10"], text=True, timeout=5)
    assert quote.strip() == "12.5"
    print(sys.prefix, flush=True)
"""


def terminal_output(start, env, commands):
    # Keep Bash and Readline on the terminal but separate the banner and
    # command results from prompts, keystrokes and completion echoes.
    terminal, slave = os.openpty()
    try:
        with subprocess.Popen(
            [start],
            cwd=start.parent.parent,
            env=dict(env, TERM="dumb"),
            start_new_session=True,
            stdin=slave,
            stderr=slave,
            stdout=subprocess.PIPE,
            text=True,
        ) as shell:
            try:
                os.write(terminal, commands + b"exit\n")
                output, _ = shell.communicate(timeout=15)
            finally:
                if shell.poll() is None:
                    shell.kill()
    finally:
        os.close(terminal)
        os.close(slave)
    if shell.returncode:
        raise RuntimeError(f"Could not run the scratch shell: {output}")
    return output.splitlines()


def check_shell(start, env, version, slot):
    lines = terminal_output(
        start, env, b"pwd\ncommand -v hug\nhug run calc\t10 --inter\t\n"
    )
    expected = [str(start.parent / "projects/shipping"), str(slot / "bin/hug"), "45.0"]
    if version not in lines or lines[-3:] != expected:
        raise RuntimeError(f"Unexpected interactive launch for {version}: {lines}")


def sentinel(home):
    """Model the independent editor wrapper using disposable files only."""
    editor = home / "quickpython-sentinel"
    blank = home / "projects/flutter-first/blank"
    blank.mkdir(parents=True)
    (editor / "bin").mkdir(parents=True)
    files = {
        blank / "draft.py": b"# Keep this file.\n",
        editor / "bin/qp": b'#!/bin/sh\n[ "$1" = --version ] && echo editor-sentinel\n',
        editor / "shell.bash": b"""source "$HUG_BETA_HOME/shell.bash"
export PATH="$HUG_BETA_HOME/quickpython-sentinel/bin:$PATH"
cd "$HUG_BETA_HOME/projects/flutter-first/blank" || exit 1
[[ $(command -v qp) == "$HUG_BETA_HOME/quickpython-sentinel/bin/qp" ]] || exit 1
qp --version
""",
        home / "start-quickpython": b"""#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec ./start python -IB -c 'import os
os.environ["INPUTRC"]="/dev/null"
os.execv("/bin/bash", ["bash","--noprofile","--rcfile",os.environ["HUG_BETA_HOME"]+"/quickpython-sentinel/shell.bash","-i"])'
""",
    }
    for path, data in files.items():
        with path.open("xb") as stream:
            stream.write(data)
    (editor / "bin/qp").chmod(0o700)
    (home / "start-quickpython").chmod(0o700)
    return files


def check_editor(home, env, slot, files):
    if any(
        path.is_symlink() or path.read_bytes() != data for path, data in files.items()
    ):
        raise RuntimeError("The editor wrapper or independent draft changed.")
    lines = terminal_output(
        home / "start-quickpython",
        env,
        b"pwd\ncommand -v hug\ncommand -v qp\ncommand -v hug-try\n",
    )
    if lines[-5:] != [
        "editor-sentinel",
        str(home / "projects/flutter-first/blank"),
        str(slot / "bin/hug"),
        str(home / "quickpython-sentinel/bin/qp"),
        "hug-try",
    ]:
        raise RuntimeError(f"Editor shell or pinned hug command changed: {lines}")


def flutter_trial(trial, studio, wheels):
    """Assemble links to one verified triple. stage.py verifies the bytes."""
    launcher = runpy.run_path(str(STAGE.with_name("launcher.py")))
    report = trial.resolve() / "verified.json"
    receipt = launcher["read"](report)
    launcher["validate"](receipt)
    if not launcher["packaged_flutter"](receipt):
        raise ValueError("Expected a three-wheel Flutter trial.")
    roots = {
        "hug": trial / "dist",
        "hug_flutter": trial / "renderer",
        "hug_studio": studio,
    }
    wheels.mkdir()
    for name in receipt["previews"]["wheels"]:
        path = roots[name.partition("-")[0]] / name
        (wheels / name).symlink_to(path.resolve(strict=True))
    archive = launcher["sample_archive"](receipt)
    if archive:
        name, _ = archive
        source = trial / "dist" / name
        if source.exists():
            (wheels / name).symlink_to(source.resolve(strict=True))
    return report


def rehearse(
    folder,
    reports,
    reviewed,
    selection,
    qt=None,
    *,
    sdk=None,
    check_samples=False,
    chromium=None,
):
    home = folder / "private beta"
    start = home / "start"
    active = home / "active.json"
    project = home / "projects/shipping/file.py"
    env = {"HOME": str(folder), "PATH": os.defpath, "LANG": "C.UTF-8"}

    use_flutter = sdk is not None
    env["TMPDIR"] = str(folder)

    def run(*args, refusal=None):
        result = subprocess.run(
            args,
            cwd=folder,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if refusal is None:
            passed = result.returncode == 0
        else:
            passed = result.returncode == 1 and refusal in result.stderr
        if not passed:
            raise RuntimeError(
                f"{args} returned {result.returncode}\n{result.stdout}{result.stderr}"
            )
        return result.stdout

    def stage(name, wheels, *flags):
        if use_flutter:
            report = reports[name]
            extras = ["--aws-sdk", sdk]
        else:
            report = reports / f"{name}.json"
            extras = [qt]
        run(sys.executable, "-IB", STAGE, *flags, home, report, wheels, *extras)
        ids = json.loads(report.read_bytes())["declared_commits"]
        return ids["core"], ids["studio"]

    def installed(pair):
        version = run(start, "status").splitlines()[0].removeprefix("Active ")
        core, studio = pair
        if (
            f"({core[:8]}) + hug studio " not in version
            or f"({studio[:8]})" not in version
        ):
            raise RuntimeError("Status did not identify both active revisions.")
        slot = home / "versions" / json.loads(active.read_bytes())["current"]
        report = json.loads((slot / "pair.json").read_bytes())
        ids = report["declared_commits"]
        if (ids["core"], ids["studio"]) != pair:
            raise RuntimeError("Unexpected core or Studio revision in the active slot.")
        actual = run(start, "python", "-c", "import sys; print(sys.prefix)").strip()
        if actual != str(slot):
            raise RuntimeError("New Python process did not use the active slot.")
        check_shell(start, env, version, slot)
        if use_flutter:
            check_editor(home, env, slot, editor)
            if not report.get("aws_sdk"):
                raise RuntimeError("The staged slot lost its pinned SDK.")
        return slot

    first = stage("candidate", reviewed, "--init")
    editor = sentinel(home) if use_flutter else {}
    run(start, "update")
    original = installed(first)
    run(start, "rollback", refusal="No previous working pair")
    edited = project.read_bytes() + b"\n# Keep this local change.\n"
    project.write_bytes(edited)

    with ExitStack() as sessions:
        live = {}

        def hold(slot):
            child = sessions.enter_context(
                subprocess.Popen(
                    [start, "python", "-IB", "-c", PROBE],
                    cwd=project.parent,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
            )
            sessions.callback(child.kill)
            live[slot] = child

        def unchanged():
            if project.read_bytes() != edited:
                raise RuntimeError("Local changes were lost.")
            for slot, child in live.items():
                print("probe", file=child.stdin, flush=True)
                ready, _, _ = select.select([child.stdout], [], [], 10)
                if not ready or child.stdout.readline().strip() != str(slot):
                    raise RuntimeError(
                        "An existing process lost its original installation."
                    )

        hold(original)
        unchanged()
        second = stage("selection", selection)
        if first == second or installed(first) != original:
            raise RuntimeError("Expected a different pair staged without activation.")
        run(start, "update")
        candidate = installed(second)
        if candidate == original:
            raise RuntimeError("Update reused a live environment.")
        hold(candidate)
        unchanged()
        if check_samples:
            for kind, filenames in (
                ("records", {"file.py"}),
                ("team", {"app.py"}),
                ("schedule", {"file.py", "hug.layout.toml"}),
            ):
                lines = terminal_output(
                    home / "start-quickpython",
                    env,
                    f"hug-try {kind} || exit 1\npwd\n".encode(),
                )
                sample = Path(lines[-1])
                if (
                    sample.parent != home / "projects"
                    or {p.name for p in sample.iterdir()} != filenames
                ):
                    raise RuntimeError(f"Unexpected {kind} sample contents.")
            print(
                "Verified hug-try records, schedule and team from the stand-in editor shell."
            )
            if chromium:
                runpy.run_path(str(STAGE.with_name("live_samples.py")))["check"](
                    home, env, candidate, chromium
                )
        state = active.read_bytes()
        slots = set((home / "versions").iterdir())
        run(start, "update")
        if state != active.read_bytes() or slots != set((home / "versions").iterdir()):
            raise RuntimeError(
                "Repeated update changed an already current installation."
            )
        run(start, "rollback")
        if installed(first) != original:
            raise RuntimeError("Rollback lost the original slot.")
        unchanged()

        # Agree within the staged report but disagree with the actual wheels.
        staged = home / "next.json"
        bad = json.loads(staged.read_bytes())
        bad["candidate"]["protocol"] = bad["previews"]["protocol"] = (
            "3.0.0-alpha.2+protocol.999"
        )
        staged.write_text(json.dumps(bad))
        state = active.read_bytes()
        run(start, "update", refusal="Unexpected Hug or Studio build")
        if (
            state != active.read_bytes()
            or installed(first) != original
            or slots != set((home / "versions").iterdir())
        ):
            raise RuntimeError("A failed install changed the live pair.")
        unchanged()
        if use_flutter:
            run(start, "rollback")
            if installed(second) != candidate:
                raise RuntimeError("Failed update lost the candidate rollback slot.")
            unchanged()
        for child in live.values():
            child.stdin.close()
            if child.wait(timeout=10):
                raise RuntimeError("A pinned process exited unsuccessfully.")
    pairs = [first, second, first] + ([second] if use_flutter else [])
    sequence = " -> ".join(f"{core[:8]}/{studio[:8]}" for core, studio in pairs)
    if use_flutter:
        print(
            "Verified Flutter, pinned SDK, stand-in QuickPython shell and recovery after refusal."
        )
    print(
        f"Passed {sequence}, no-op and protocol refusal with "
        "interactive shipping completion, two live processes and an edited project."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Rehearse a private beta switch without touching the active home."
    )
    parser.add_argument("legacy", nargs="*", type=Path, metavar="PATH")
    parser.add_argument(
        "--flutter", nargs=2, type=Path, metavar=("CURRENT", "CANDIDATE")
    )
    parser.add_argument("--studio-wheels", type=Path)
    parser.add_argument("--previous-studio-wheels", type=Path)
    parser.add_argument("--aws-sdk", type=Path)
    parser.add_argument("--check-samples", action="store_true")
    parser.add_argument(
        "--chromium",
        type=Path,
        help="Exercise schedule and team in a local Chromium executable",
    )
    args = parser.parse_args()
    if args.chromium and not args.check_samples:
        parser.error("--chromium requires --check-samples")
    if args.flutter:
        if args.legacy or not args.aws_sdk or not args.studio_wheels:
            parser.error(
                "Use --flutter CURRENT CANDIDATE with --studio-wheels and --aws-sdk."
            )
    elif (
        len(args.legacy) != 4
        or args.studio_wheels
        or args.previous_studio_wheels
        or args.aws_sdk
        or args.check_samples
    ):
        parser.error("Expected REPORTS REVIEWED SELECTION QT or --flutter.")
    target = STAGE.parents[2] / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="beta-rehearsal-") as scratch:
        root = Path(scratch).resolve()
        if args.flutter:
            first, second = args.flutter
            reviewed, selection = root / "current", root / "candidate"
            reports = {
                "candidate": flutter_trial(
                    first, args.previous_studio_wheels or args.studio_wheels, reviewed
                ),
                "selection": flutter_trial(second, args.studio_wheels, selection),
            }
            rehearse(
                root,
                reports,
                reviewed,
                selection,
                sdk=args.aws_sdk.resolve(),
                check_samples=args.check_samples,
                chromium=args.chromium.resolve(strict=True) if args.chromium else None,
            )
        else:
            rehearse(root, *(arg.resolve() for arg in args.legacy))

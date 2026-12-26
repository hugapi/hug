"""Rehearse two trusted pairs in a fresh disposable Linux beta home.

python3.12 -IB tools/beta/rehearse.py target/trial-6258079f \
    target/paired28-{reviewed,selection}/extracted/wheelhouse \
    target/paired25/with-qt/qt-wheels
"""

import argparse
import json
import os
import select
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).with_name("stage.py").resolve()
PROBE = """
import subprocess
import sys
from pathlib import Path
import hug, hug_studio
for _ in sys.stdin:
    assert all(Path(m.__file__).is_relative_to(sys.prefix) for m in (hug, hug_studio))
    quote = subprocess.check_output(["hug", "run", "calculate_shipping", "10"], text=True, timeout=5)
    assert quote.strip() == "12.5"
    print(sys.prefix, flush=True)
"""


def rehearse(folder, reports, reviewed, selection, qt):
    home = folder / "private beta"
    start = home / "start"
    active = home / "active.json"
    project = home / "projects/shipping/file.py"
    env = {"HOME": str(folder), "PATH": os.defpath, "LANG": "C.UTF-8"}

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
        report = reports / f"{name}.json"
        run(sys.executable, "-IB", STAGE, *flags, home, report, wheels, qt)
        return json.loads(report.read_bytes())["declared_commits"]["studio"][:8]

    def installed(revision):
        if revision not in run(start, "status").splitlines()[0]:
            raise RuntimeError("Status did not identify the active Studio revision.")
        slot = home / "versions" / json.loads(active.read_bytes())["current"]
        actual = run(start, "python", "-c", "import sys; print(sys.prefix)").strip()
        if actual != str(slot):
            raise RuntimeError("New Python process did not use the active slot.")
        return slot

    first = stage("candidate", reviewed, "--init")
    run(start, "update")
    original = installed(first)
    run(start, "rollback", refusal="No previous working pair")
    edited = project.read_bytes() + b"\n# Keep this local change.\n"
    project.write_bytes(edited)

    with subprocess.Popen(
        [start, "python", "-c", PROBE],
        cwd=project.parent,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:

        def unchanged():
            if project.read_bytes() != edited:
                raise RuntimeError("Local changes were lost.")
            print("probe", file=child.stdin, flush=True)
            ready, _, _ = select.select([child.stdout], [], [], 10)
            if not ready or child.stdout.readline().strip() != str(original):
                raise RuntimeError(
                    "An existing process lost its original installation."
                )

        try:
            unchanged()
            second = stage("selection", selection)
            if first == second or installed(first) != original:
                raise RuntimeError(
                    "Expected a different pair staged without activation."
                )
            run(start, "update")
            if installed(second) == original:
                raise RuntimeError("Update reused a live environment.")
            unchanged()
            state = active.read_bytes()
            slots = set((home / "versions").iterdir())
            run(start, "update")
            if state != active.read_bytes() or slots != set(
                (home / "versions").iterdir()
            ):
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
            if state != active.read_bytes() or installed(first) != original:
                raise RuntimeError("A failed install changed the live pair.")
            unchanged()
            child.stdin.close()
            if child.wait(timeout=10):
                raise RuntimeError("The old process exited unsuccessfully.")
        finally:
            if child.poll() is None:
                child.kill()
    print(
        f"Passed {first} -> {second} -> {first}, no-op and protocol refusal with a live process and edited project."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Rehearse a private beta switch without touching the active home."
    )
    for name in ("reports", "reviewed", "selection", "qt"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        rehearse(
            Path(scratch).resolve(), **{k: v.resolve() for k, v in vars(args).items()}
        )

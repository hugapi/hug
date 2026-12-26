"""Launch one fresh installed Qt editor and sample active and idle memory on Linux."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter
from importlib.metadata import distribution
from pathlib import Path
from time import perf_counter_ns

DRIVER = Path(__file__).resolve()
sys.path.insert(0, str(DRIVER.parent))
import pss
from startup import DESIGNER, EXAMPLES, HUG, NAME, fingerprint
from test_runtime import protocol_args, source_argument


def emit(**row):
    print(json.dumps(row), flush=True)


def wheel_hash(package):
    metadata = distribution(package).read_text("direct_url.json")
    return (
        json.loads(metadata or "{}")
        .get("archive_info", {})
        .get("hashes", {})
        .get("sha256")
    )


def observer(pid, executable, parent):
    proc = pss.PROC / str(pid)
    token = pss.identity(proc)
    if token[0] != parent or not (proc / "exe").samefile(executable):
        raise ValueError("Unexpected editor process")

    def sample():
        result = pss.memory(proc)
        # Close the directory iterator before counting our own open FDs.
        fds = list((proc / "fd").iterdir())
        result["descriptors"] = sum(entry.is_symlink() for entry in fds)
        if pss.identity(proc) != token:
            raise ValueError("Editor process changed")
        return result

    return sample


def run_worker(config):
    # Import Qt only in this process. A second Qt interpreter would share
    # resident library pages with the editor and affect its PSS.
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit
    from qt_studio import check_canvas, environment, selected, wait_for

    from hug_studio import desktop
    from hug_studio.__main__ import main as launch

    root = Path.cwd()
    names = [
        "weight",
        *(f"extra_{i:04}" for i in range(config["fields"] - 2)),
        "international",
    ]
    step = round(config["interval"] * 1e9)
    ops = Counter()
    started = config["started"]
    finished = None

    class Trial(desktop.Studio):
        cycle = 0
        phase = "launch"

        def request(self, op, payload, callback):
            ops[op] += 1
            super().request(op, payload, callback)

        def show(self):
            super().show()
            self.steps = self.exercise()
            self.tick = QTimer(self)
            self.tick.setSingleShot(True)
            self.tick.setTimerType(Qt.TimerType.PreciseTimer)
            self.tick.timeout.connect(self.advance)
            self.tick.start(0)

        def advance(self):
            try:
                self.tick.start(next(self.steps))
            except StopIteration:
                QApplication.quit()
            except Exception as exc:  # noqa: BLE001 - report failed Qt callbacks to the parent
                emit(error=type(exc).__name__, phase=self.phase, cycle=self.cycle)
                QApplication.exit(1)

        def wait_ready(self, text="Weight"):
            wait_for(
                lambda: (
                    self.draft and not self.loading and selected(self, "weight", text)
                )
            )

        def exercise(self):
            nonlocal finished
            self.wait_ready()
            launch_ns = perf_counter_ns() - started
            if QApplication.platformName() != "offscreen":
                raise ValueError("Expected offscreen platform")
            self.phase = "setup"
            ui = observer(os.getpid(), sys.executable, os.getppid())
            rust = observer(self.session._child.pid, DESIGNER, os.getpid())
            info = environment()
            info["window"] = [self.width(), self.height()]
            info["sha256"][DRIVER.name] = hashlib.sha256(
                DRIVER.read_bytes()
            ).hexdigest()
            info["sha256"]["pss.py"] = hashlib.sha256(
                Path(pss.__file__).read_bytes()
            ).hexdigest()
            emit(environment=info, launch_ns=launch_ns)

            def snapshot(phase):
                self.phase = phase
                self.wait_ready()
                check_canvas(self, names)
                n = 0 if config["idle_only"] else self.cycle
                if (
                    self.conflict
                    or self.draft.dirty
                    or self.draft.can_undo
                    or self.draft.can_redo
                    or ops["project"] != 1
                    or ops["open"] != n + 1
                    or ops["preview"] != n * 4
                    or ops.keys() - {"project", "open", "preview", "status"}
                    or fingerprint(root) != config["tree_sha256"]
                    or [w for w in QApplication.topLevelWidgets() if w.isVisible()]
                    != [self]
                ):
                    raise ValueError("Unexpected state or project change")
                return {
                    "qt": ui(),
                    "rust": rust(),
                    "widgets": len(QApplication.allWidgets()),
                    "operations": dict(ops),
                }

            # Yield to the real event loop after setup and each edit batch.
            yield 0
            emit(start=snapshot("baseline"))
            origin = perf_counter_ns()
            for i in range(1, config["cycles"] + 1):
                self.cycle = i
                times = {}
                if not config["idle_only"]:
                    self.phase = "edit"
                    label = f"Weight (kg) {i}"
                    box = self.inspector.widget().findChild(QLineEdit, "prop-label")
                    before = perf_counter_ns()
                    box.setFocus()
                    box.selectAll()
                    QTest.keyClicks(box, label)
                    self.wait_ready(label)
                    times["edit"] = perf_counter_ns() - before
                    del box
                    for name, action, text in [
                        ("undo", self.undo_action, "Weight"),
                        ("redo", self.redo_action, label),
                        ("restore", self.undo_action, "Weight"),
                        ("reload", self.reload_action, "Weight"),
                    ]:
                        self.phase = name
                        if not action.isEnabled() or (
                            name == "reload" and self.draft.dirty
                        ):
                            raise ValueError("Action unavailable")
                        before = perf_counter_ns()
                        action.trigger()
                        self.wait_ready(text)
                        times[name] = perf_counter_ns() - before
                yield 0
                active = snapshot("active")
                delay = origin + i * step - perf_counter_ns()
                yield max(0, math.ceil(delay / 1e6))
                idle = snapshot("idle")
                emit(
                    cycle=i,
                    elapsed_ns=perf_counter_ns() - origin,
                    actions_ns=times,
                    idle_budget_ns=delay,
                    active=active,
                    idle=idle,
                )
            self.phase = "close"
            self.watch.stop()
            self.wait_ready()
            if not self.close():
                raise RuntimeError("Window did not close")
            finished = self.session

    desktop.Studio = Trial
    sys.argv = [
        "hug_studio",
        "--source",
        source_argument(root / "file.py"),
        "--function",
        NAME,
        "--hug",
        str(HUG),
        "--hug-protocol",
        config["protocol"],
        "--native",
    ]
    try:
        launch()
    except SystemExit as status:
        if status.code:
            raise
    if finished is None or not finished._clean_exit:
        emit(error="IncompleteShutdown", phase="close")
        raise SystemExit(1)


def trial(args, root):
    # Same two endpoints as qt_studio.py. No Qt imports in the supervisor.
    middle = "".join(f"extra_{i:04}: str, " for i in range(args.fields - 2))
    shipping = (EXAMPLES / "shipping/file.py").read_bytes()
    script = shipping.replace(b"international:", middle.encode() + b"international:")
    (root / "file.py").write_bytes(
        script
        + b'\nfrom pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
    )
    config = vars(args) | {
        "protocol": protocol_args()[1],
        "tree_sha256": fingerprint(root),
    }
    emit(
        workload=config,
        wheels={n: wheel_hash(n) for n in ("hug", "hug-studio")},
        load_start=os.getloadavg(),
    )
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", HUG_PYTHON=sys.executable)
    for display in ("DISPLAY", "WAYLAND_DISPLAY"):
        env.pop(display, None)
    cmd = [sys.executable, "-IB", str(DRIVER), "--worker"]
    start = perf_counter_ns()
    job = subprocess.run(
        cmd,
        cwd=root,
        env=env,
        text=True,
        input=json.dumps(config | {"started": start}),
        check=False,
        timeout=90 + args.cycles * (args.interval + 30),
    )
    if job.returncode or fingerprint(root) != config["tree_sha256"]:
        emit(complete=False, returncode=job.returncode)
        return 1
    emit(complete=True, total_ns=perf_counter_ns() - start, load_end=os.getloadavg())
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fields", type=int, default=200)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument(
        "--interval", type=float, default=2, help="Seconds per cycle, including edits"
    )
    parser.add_argument(
        "--idle-only", action="store_true", help="Leave the editor open without editing"
    )
    args = parser.parse_args()
    if (
        not sys.platform.startswith("linux")
        or args.fields < 2
        or args.cycles < 0
        or not 0 <= args.interval <= 3600
    ):
        parser.error(
            "Use Linux, at least two fields, nonnegative cycles and an interval from 0 to 3600 seconds."
        )
    with tempfile.TemporaryDirectory(prefix="Qt retention ") as folder:
        try:
            return trial(args, Path(folder))
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            emit(error=type(exc).__name__, complete=False)
            return 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        run_worker(json.load(sys.stdin))
    else:
        sys.exit(main())

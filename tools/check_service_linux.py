"""Exercise signed local-service builds on isolated Linux with no host Python."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_surface_linux import sign_trials, without_python
from native_smoke import controls, isolate, running, wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=["ledger", "pulse"])
    parser.add_argument("paths", nargs=3, type=Path, metavar="DIRECTORY")
    args = parser.parse_args()
    name = args.name
    first, second, evidence = (p.absolute() for p in args.paths)
    evidence.mkdir()
    sign_trials(name, first, second, evidence, "flutter")
    for path in first, second:
        service = json.loads((path / "build.json").read_text())["service"]
        assert service["runtime"] == "python"
        assert service["GET"] == (["/api/sample"] if name == "pulse" else [])
        assert service["POST"] == (["/api/record"] if name == "ledger" else [])
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        root = Path(d)
        isolate(root, stack, width=1320, height=930)
        os.environ["TMPDIR"] = d
        prefix = without_python(d, verify=True)
        public = root / "trial-public.pem"
        shutil.copyfile(evidence / public.name, public)
        updater = root / "update.sh"
        shutil.copy(first / f"{name}-update.sh", updater)
        install = root / "My apps"
        feed = root / "feed"
        identifier = f"org.hugtrial.{name}"
        state = root / ".local/share/hug/services" / identifier / "1"
        ui = controls(identifier)

        def visible(text):
            return any(text in (node.get_name() or "") for node in ui.nodes())

        def see(text):
            wait(lambda: visible(text), text)

        def picture(title):
            time.sleep(0.3)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", evidence / (title + ".png")],
                check=True,
                timeout=12,
            )

        def submit(amount):
            ui.enter("Amount (USD)", amount)
            ui.tap("button", "Record entry")

        def ledger(stage, restore):
            see("On this device")
            if stage == "install":
                ui.enter("Description", "Clay")
                submit("1000000.01")
                see("Outside limits.")
                assert not state.exists()
                submit("0")
                see("Entry rejected")
                assert ui.value("Description") == "Clay"
                picture("rejected")
                submit("-1.25")
            elif stage == "upgrade":
                see("Clay")
                see("$1,178.75")
                ui.enter("Description", "Ink")
                submit("2.50")
                see("Outcome unknown")
                picture("unavailable")
                # Leave the instrumented handler in place long enough to catch
                # an automatic replay before allowing explicit recovery.
                time.sleep(2.2)
                assert (state / "receipts").read_text() == "I"
                restore()
                assert ui.value("Description") == "Ink" and visible("$1,178.75")
                ui.tap("button", "I checked the outcome")
                wait(lambda: not visible("I checked the outcome"), "Enable submit")
                ui.tap("button", "Record entry")
            if stage in ("install", "upgrade"):
                see("Saved on this device")
                wait(lambda: ui.value("Description") == "", "Reset fields")
            see("$1,178.75" if stage == "install" else "$1,181.25")
            see("Clay")
            if stage != "install":
                see("Ink")
                assert (state / "receipts").read_text() == "I"

        def pulse(stage, restore):
            if stage == "upgrade":
                see("Reconnecting")
                picture("unavailable")
                restore()
            see("3 / 60 samples")
            see("Live")
            if stage == "install":
                ui.tap("button", "Pause")
                see("Paused")
                time.sleep(2.2)
                assert visible("3 / 60 samples")
                picture("paused")
                ui.tap("button", "Resume")
                see("4 / 60 samples")

        def interrupted_startup():
            app = install / "current/hug-service/app.py"
            original = app.read_bytes()
            try:
                app.write_text("""import os
with open("starts", "a") as f:
    f.write("I")
os._exit(1)
""")
                with running(*prefix, install / "current" / name):
                    see("Reopen the app.")
                    time.sleep(2.3)
                    assert not visible("Try again")
                    assert (state / "starts").read_text() == "I"
                    picture("interrupted")
            finally:
                app.write_bytes(original)
            wait(lambda: not list(ui.nodes()), "Close failed startup")

        for stage, n, path in [
            ("install", 1, first),
            ("upgrade", 2, second),
            ("rollback", 1, None),
            ("resume", 2, None),
        ]:
            if path:
                feed.mkdir()
                archive = f"{name}-{n}.tar.gz"
                shutil.copyfile(path / archive, feed / archive)
                shutil.copyfile(
                    evidence / (archive + ".sig"), feed / (archive + ".sig")
                )
            subprocess.run(
                [
                    *prefix,
                    updater,
                    install,
                    public,
                    *(("apply", feed) if path else ("switch", str(n))),
                ],
                check=True,
                timeout=60,
            )
            if path:
                shutil.rmtree(feed)
            assert os.readlink(install / "current") == str(n)
            if stage == "rollback" and name == "pulse":
                interrupted_startup()
            binary = install / str(n) / "hug-service/app.py"
            if name == "pulse":
                # Python starts, then closes the pipe before a reply.
                binary = install / str(n) / "hug-service/worker.py"
            hidden = binary.with_name("offline")

            def restore(hidden=hidden, binary=binary):
                if hidden.exists():
                    hidden.rename(binary)

            if stage == "upgrade":
                binary.rename(hidden)
                if name == "ledger":
                    # Inject a crash after a durable effect into this private
                    # installation only. Restore the signed source before retry.
                    source = hidden.read_text()
                    line = '    return {"label":'
                    assert source.count(line) == 1
                    binary.write_text(
                        source.replace(
                            line,
                            """    import os
    with open("receipts", "a") as record_file:
        record_file.write("I")
        record_file.flush()
        os.fsync(record_file.fileno())
    os._exit(1)
"""
                            + line,
                        )
                    )
            try:
                with running(*prefix, install / "current" / name):
                    try:
                        (ledger if name == "ledger" else pulse)(stage, restore)
                        picture(stage)
                        assert state.stat().st_mode & 0o777 == 0o700
                    except Exception:
                        print([n.get_name() for n in ui.nodes()])
                        picture("failed")
                        raise
            finally:
                restore()
            wait(lambda: not list(ui.nodes()), "Close app")
            print(name, stage, n, "passed", flush=True)


if __name__ == "__main__":
    main()

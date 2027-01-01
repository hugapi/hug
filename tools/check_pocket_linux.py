"""Check trusted Pocket archives on an empty Linux profile and virtual display."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_surface_linux import isolate, running, without_python
from native_smoke import controls, wait


def check():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="Previous Pocket archive")
    parser.add_argument("current", type=Path, help="Newer Pocket archive")
    parser.add_argument("pictures", type=Path)
    parser.add_argument("--previous-build", type=int, default=5)
    parser.add_argument(
        "--verify-key",
        type=Path,
        help="Pinned public key for .sig files beside both archives",
    )
    parser.add_argument(
        "--updater",
        type=Path,
        help="Exercise a trusted Pocket updater with a local signed feed and offline switches",
    )
    parser.add_argument("--current-build", type=int, default=6)
    parser.add_argument("--without-python", action="store_true")
    args = parser.parse_args()
    archives = [p.resolve(strict=True) for p in (args.previous, args.current)]
    if not 0 < args.previous_build < args.current_build:
        parser.error("Choose increasing positive build numbers")
    key = args.verify_key.resolve(strict=True) if args.verify_key else None
    updater = args.updater.resolve(strict=True) if args.updater else None
    if updater and not key:
        parser.error("The updater requires --verify-key")
    verifier = (
        Path(__file__).resolve().parents[1]
        / "python/_hug_dev/surface/verify-install.sh"
    )
    pictures = args.pictures.absolute()
    pictures.mkdir()
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        scratch = Path(d)
        isolate(scratch, stack, width=1240, height=900)
        os.environ["TMPDIR"] = d
        prefix = (
            without_python(d, verify=key is not None) if args.without_python else []
        )
        if key:
            shutil.copyfile(key, scratch / "public.pem")
            shutil.copyfile(verifier, scratch / "verify-install.sh")
        feed = scratch / "Offline releases"
        if updater:
            shutil.copyfile(updater, scratch / "pocket-update.sh")
            feed.mkdir()
        root = scratch / "Installed Pocket"
        path = scratch / ".local/share/hug/pocket/notes.json"
        ui = controls("org.hugtrial.pocket")

        def visible(label):
            return any(label in (n.get_name() or "") for n in ui.nodes())

        def snap(name):
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", pictures / f"{name}.png"],
                check=True,
                timeout=15,
            )

        def install(version):
            archive = archives[int(version != args.previous_build)]
            if updater:
                cmd = [*prefix, "sh", "pocket-update.sh", root, "public.pem"]
                if (root / ".updates" / str(version)).exists():
                    # Rollback and forward recovery must work with no feed.
                    if feed.exists():
                        shutil.rmtree(feed)
                    subprocess.run([*cmd, "switch", str(version)], check=True)
                else:
                    target = feed / f"pocket-{version}.tar.gz"
                    shutil.copyfile(archive, target)
                    shutil.copyfile(str(archive) + ".sig", str(target) + ".sig")
                    before = (root / "current").resolve()
                    report = subprocess.check_output([*cmd, "check", feed], text=True)
                    assert report.endswith(f" verified={version}\n")
                    assert (root / "current").resolve() == before
                    subprocess.run([*cmd, "apply", feed], check=True)
                assert os.readlink(root / "current") == str(version)
                return
            if key:
                shutil.copyfile(archive, scratch / "input.tar.gz")
                shutil.copyfile(
                    archive.with_name(archive.name + ".sig"), scratch / "input.sig"
                )
                subprocess.run(
                    [
                        *prefix,
                        "sh",
                        "verify-install.sh",
                        "org.hugtrial.pocket",
                        str(version),
                        "input.tar.gz",
                        "input.sig",
                        "public.pem",
                        root,
                    ],
                    check=True,
                )
                assert os.readlink(root / "current") == str(version)
                return
            folder = scratch / f"v{version}"
            if not folder.exists():
                folder.mkdir()
                subprocess.run(
                    ["tar", "-xzf", archive, "-C", folder],
                    check=True,
                )
                action = ["install"]
            else:
                action = ["switch", str(version)]
            subprocess.run([*prefix, folder / "install.sh", root, *action], check=True)
            assert os.readlink(root / "current") == str(version)

        def launch():
            wait(lambda: not list(ui.nodes()), "Close previous Pocket")
            return running(*prefix, root / "current/pocket")

        def persisted(text):
            return path.exists() and json.loads(path.read_bytes())[0]["body"] == text

        install(args.previous_build)
        with launch():
            ui.tap("button", "New note")
            ui.enter("Title", "Orchard")
            ui.enter("Note", "**Apricot**")
            wait(lambda: persisted("**Apricot**"), "Old save")
            snap("previous")
        install(args.current_build)
        with launch():
            wait(lambda: ui.value("Note") == "**Apricot**", "Upgrade lost note")
            ui.enter("Note", "**Apricot** and _plum_")
            wait(lambda: persisted("**Apricot** and _plum_"), "New save")
            assert path.stat().st_mode & 0o077 == 0
            # The "Reading list" chip also matches a substring search.
            read = next(
                n
                for n in ui.nodes()
                if n.get_role_name() == "button" and n.get_name() == "Read"
            )
            assert any(
                read.get_action_name(i) == "Tap" and read.do_action(i)
                for i in range(read.get_n_actions())
            )
            wait(lambda: visible("Write"), "Read mode")
            snap("upgrade")

        retained = path.read_bytes()
        install(args.previous_build)
        with launch():
            wait(
                lambda: ui.value("Note") == "**Apricot** and _plum_",
                "Rollback lost edits",
            )
            assert path.read_bytes() == retained
            snap("rollback")

        install(args.current_build)
        with launch():
            wait(lambda: ui.value("Note") == "**Apricot** and _plum_", "Switch forward")
            other = json.loads(retained)
            other[0]["body"] = "Other window"
            path.write_text(json.dumps(other))
            ui.enter("Note", "My unsaved draft")
            wait(lambda: visible("Changed in another window"), "Overwrote a newer copy")
            assert persisted("Other window")
            ui.tap("button", "View unsaved copy")
            wait(lambda: visible("Unsaved copy"), "Missing draft")
            snap("conflict")

        path.write_bytes(b'[{"title":"truncated"')
        with launch():
            wait(lambda: visible("Cannot open local data"), "Missing recovery")
            assert path.read_bytes() == b'[{"title":"truncated"'
            snap("damaged")
            path.write_bytes(retained)
            ui.tap("button", "Retry opening")
            wait(
                lambda: ui.value("Note") == "**Apricot** and _plum_", "Recovery failed"
            )
            assert path.read_bytes() == retained
        print(
            "Pocket installed, upgraded, rolled back, protected stale edits and recovered a restored backup."
        )


if __name__ == "__main__":
    check()

"""Check trusted Pocket archives on an empty Linux profile and virtual display."""

import argparse
import json
import os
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
    parser.add_argument("previous", type=Path, help="Pocket 5 archive")
    parser.add_argument("current", type=Path, help="Newer Pocket archive")
    parser.add_argument("pictures", type=Path)
    parser.add_argument("--current-build", type=int, default=6)
    parser.add_argument("--without-python", action="store_true")
    args = parser.parse_args()
    archives = [p.resolve(strict=True) for p in (args.previous, args.current)]
    pictures = args.pictures.absolute()
    pictures.mkdir()
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        scratch = Path(d)
        isolate(scratch, stack, width=1240, height=900)
        os.environ["TMPDIR"] = d
        prefix = without_python(d) if args.without_python else []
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
            folder = scratch / f"v{version}"
            if not folder.exists():
                folder.mkdir()
                subprocess.run(
                    ["tar", "-xzf", archives[int(version != 5)], "-C", folder],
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

        install(5)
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
        install(5)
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

"""Exercise two trusted Linux archives in a private compositor and empty HOME."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flutter"))
from native_smoke import isolate, running


def without_python(d, *, verify=False):
    """Isolate the installer and app on a merged-usr Fedora host."""
    cmds = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--ro-bind",
        "/usr",
        "/usr",
        "--tmpfs",
        "/usr/bin",
        "--tmpfs",
        "/usr/local",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/lib",
        "/lib",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--bind",
        d,
        d,
        "--chdir",
        d,
    ]
    for directory in (
        "/etc/fonts",
        "/etc/ld.so.cache",
        "/etc/passwd",
        "/etc/group",
        "/etc/machine-id",
    ):
        cmds += ["--ro-bind", directory, directory]
    for name in [
        "sh",
        "dirname",
        "mkdir",
        "flock",
        "mktemp",
        "diff",
        "cp",
        "mv",
        "ln",
        "rm",
        "cmp",
        *(
            ["openssl", "tar", "gzip", "sha256sum", "readlink", "sync"]
            if verify
            else []
        ),
    ]:
        cmds += ["--ro-bind", "/usr/bin/" + name, "/usr/bin/" + name]
    for folder in Path("/usr").glob("lib*/python3.*"):
        if folder.is_dir():
            cmds += ["--tmpfs", str(folder)]
    subprocess.run(
        [
            *cmds,
            "sh",
            "-ec",
            "if command -v python || command -v python3; then exit 1; fi",
        ],
        check=True,
    )
    return cmds


def sign_trials(name, first, second, evidence, runtime):
    public = evidence / "trial-public.pem"
    # The private key stays outside the directory bound into the guest.
    with tempfile.TemporaryDirectory() as signer:
        private = Path(signer) / "key.pem"

        def sign(*args):
            subprocess.run(["openssl", *args], check=True)

        sign(
            "genpkey",
            "-algorithm",
            "EC",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-out",
            private,
        )
        sign("pkey", "-in", private, "-pubout", "-out", public)
        for number, path in enumerate((first, second), 1):
            receipt = json.loads((path / "build.json").read_text())
            assert receipt["runtime"] == runtime and receipt["build"] == number
            assert receipt["appId"] == f"org.hugtrial.{name}"
            archive = path / f"{name}-{number}.tar.gz"
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            assert digest == receipt["installerSha256"]
            release = path / receipt["signingInput"]
            assert (
                release.read_text()
                == f"hug.linux/1\norg.hugtrial.{name}\n{number}\n{digest}\n"
            )
            signature = evidence / (archive.name + ".sig")
            sign("dgst", "-sha256", "-sign", private, "-out", signature, release)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archives", nargs=2, type=Path)
    parser.add_argument(
        "--without-python",
        action="store_true",
        help="restrict executable paths using bubblewrap",
    )
    parser.add_argument(
        "--screenshots", type=Path, help="capture only private KWin with spectacle"
    )
    args = parser.parse_args()
    pictures = args.screenshots.absolute() if args.screenshots else None
    if pictures:
        pictures.mkdir(parents=True)
    archives = [p.resolve(strict=True) for p in args.archives]
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        scratch = Path(d)
        isolate(scratch, stack)
        os.environ["TMPDIR"] = d
        os.environ["WAYLAND_DEBUG"] = "client"
        prefix = without_python(d) if args.without_python else []
        root = scratch / "Installed Canvas"
        data = scratch / ".local/share/hug/canvas/trip.json"
        fixture = '[{"title":"Retained","detail":"Trial","x":5,"y":10}]'
        for number in [1, 2, 1]:
            folder = scratch / f"v{number}"
            if not folder.exists():
                folder.mkdir()
                subprocess.run(
                    ["tar", "-xzf", archives[number - 1], "-C", folder], check=True
                )
                action = ["install"]
            else:
                action = ["switch", "1"]
            subprocess.run([*prefix, folder / "install.sh", root, *action], check=True)
            assert os.readlink(root / "current") == str(number)
            with running(*prefix, root / "current/canvas") as child:
                time.sleep(3)
                assert child.poll() is None
                assert data.parent.is_dir()
                if not prefix:
                    mapped = Path(f"/proc/{child.pid}/maps").read_text()
                    assert (
                        "libflutter_linux_gtk" in mapped and "libpython" not in mapped
                    )
                if pictures:
                    dest = pictures / f"canvas-{number}-{action[0]}.png"
                    subprocess.run(
                        ["spectacle", "-b", "-n", "-f", "-o", dest],
                        check=True,
                        timeout=15,
                    )
                    assert dest.stat().st_size > 0
            if not data.exists() and number == 1 and action == ["install"]:
                data.write_text(fixture)
            assert data.read_text() == fixture
            print("Passed", number, action)


if __name__ == "__main__":
    main()

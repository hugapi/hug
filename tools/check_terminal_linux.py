"""Check installed Dispatch and Orbit without exposing a host Python command."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pexpect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_surface_linux import without_python


def rehearse(name, first, second, evidence):
    evidence.mkdir()
    with tempfile.TemporaryDirectory(prefix="terminal trial ") as folder:
        root = Path(folder)
        prefix = root / "My tools"
        env = {
            "PATH": "/usr/bin",
            "TERM": "xterm-256color",
            "HOME": folder,
            "TMPDIR": folder,
            "XDG_DATA_HOME": str(root / "User data"),
            "LC_ALL": "C.UTF-8",
        }
        confined = without_python(folder, verify=True)
        public = root / "trial-public.pem"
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
            shutil.copyfile(public, evidence / public.name)
            feed = root / "feed"
            feed.mkdir()
            for number, path in enumerate((first, second), 1):
                receipt = json.loads((path / "build.json").read_text())
                assert receipt["runtime"] == "python" and receipt["build"] == number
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
        updater = root / "update.sh"
        shutil.copy(first / f"{name}-update.sh", updater)
        executable = prefix / "current" / name

        def run(*args, check=True):
            return subprocess.run(
                [*confined, *args],
                env=env,
                timeout=60,
                check=check,
                text=True,
                capture_output=True,
            )

        def switch(number, path=None):
            if path:
                archive = f"{name}-{number}.tar.gz"
                shutil.copyfile(path / archive, feed / archive)
                shutil.copyfile(
                    evidence / (archive + ".sig"), feed / (archive + ".sig")
                )
            result = run(
                updater,
                prefix,
                public,
                *(("apply", feed) if path else ("switch", str(number))),
                check=False,
            )
            assert result.returncode == 0, result.stderr
            assert os.readlink(prefix / "current") == str(number)

        def queue(*args):
            result = run(executable, "queue", *args, check=False)
            assert result.returncode == 0, result.stderr
            with (evidence / "dispatch.log").open("a") as log:
                log.write(result.stdout + result.stderr)
            return json.loads(result.stdout), result.stderr

        def orbit(number, change=False):
            session = pexpect.spawn(
                confined[0],
                list(map(str, [*confined[1:], executable])),
                env=env,
                timeout=12,
            )
            with (evidence / f"orbit-{number}.pty").open("wb") as log:
                session.logfile = log
                session.expect("1/3 complete" if change else "2/3 complete")
                session.send(b"j q" if change else b"q")
                session.expect(pexpect.EOF)
            session.close()
            assert session.exitstatus == 0

        switch(1, first)
        if name == "dispatch":
            assert queue("list")[0] == ["P-76", "P-82"]
            assert (
                run(executable, "queue", "pack", "--limit", "0", check=False).returncode
                != 0
            )
            packed, err = queue("pack", "--limit", "1")
            assert packed == ["P-76"] and "[1/1] P-76" in err
        else:
            orbit(1, True)
        switch(2, second)
        if name == "dispatch":
            assert queue("list")[0] == ["P-82"]
            config = (
                root / "User data/hug/terminal/org.hugtrial.dispatch/1/dispatch.toml"
            )
            config.write_text('hub = "BOS"\n')
        else:
            orbit(2)
        shutil.rmtree(feed)
        switch(1)
        if name == "dispatch":
            assert queue("list")[0] == ["B-11"]
        else:
            orbit("rollback")
        switch(2)
        if name == "dispatch":
            assert queue("list")[0] == ["B-11"]
        else:
            orbit("resume")
        data = root / f"User data/hug/terminal/org.hugtrial.{name}/1"
        assert not data.stat().st_mode & 0o077
        assert all(not f.stat().st_mode & 0o077 for f in data.iterdir())
        print(name, "passed private install, upgrade, offline rollback and resume")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", choices=("dispatch", "orbit"))
    for item in ("first", "second", "evidence"):
        parser.add_argument(item, type=Path)
    args = parser.parse_args()
    rehearse(args.app, args.first, args.second, args.evidence)

"""Linux packaging and verified updates with a disposable signing identity."""

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from hug.surface import distribution

ASSETS = Path(distribution.__file__).parent


class LinuxBundle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        (self.bundle / ".surface").write_text("org.example.demo\n1\n")
        self.script = self.root / "install.sh"
        self.exe = self.bundle / "demo"
        self.exe.write_text("#!/bin/sh\nexit 0\n")
        self.exe.chmod(0o700)
        self.prefix = self.root / "private install"

    def pack(self, number, path):
        script = (ASSETS / "install.sh").read_text()
        self.script.write_text(
            script.replace("BUILD_NUMBER", str(number)).replace("APP_NAME", "demo")
        )
        self.script.chmod(0o755)
        return distribution._linux_archive(
            self.bundle, self.script, path, "org.example.demo", number
        )


class ReleaseTests(LinuxBundle):
    def test_archive_metadata_and_signing_input(self):
        path = self.root / "one.tar.gz"
        release, digest = self.pack(1, path)
        self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(
            release.read_bytes(),
            f"hug.linux/1\norg.example.demo\n1\n{digest}\n".encode(),
        )
        with tarfile.open(path) as archive:
            for item in archive:
                self.assertEqual((item.uid, item.gid, item.mtime), (0, 0, 0))
            self.assertTrue(archive.getmember("bundle/demo").mode & 0o100)
        os.utime(self.exe, (100, 100))
        self.exe.chmod(0o755)
        other = self.root / "second.tar.gz"
        self.pack(1, other)
        self.assertEqual(path.read_bytes(), other.read_bytes())

    @unittest.skipUnless(
        sys.platform == "linux" and shutil.which("openssl") and shutil.which("flock"),
        "Linux, OpenSSL and flock required",
    )
    def test_verified_install_upgrade_and_explicit_rollback(self):
        def run(*args):
            return subprocess.run(args, check=True, capture_output=True, cwd=self.root)

        run(
            "openssl",
            "genpkey",
            "-algorithm",
            "EC",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-out",
            "temp.key",
        )
        run("openssl", "pkey", "-in", "temp.key", "-pubout", "-out", "pub.pem")

        def verify(version, path, sig, app="org.example.demo"):
            run(
                "sh",
                ASSETS / "verify-install.sh",
                app,
                str(version),
                path,
                sig,
                "pub.pem",
                self.prefix,
            )

        signed = []
        for version in (1, 2):
            self.exe.write_text(f"#!/bin/sh\necho {version}\n")
            archive = self.root / f"trial {version}.tar.gz"
            release, _ = self.pack(version, archive)
            signature = self.root / f"{version}.sig"
            run(
                "openssl",
                "dgst",
                "-sha256",
                "-sign",
                "temp.key",
                "-out",
                signature,
                release,
            )
            signed.append((version, archive, signature))
            verify(*signed[-1])
            self.assertEqual(
                run(self.prefix / "current/demo").stdout, f"{version}\n".encode()
            )

        self.assertRaises(
            subprocess.CalledProcessError, verify, *signed[0], app="org.example.other"
        )
        self.assertRaises(subprocess.CalledProcessError, verify, 2, *signed[0][1:])
        self.assertRaises(
            subprocess.CalledProcessError, verify, 1, signed[0][1], signed[1][2]
        )
        bad = self.root / "altered.tar.gz"
        bad.write_bytes(signed[0][1].read_bytes() + b"changed")
        self.assertRaises(subprocess.CalledProcessError, verify, 1, bad, signed[0][2])
        self.assertEqual((self.prefix / "current").readlink(), Path("2"))
        verify(*signed[0])
        self.assertEqual(run(self.prefix / "current/demo").stdout, b"1\n")


@unittest.skipUnless(
    sys.platform == "linux" and shutil.which("openssl") and shutil.which("flock"),
    "Linux, OpenSSL and flock required",
)
class UpdateTests(LinuxBundle):
    def setUp(self):
        super().setUp()
        self.feed = self.root / "Release feed"
        self.feed.mkdir()
        self.updater = distribution._linux_updater(
            self.root, {"name": "demo", "appId": "org.example.demo"}, 9
        )
        self.key = self.root / "private.key"
        self.public = self.root / "public.pem"
        self.openssl(
            "genpkey",
            "-algorithm",
            "EC",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-out",
            self.key,
        )
        self.openssl("pkey", "-in", self.key, "-pubout", "-out", self.public)

    def openssl(self, *args):
        subprocess.run(
            ["openssl", *args], check=True, cwd=self.root, capture_output=True
        )

    def publish(self, number, flavor=""):
        self.exe.write_text(f"#!/bin/sh\necho {number}{flavor}\n")
        archive = self.feed / f"demo-{number}.tar.gz"
        record, _ = self.pack(number, archive)
        self.openssl(
            "dgst", "-sha256", "-sign", self.key, "-out", str(archive) + ".sig", record
        )
        return archive

    def update(self, action="apply", source=None, *, error=None, public=None):
        current = self.prefix / "current"
        before = current.resolve()
        result = subprocess.run(
            [
                "sh",
                self.updater,
                self.prefix,
                public or self.public,
                action,
                str(source or self.feed),
            ],
            check=False,
            text=True,
            cwd=self.root,
            capture_output=True,
            timeout=10,
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        if error or action == "check":
            self.assertEqual(current.resolve(), before)
        self.assertFalse(list(self.prefix.glob(".hug-update-stage.*")))
        return result.stdout

    def active(self, version):
        path = self.prefix / "current"
        self.assertEqual(path.readlink(), Path(str(version)))
        self.assertEqual(
            subprocess.check_output([path / "demo"], text=True), f"{version}\n"
        )

    def test_check_upgrade_hold_and_offline_recovery(self):
        self.publish(9)
        self.assertEqual(
            self.update("check"), "org.example.demo current=0 held=no verified=9\n"
        )
        self.assertFalse((self.prefix / ".updates").exists())
        self.update()
        self.active(9)
        self.publish(10)
        self.assertEqual(
            self.update("check"), "org.example.demo current=9 held=no verified=10\n"
        )
        self.update()
        self.update()
        self.active(10)
        self.update("switch", 9)
        self.update(error="held")
        self.active(9)
        shutil.rmtree(self.feed)
        self.update("switch", 10)
        self.active(10)
        self.update("switch", 8, error="not cached")

    def test_floor_stale_and_unverified_releases(self):
        self.publish(8)
        self.update(error="Stale")
        self.publish(9)
        self.update()
        current = self.publish(11)
        original = current.read_bytes()
        current.write_bytes(original + b"changed")
        for action in ("check", "apply"):
            self.update(action, error="verification failed")
        current.write_bytes(original)
        self.update()
        self.active(11)
        current.unlink()
        self.update(error="Stale")
        alternate = self.root / "alternate.pem"
        alternate.write_bytes(b"unrelated")
        self.update(public=alternate, error="Publisher key changed")
        self.publish(12)
        (self.feed / "demo-12.tar.gz.sig").unlink()
        self.update(error="No signature")
        self.active(11)

    def test_data_version_build_reuse_and_changed_files(self):
        first = self.publish(9)
        self.update()
        first.unlink()
        self.publish(9, "different")
        self.update(error="already used")
        (self.bundle / ".surface").write_text("org.example.demo\n2\n")
        self.publish(10)
        self.update(error="data version")
        (self.bundle / ".surface").write_text("org.example.demo\n1\n")
        self.publish(11)
        self.update()
        (self.prefix / "9/demo").write_text("changed")
        self.update("switch", 9, error="differs")
        (self.prefix / ".updates/9/archive").write_text("damaged")
        self.update("switch", 9, error="verification failed")
        self.active(11)

    def test_contention_and_interruption_before_switch(self):
        import fcntl

        self.publish(9)
        self.update()
        self.publish(10)
        with (self.prefix / ".update-lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.update(error="busy")
        self.active(9)
        # Simulate a crash after publishing the signed cache but before
        # committing the new binary directory or changing current.
        cache = self.prefix / ".updates/10"
        cache.mkdir()
        shutil.copyfile(self.feed / "demo-10.tar.gz", cache / "archive")
        shutil.copyfile(self.feed / "demo-10.tar.gz.sig", cache / "signature")
        self.update()
        self.active(10)

    def test_adopt_previous_verified_install_before_advancing(self):
        old = self.publish(8)
        subprocess.run(
            [
                "sh",
                ASSETS / "verify-install.sh",
                "org.example.demo",
                "8",
                old,
                str(old) + ".sig",
                self.public,
                self.prefix,
            ],
            check=True,
            capture_output=True,
        )
        self.publish(9)
        other = self.root / "outside"
        old.rename(other)
        self.update(error="Provide signed build 8")
        self.active(8)
        other.rename(old)
        self.update()
        self.active(9)
        shutil.rmtree(self.feed)
        self.update("switch", 8)
        self.active(8)

    def test_explicit_hold_includes_newer_releases(self):
        self.publish(9)
        self.update()
        self.publish(10)
        self.update()
        self.update("switch", 9)
        self.publish(11)
        self.assertIn("held=yes verified=11", self.update("check"))
        self.update(error="held")
        self.active(9)
        self.update("switch", 11)
        self.active(11)

    def test_restore_missing_build_and_repair_invalid_cache(self):
        self.publish(9)
        self.update()
        self.publish(10)
        self.update()
        shutil.rmtree(self.prefix / "10")
        self.update("switch", 9)
        self.active(9)
        self.update("switch", 10)
        self.active(10)
        cached = self.prefix / ".updates/10"
        for path in ("archive", "signature"):
            (cached / path).write_bytes(b"")
        self.update("switch", 10, error="verification failed")
        self.update()
        shutil.rmtree(self.feed)
        self.update("switch", 9)
        self.update("switch", 10)
        self.active(10)

    def test_interrupted_first_install_and_build_publish_retry(self):
        self.publish(9)
        self.update()
        (self.prefix / "current").unlink()
        shutil.rmtree(self.prefix / "9")
        (self.prefix / ".hug-update-stage.01234567").mkdir()
        self.update()
        self.active(9)
        (self.prefix / "current").unlink()
        self.update()
        self.active(9)
        (self.prefix / "9/.surface").write_text("org.other.demo\n1\n")
        self.update("switch", 9, error="Incompatible application")

    def test_wrong_signing_identity_and_invalid_release_name(self):
        self.publish(9)
        other = self.root / "wrong"
        other.mkdir()
        self.updater = distribution._linux_updater(
            other, {"appId": "org.other.demo", "name": "demo"}, 9
        )
        self.update(error="verification failed")
        (self.feed / "demo-notes.tar.gz").touch()
        self.update(error="Invalid release filename")
        self.assertFalse((self.prefix / ".updates").exists())

    def test_process_death_before_atomic_activation(self):
        self.publish(9)
        self.update()
        self.publish(10)
        self.interrupt_activation("apply", self.feed)
        self.update()
        self.active(10)

    def test_interrupted_legacy_resume_keeps_previous_hold(self):
        for number in (9, 10, 11):
            self.publish(number)
            self.update()
        self.update("switch", 9)
        for path in ("identity", "hold"):
            (self.prefix / ".updates" / path).unlink()
        self.interrupt_activation("switch", "11")
        self.update(error="held")
        self.active(9)
        self.interrupt_activation("switch", "10")
        cache = self.prefix / ".updates"
        # Earlier launchers must reject this transitional identity.
        identity = b"org.example.demo\n1\n"
        self.assertEqual((cache / "identity").read_bytes(), identity + b"switching\n")
        self.assertIn("held=yes", self.update("check"))
        self.update(error="held")
        self.active(9)
        self.update("switch", 10)
        self.update(error="held")
        self.active(10)
        self.assertEqual((cache / "hold").read_bytes(), b"10\n")
        self.assertEqual((cache / "identity").read_bytes(), identity)
        self.interrupt_activation("switch", "9", active=10)
        shutil.rmtree(self.prefix / "10")
        self.update("switch", 10)
        self.active(10)
        self.update("switch", 11)
        self.active(11)

    def test_recover_missing_bundle_with_earlier_switch_marker(self):
        for number in (9, 10, 11):
            self.publish(number)
            self.update()
        self.update("switch", 10)
        cache = self.prefix / ".updates"
        # The earlier two-rename protocol moved identity aside before
        # replacing the hold, then stopped before changing current.
        (cache / "identity").rename(cache / "switch-identity")
        (cache / "hold").write_bytes(b"9\n")
        shutil.rmtree(self.prefix / "10")
        marker = cache / "switch-identity"
        original = marker.read_bytes()
        marker.write_bytes(b"org.other.demo\n1\n")
        self.update("switch", 10, error="Incompatible application")
        marker.write_bytes(original)
        self.assertIn("held=yes", self.update("check"))
        self.update("switch", 10)
        self.active(10)
        self.assertFalse(marker.exists())
        self.assertEqual((cache / "identity").read_bytes(), original)
        self.update(error="held")

    def interrupt_activation(self, action, target, active=9):
        import selectors
        import signal

        # Pause just this subprocess's mv before the launcher rename. The
        # updater must leave a working launcher even without an EXIT trap.
        commands = self.root / "commands"
        commands.mkdir(exist_ok=True)
        wrapper = commands / "mv"
        wrapper.write_text(
            """#!/bin/sh
if [ "$1" = -Tf ] && [ "$4" = "$CURRENT_LINK" ]; then
  printf 'before switch\\n'
  read -r answer
  exit 9
fi
exec "$REAL_MV" "$@"
"""
        )
        wrapper.chmod(0o700)
        with (
            subprocess.Popen(
                ["sh", self.updater, self.prefix, self.public, action, target],
                cwd=self.root,
                env={
                    **os.environ,
                    "CURRENT_LINK": str(self.prefix / "current"),
                    "REAL_MV": shutil.which("mv"),
                    "PATH": f"{commands}:{os.environ['PATH']}",
                },
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as process,
            selectors.DefaultSelector() as events,
        ):
            try:
                events.register(process.stdout, selectors.EVENT_READ)
                self.assertTrue(events.select(timeout=20))
                self.assertEqual(process.stdout.readline(), b"before switch\n")
                self.active(active)
                self.assertTrue((self.prefix / "10/demo").exists())
            finally:
                process.kill()
                process.communicate(timeout=5)
            self.assertEqual(process.returncode, -signal.SIGKILL)
        self.active(active)
        self.assertTrue(list(self.prefix.glob(".hug-update-stage.*")))

    def test_held_cache_repair_and_missing_active_bundle(self):
        self.publish(9)
        self.update()
        self.publish(10)
        self.update()
        self.update("switch", 9)
        cached = self.prefix / ".updates/10/archive"
        cached.write_bytes(b"broken")
        self.update("switch", 10, error="verification failed")
        self.update(error="Cached verified build 10")
        self.active(9)
        self.update("switch", 10)
        self.active(10)
        cached.write_bytes(b"broken")
        shutil.rmtree(self.prefix / "10")
        self.update()
        self.active(10)

    def test_adopt_legacy_rollback_and_unmarked_cache(self):
        for number in (8, 9):
            archive = self.publish(number)
            subprocess.run(
                [
                    "sh",
                    ASSETS / "verify-install.sh",
                    "org.example.demo",
                    str(number),
                    archive,
                    str(archive) + ".sig",
                    self.public,
                    self.prefix,
                ],
                check=True,
                capture_output=True,
            )
        subprocess.run(
            ["sh", self.script, self.prefix, "switch", "8"],
            check=True,
            capture_output=True,
        )
        self.update(error="held")
        self.active(8)
        cache = self.prefix / ".updates"
        (cache / "identity").unlink()
        (cache / "hold").unlink()
        self.update(error="held")
        self.active(8)
        self.update("switch", 9)
        self.active(9)
        self.update("switch", 8)
        self.active(8)

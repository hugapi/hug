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


class ReleaseTests(unittest.TestCase):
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

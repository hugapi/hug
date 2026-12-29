"""Rehearse signing a Hug unsigned APK using only a disposable identity."""

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path


def rehearse(directory, tools):
    receipt = json.loads((directory / "build.json").read_text())
    artifact = "runner/build/app/outputs/flutter-apk/app-release.apk"
    if (
        receipt.get("platform") != "android"
        or receipt.get("signing") != "unsigned"
        or receipt.get("artifact") != artifact
    ):
        raise ValueError("Supply a hug build Android directory created with --unsigned")
    apk = (directory / artifact).resolve(strict=True)
    if not apk.is_relative_to(directory.resolve()):
        raise ValueError("Keep the APK inside the build directory")
    sdk = tools.resolve()
    with tempfile.TemporaryDirectory() as scratch:
        home = Path(scratch)
        env = {
            **os.environ,
            "HOME": scratch,
            "JAVA_TOOL_OPTIONS": f'-Duser.home="{home}" -Djava.io.tmpdir="{home}"',
            "HUG_TRIAL_PASSWORD": secrets.token_hex(24),
        }

        def run(tool, *args, check=True):
            return subprocess.run(
                ["keytool" if tool == "keytool" else str(sdk / tool), *args],
                env=env,
                cwd=home,
                text=True,
                capture_output=True,
                check=check,
                timeout=120,
            )

        package = run("aapt", "dump", "badging", apk).stdout.splitlines()[0]
        if not package.startswith(
            f"package: name='{receipt['appId']}' versionCode='{receipt['build']}' "
        ):
            raise ValueError("APK identity or version differs from the receipt")
        prior = run("apksigner", "verify", apk, check=False)
        if not prior.returncode or "Missing META-INF/MANIFEST.MF" not in (
            prior.stdout + prior.stderr
        ):
            raise ValueError("Expected an unsigned input without a JAR manifest")
        run("zipalign", "-P", "16", "4", apk, "aligned.apk")
        run(
            "keytool",
            "-genkeypair",
            "-alias",
            "trial",
            "-keystore",
            "trial.p12",
            "-storetype",
            "PKCS12",
            "-storepass:env",
            "HUG_TRIAL_PASSWORD",
            "-dname",
            "CN=Hug disposable rehearsal",
            "-keyalg",
            "RSA",
            "-validity",
            "1",
        )
        run(
            "apksigner",
            "sign",
            "--ks",
            "trial.p12",
            "--ks-pass",
            "env:HUG_TRIAL_PASSWORD",
            "--out",
            "trial.apk",
            "aligned.apk",
        )
        run("zipalign", "-c", "-P", "16", "4", "trial.apk")
        report = run(
            "apksigner", "verify", "--verbose", "--print-certs", "trial.apk"
        ).stdout
        for scheme in ("v2", "v3"):
            if not re.search(
                rf"^Verified using {scheme} scheme .*: true$", report, re.MULTILINE
            ):
                raise ValueError(f"Missing verified {scheme} signature")
        return {
            "appId": receipt["appId"],
            "build": receipt["build"],
            "inputSha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
            "signatureSchemes": ["v2", "v3"],
            "identity": "disposable",
            "installed": False,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("build_tools", type=Path)
    args = parser.parse_args()
    print(json.dumps(rehearse(args.directory, args.build_tools), indent=2))

"""Compare downloaded CI receipts in a checkout, without any wheels."""

import json
import runpy
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools/check_matrix.py"
SHA = "abcd" * 10
JOBS = {
    "ubuntu-24.04-3.12": "linux_x86_64",
    "ubuntu-latest-3.11": "linux_x86_64",
    "ubuntu-latest-3.14": "linux_x86_64",
    "windows-latest-3.12": "win_amd64",
    "macos-latest-3.12": "macosx_11_0_arm64",
    "macos-15-intel-3.12": "macosx_10_15_x86_64",
}


@unittest.skipUnless(DRIVER.is_file(), "Checkout-only platform matrix verifier")
class PlatformMatrix(unittest.TestCase):
    def setUp(self):
        self.compare = runpy.run_path(str(DRIVER))["compare"]
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (ROOT / "pyproject.toml").open("rb") as stream:
            version = tomllib.load(stream)["project"]["version"]
        self.paths = {}
        for index, (job, platform) in enumerate(JOBS.items()):
            path = self.folder / f"receipt-{SHA}-{job}" / "receipt.json"
            path.parent.mkdir()
            self.paths[job] = path
            # Archives and binaries may legitimately differ across builders.
            receipt = {
                "wheel": {
                    "name": f"hug_dev-{version}-cp311-abi3-{platform}.whl",
                    "sha256": str(index) * 64,
                },
                "sdist": {
                    "name": f"hug_dev-{version}.tar.gz",
                    "sha256": f"{index + 6:x}" * 64,
                },
                "manual": {"files": 78, "sha256": "c" * 64},
                "protocol": "3.0.0-alpha.3+protocol.28",
            }
            path.write_text(json.dumps(receipt))
        self.windows = self.paths["windows-latest-3.12"]

    def test_complete_six_job_matrix_with_distinct_artifact_hashes(self):
        self.assertEqual(self.compare(self.folder, SHA), self.paths)

    def test_missing_job_or_receipt(self):
        self.windows.unlink()
        with self.assertRaises((OSError, ValueError)):
            self.compare(self.folder, SHA)
        self.windows.parent.rmdir()
        with self.assertRaises(ValueError):
            self.compare(self.folder, SHA)

    def test_mixed_revisions_and_short_names(self):
        with self.assertRaises(ValueError):
            self.compare(self.folder, SHA[:8])
        folder = self.windows.parent
        folder.rename(folder.with_name(folder.name.replace(SHA, "f" * 40)))
        with self.assertRaises(ValueError):
            self.compare(self.folder, SHA)

    def test_malformed_receipt_and_hash(self):
        receipt = json.loads(self.windows.read_bytes())
        receipt["wheel"]["sha256"] = "invalid"
        for data in ("{", "{}", json.dumps(receipt)):
            self.windows.write_text(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.compare(self.folder, SHA)

    def test_one_platform_disagrees_on_protocol_or_manual(self):
        original = json.loads(self.windows.read_bytes())
        for field, value in (
            ("protocol", "3.0.0-alpha.2+protocol.27"),
            ("manual", original["manual"] | {"sha256": "d" * 64}),
            ("manual", original["manual"] | {"files": 77}),
        ):
            self.windows.write_text(json.dumps(original | {field: value}))
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "windows-latest"),
            ):
                self.compare(self.folder, SHA)

    def test_consensus_does_not_excuse_malformed_manual(self):
        for path in self.paths.values():
            receipt = json.loads(path.read_bytes())
            receipt["manual"]["files"] = True
            path.write_text(json.dumps(receipt))
        with self.assertRaises(ValueError):
            self.compare(self.folder, SHA)

    def test_wheel_for_wrong_host_architecture_or_abi(self):
        for job, old, new in (
            ("windows-latest-3.12", "win_amd64", "linux_x86_64"),
            ("macos-latest-3.12", "arm64", "x86_64"),
            ("ubuntu-latest-3.14", "cp311-abi3", "cp314-cp314"),
        ):
            path = self.paths[job]
            original = path.read_text()
            path.write_text(original.replace(old, new))
            with self.subTest(job=job), self.assertRaisesRegex(ValueError, job):
                self.compare(self.folder, SHA)
            path.write_text(original)

    def test_all_receipts_from_an_older_release(self):
        for path in self.paths.values():
            receipt = json.loads(path.read_bytes())
            receipt["sdist"]["name"] = "hug-2.6.1.tar.gz"
            receipt["wheel"]["name"] = (
                "hug-2.6.1-cp311-" + receipt["wheel"]["name"].split("-cp311-")[1]
            )
            path.write_text(json.dumps(receipt))
        with self.assertRaises(ValueError):
            self.compare(self.folder, SHA)

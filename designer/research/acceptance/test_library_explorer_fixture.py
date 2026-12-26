"""Exercise both copies of the disposable explorer fixture without a network."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from library_explorer_fixture import build, snapshot


class ExplorerFixture(unittest.TestCase):
    def setUp(self):
        self.base = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Parcels "))
        )
        self.fixture = build(self.base)
        self.original = snapshot(self.fixture.source)

    def test_package_and_wheel_are_inert_and_reproducible(self):
        f = self.fixture
        with ZipFile(f.wheel) as wheel:
            for name, data in self.original.items():
                if data is not None:
                    self.assertEqual(wheel.read(name), data)
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(
                f.wheel.read_bytes(), build(Path(other)).wheel.read_bytes()
            )
        self.assertEqual(f.imports(), [])
        self.assertEqual(f.calls(), [])
        self.assertEqual(f.invoke(), 45.0)
        self.assertEqual(
            f.imports(),
            ["parcel_ledger", "parcel_ledger.rates", "parcel_ledger.rates.parcel"],
        )
        self.assertEqual(f.calls(), ["parcel_ledger.rates.parcel.quote"])
        self.assertEqual(snapshot(f.source), self.original)

    def test_direct_file_execution_also_trips_import_marker_without_calling(self):
        f = self.fixture
        env = os.environ.copy()
        env.pop("PARCEL_LEDGER_EVENTS", None)
        subprocess.run(
            [sys.executable, "-ISB", f.package / "rates/letters.py"],
            cwd=self.base,
            env=env,
            check=True,
            timeout=15,
        )
        self.assertEqual(f.imports(), ["__main__"])
        self.assertEqual(f.calls(), [])
        self.assertEqual(snapshot(f.source), self.original)

    def test_offline_install_and_explicit_call(self):
        f = self.fixture
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--no-input",
                "--no-cache-dir",
                "--no-compile",
                "--no-deps",
                "--no-index",
                "--target",
                f.installed,
                f.wheel,
            ],
            cwd=self.base,
            env=dict(os.environ, PIP_CONFIG_FILE=os.devnull),
            check=True,
            timeout=60,
            stdout=subprocess.PIPE,
        )
        self.assertEqual(f.imports(), [])
        self.assertEqual(f.calls(), [])
        self.assertEqual(snapshot(f.installed / "parcel_ledger"), snapshot(f.package))
        installed = snapshot(f.installed)
        self.assertEqual(f.invoke(installed=True), 45.0)
        self.assertEqual(f.calls(), ["parcel_ledger.rates.parcel.quote"])
        self.assertEqual(snapshot(f.installed), installed)
        self.assertEqual(snapshot(f.source), self.original)

    def test_changed_package_refuses_the_positive_control(self):
        f = self.fixture
        (f.package / "labels.pyi").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "unchanged fixture"):
            f.invoke()
        self.assertEqual(f.imports(), [])
        self.assertEqual(f.calls(), [])


if __name__ == "__main__":
    unittest.main()

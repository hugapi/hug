"""Keep developer paths out of native wheel payloads and retain compiler flags."""

import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CHECK = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/check_wheel.py")
)


class NativeSourcePaths(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Hug source "))
        )
        self.env = {
            "CARGO_HOME": str(self.root / "Cargo cache"),
            "CARGO_TARGET_DIR": str(self.root / "output"),
        }

    def test_keep_spaces_and_remap_nested_cache_after_root(self):
        extra = CHECK["rust_path_flags"](self.root, self.env)
        mappings = [
            f"--remap-path-prefix={self.root}=hug",
            f"--remap-path-prefix={self.root / 'Cargo cache'}=cargo",
            f"--remap-path-prefix={self.root / 'output'}=target",
        ]
        self.assertLess(extra.index(mappings[0]), extra.index(mappings[1]))
        self.assertIn(mappings[2], extra)
        self.assertEqual(CHECK["encoded_rustflags"]({}, extra).split("\x1f"), extra)

    def test_cargo_environment_precedence_and_existing_arguments(self):
        extra = ["--remap-path-prefix=/build machine=hug"]
        env = {"CARGO_BUILD_RUSTFLAGS": "-C debuginfo=0"}
        for key, value, expected in [
            ("CARGO_BUILD_RUSTFLAGS", "-C debuginfo=0", ["-C", "debuginfo=0"]),
            ("RUSTFLAGS", "--cfg  test_mode", ["--cfg", "test_mode"]),
            (
                "CARGO_ENCODED_RUSTFLAGS",
                "-C\x1flink-arg=/some path",
                ["-C", "link-arg=/some path"],
            ),
            ("CARGO_ENCODED_RUSTFLAGS", "", []),
        ]:
            env[key] = value
            with self.subTest(key=key, value=value):
                encoded = CHECK["encoded_rustflags"](env, extra)
                self.assertEqual(encoded.split("\x1f"), extra + expected)

    def test_detector_rejects_embedded_build_paths_without_printing_them(self):
        verify = CHECK["verify_source_paths"]
        with patch.dict(os.environ, self.env):
            verify(b"cargo/registry/src/index/crate/src/lib.rs", self.root)
            for path in (
                self.root / "crates/hug/src/main.rs",
                self.root / "Cargo cache/registry/src/lib.rs",
                Path("/home/private/.cargo/registry/src/lib.rs"),
                Path(r"C:\Users\private\.cargo\registry\src\lib.rs"),
            ):
                with self.subTest(path=path), self.assertRaises(ValueError) as caught:
                    verify(str(path).encode(), self.root)
                self.assertNotIn(str(path), str(caught.exception))
                self.assertNotIn("private", str(caught.exception))

    def test_preserve_string_and_array_forms_in_cargo_config(self):
        folder = self.root / ".cargo"
        folder.mkdir()
        config = folder / "config.toml"
        for raw, expected in [
            ('"--cfg project"', ["--cfg", "project"]),
            ('["-C", "link-arg=/build cache"]', ["-C", "link-arg=/build cache"]),
        ]:
            config.write_text(f"[build]\nrustflags = {raw}\n", encoding="utf-8")
            configured = CHECK["configured_rustflags"](self.root, self.env)
            encoded = CHECK["encoded_rustflags"](self.env, ["--extra"], configured)
            self.assertEqual(encoded.split("\x1f"), ["--extra", *expected])

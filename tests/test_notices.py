"""Offline notice collection uses locked archives rather than unpacked sources."""

import hashlib
import io
import json
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOL = runpy.run_path(str(ROOT / "tools/check_notices.py"))


def crate(name, version, files, metadata='license="MIT"'):
    manifest = f'[package]\nname="{name}"\nversion="{version}"\n{metadata}\n'
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as stream:
        for path, text in {"Cargo.toml": manifest, **files}.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{name}-{version}/{path}")
            info.size = len(data)
            stream.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class NoticeTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.registry = self.cache / "registry-id"
        self.registry.mkdir()

    def add(self, name, files, **kwargs):
        data = crate(name, "1.0.0", files, **kwargs)
        (self.registry / f"{name}-1.0.0.crate").write_bytes(data)
        return {
            "name": name,
            "version": "1.0.0",
            "source": TOOL["REGISTRY"],
            "checksum": hashlib.sha256(data).hexdigest(),
        }

    def test_deterministic_product_coverage_nested_notices_and_custom_license(self):
        first = self.add(
            "alpha",
            {
                "LICENSE": "Shared terms\n",
                "data/LICENSE-UNICODE": "Unicode notice",
                "COPYRIGHT": "Credit",
                "UNLICENSE": "Alternate terms",
            },
        )
        second = self.add(
            "beta",
            {"notice.txt": "Credit", "custom.txt": "Shared terms\n"},
            metadata='license-file="custom.txt"',
        )
        selected = {
            ("alpha", "1.0.0"): {("hug-cli", "linux")},
            ("beta", "1.0.0"): {("hug-python", "windows")},
        }
        lock = {"package": [first, second, {"name": "test-only", "version": "1.0.0"}]}
        result = TOOL["generate"](lock, selected, self.cache)
        lock["package"].reverse()
        self.assertEqual(result, TOOL["generate"](lock, selected, self.cache))
        self.assertEqual(result.count(b"Shared terms"), 1)
        self.assertEqual(result.count(b"Credit"), 1)
        for word in (
            b"data/LICENSE-UNICODE",
            b"Alternate terms",
            b"hug-cli: linux",
            b"hug-python: windows",
            b"custom.txt",
        ):
            self.assertIn(word, result)
        self.assertNotIn(b"test-only", result)
        self.assertNotIn(str(self.cache).encode(), result)

    def test_mismatched_or_missing_archive_never_silently_falls_back(self):
        item = self.add("example", {"LICENSE": "Terms"})
        selected = {("example", "1.0.0"): {("hug-cli", "linux")}}
        file = self.registry / "example-1.0.0.crate"
        file.write_bytes(b"wrong archive")
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "checksum"):
                TOOL["generate"]({"package": [item]}, selected, self.cache)
            file.unlink(missing_ok=True)
        for entries in ([], [item, item], [item | {"source": "git+example"}]):
            with self.assertRaises(ValueError):
                TOOL["packages"]({"package": entries}, selected)

    def test_missing_declarations_absent_text_and_invalid_paths_fail_closed(self):
        for files, metadata in [
            ({"LICENSE": "Terms"}, ""),
            ({"LICENSE": "Terms"}, 'license-file="absent"'),
            ({"LICENSE": ""}, 'license="MIT"'),
            ({"README": "No terms"}, 'license="MIT"'),
            ({"../NOTICE": "Outside"}, 'license="MIT"'),
        ]:
            with self.subTest(files=files), self.assertRaises(ValueError):
                TOOL["texts"](crate("test", "1", files, metadata), "test", "1")

    def test_ruff_fallback_matches_only_the_pinned_revision_and_package(self):
        package = 'license="MIT"\nrepository="https://github.com/astral-sh/ruff"'
        for name in TOOL["RUFF"]:

            def read(commit, name=name):
                vcs = {"git": {"sha1": commit}, "path_in_vcs": f"crates/{name}"}
                data = crate(
                    name, "0.0.25", {".cargo_vcs_info.json": json.dumps(vcs)}, package
                )
                return TOOL["texts"](data, name, "0.0.25")[1]

            notices = read(TOOL["RUFF_COMMIT"])
            self.assertEqual(len(notices), 1)
            self.assertIn(b"MIT License", next(iter(notices.values())))
            with self.assertRaisesRegex(ValueError, "reviewed"):
                read("different")

    def test_graph_keeps_cli_and_native_feature_selection_separate(self):
        def tree(args, **options):
            self.assertIn("--offline", args)
            self.assertIn("--locked", args)
            self.assertIn("normal,no-proc-macro", args)
            name = args[args.index("-p") + 1]
            return subprocess.CompletedProcess(
                args, 0, f"{name} v3.0.0 (/workspace/{name})\n{name}-dep v1.0.0 (*)\n"
            )

        with patch.object(subprocess, "run", side_effect=tree):
            graph = TOOL["graph"]()
        for product in TOOL["PRODUCTS"]:
            self.assertEqual(
                graph[product + "-dep", "1.0.0"],
                {(product, target) for target in TOOL["TARGETS"]},
            )

    def test_separate_product_uses_its_own_lock_root_and_heading(self):
        dependency = self.add("dep", {"LICENSE": "Terms"})
        studio = {"name": "hug-studio", "version": "0.1.0"}
        products = ("hug-studio",)
        tree = subprocess.CompletedProcess([], 0, "hug-studio v0.1.0\ndep v1.0.0\n")
        with patch.object(subprocess, "run", return_value=tree) as run:
            graph = TOOL["graph"](root=self.cache, products=products)
        self.assertEqual(run.call_count, len(TOOL["TARGETS"]))
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["cwd"], self.cache)
            self.assertIn("hug-studio", call.args[0])
        lock = {"package": [dependency, studio]}
        text = TOOL["generate"](
            lock,
            graph,
            self.cache,
            products=products,
            title="Studio",
            description="Editor dependencies",
        )
        self.assertTrue(text.startswith(b"Studio\n======\n\nEditor dependencies\n"))
        self.assertIn(b"hug-studio: aarch64-apple-darwin", text)
        self.assertNotIn(b"hug-cli", text)
        with self.assertRaisesRegex(ValueError, "unexpected product"):
            TOOL["generate"](lock, graph, self.cache)
        lock["package"].append({"name": "other", "version": "1"})
        graph["other", "1"] = {("hug-studio", "linux")}
        with self.assertRaisesRegex(ValueError, "non-registry"):
            TOOL["generate"](lock, graph, self.cache, products=products)

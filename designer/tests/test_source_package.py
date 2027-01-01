"""Exercise the actual setuptools manifest, without building or importing an app."""

import os
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import source


class SourcePackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.files = source.inputs(source.git("rev-parse", "HEAD").decode().strip())
        folder = cls.root / "stage"
        source.stage(cls.files, folder)
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                "from setuptools.build_meta import build_sdist; build_sdist('dist')",
            ],
            cwd=folder,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=60,
        )
        (archive,) = (folder / "dist").glob("*.tar.gz")
        cls.members = source.inspect_archive(archive, cls.files, raw=True)
        cls.name = archive.name

    def write(self, members):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / self.name
        source.write_archive(path, members)
        return path

    def test_source_and_metadata_repeat_without_extra_packages(self):
        first = self.write(self.members)
        second = self.write(dict(reversed(self.members.items())))
        self.assertEqual(first.read_bytes(), second.read_bytes())
        members = source.inspect_archive(first, self.files)
        self.assertIn("Cargo.lock", members)
        self.assertTrue(
            members["THIRD_PARTY_NOTICES.txt"].startswith(
                b"hug studio native dependency notices"
            )
        )
        self.assertIn(
            b"<title>hug studio</title>", members["designer/static/index.html"]
        )
        self.assertTrue(members["README.md"].startswith(b"# hug studio for hug 3\n"))
        self.assertIn("examples/board/board.py", members)
        self.assertIn("designer/flutter/fixtures/activities.py", members)
        self.assertEqual(
            {name.split("/")[1] for name in members if name.startswith("crates/")},
            {"hug-source", "hug-core", "hug-author", "hug-render"},
        )
        self.assertEqual(
            {name for name in members if name.startswith("hug_studio/")},
            {
                f"hug_studio/{name}.py"
                for name in (
                    "__main__",
                    "__init__",
                    "panels",
                    "publication",
                    "surface",
                    "surface_history",
                    "session",
                )
            }
            | {"hug_studio/icon.png", "hug_studio/logo.png", "hug_studio/surface.html"},
        )
        self.assertFalse(any(name.startswith("python/") for name in members))

    def test_staged_sources_ignore_checkout_line_endings(self):
        commit = source.git("rev-parse", "HEAD").decode().strip()
        for autocrlf in ("true", "false"):
            with (
                self.subTest(autocrlf=autocrlf),
                patch.dict(
                    os.environ,
                    {
                        "GIT_CONFIG_COUNT": "2",
                        "GIT_CONFIG_KEY_0": "core.autocrlf",
                        "GIT_CONFIG_VALUE_0": autocrlf,
                        "GIT_CONFIG_KEY_1": "core.eol",
                        "GIT_CONFIG_VALUE_1": "crlf",
                    },
                ),
            ):
                self.assertEqual(source.inputs(commit), self.files)

    def test_staged_sources_ignore_archive_attributes(self):
        commit = source.git("rev-parse", "HEAD").decode().strip()
        attributes = self.root / "user attributes"
        attributes.write_bytes(
            b"*.py text eol=crlf\ndesigner/src/main.rs export-ignore\n"
        )
        with patch.dict(
            os.environ,
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="core.attributesFile",
            GIT_CONFIG_VALUE_0=attributes.as_posix(),
        ):
            files = source.inputs(commit)
        self.assertEqual(files, self.files)
        for name in ("designer/src/main.rs", "designer/setup.py"):
            self.assertEqual(
                files[name], source.git("cat-file", "blob", f"{commit}:{name}")
            )

    def test_reject_links_submodules_and_unexpected_inputs_before_reading_blobs(self):
        for entry in (
            b"120000 blob abc\tdesigner/src/link.rs",
            b"160000 commit abc\tdesigner/src/sibling.rs",
            b"100644 blob abc\tdesigner/src/../outside.rs",
            b"100644 blob abc\tdesigner/src/private.txt",
        ):
            with (
                self.subTest(entry=entry),
                patch.object(source, "git", return_value=entry + b"\0") as git,
                self.assertRaisesRegex(ValueError, "source member|source input"),
            ):
                source.committed_files("HEAD")
            git.assert_called_once()

    def test_reject_incomplete_or_unexpected_git_replies(self):
        tree = b"100644 blob abc\tLICENSE\0"
        with (
            patch.object(source, "git", return_value=tree[:-1]),
            self.assertRaisesRegex(ValueError, "Incomplete Git tree"),
        ):
            source.committed_files("HEAD")
        for reply in (
            b"xyz blob 3\nfoo\n",
            b"abc blob 3\nfo\n",
            b"abc blob 3\nfoo\nextra",
        ):
            with (
                self.subTest(reply=reply),
                patch.object(source, "FILES", {"LICENSE"}),
                patch.object(source, "git", side_effect=[tree, reply]),
                self.assertRaisesRegex(ValueError, "Git"),
            ):
                source.committed_files("HEAD")

    def test_editor_requires_the_exact_framework_distribution_and_version(self):
        files = source.committed_files("HEAD")
        project = tomllib.loads(files["pyproject.toml"].decode())["project"]
        version = project["version"]
        for name, dependency, valid in (
            ("hug-dev", f"hug-dev=={version}", True),
            ("hug", f"hug=={version}", True),
            ("hug-dev", f"hug=={version}", False),
            ("hug", f"hug-dev=={version}", False),
            ("hug-dev", "hug-dev==0", False),
            ("hug-dev", f"hug-dev>={version}", False),
            ("other", f"other=={version}", False),
        ):
            with self.subTest(name=name, dependency=dependency):
                inputs = files.copy()
                inputs["pyproject.toml"] = files["pyproject.toml"].replace(
                    b'name = "hug-dev"', f'name = "{name}"'.encode(), 1
                )
                inputs["designer/pyproject.toml"] = files[
                    "designer/pyproject.toml"
                ].replace(f"hug-dev=={version}".encode(), dependency.encode(), 1)
                with patch.object(source, "committed_files", return_value=inputs):
                    if valid:
                        source.inputs("HEAD")
                    else:
                        with self.assertRaisesRegex(ValueError, "exact hug version"):
                            source.inputs("HEAD")

    def test_workspace_uses_editor_lock_and_keeps_production_dependencies(self):
        def manifest(name):
            return tomllib.loads(self.files[name].decode())

        root = manifest("Cargo.toml")
        self.assertEqual(root["workspace"]["default-members"], ["designer"])
        self.assertEqual(root["workspace"]["members"], ["crates/*", "designer"])
        self.assertTrue(root["profile"]["release"]["strip"])
        self.assertEqual(root["profile"]["dev"]["debug"], "line-tables-only")
        self.assertIs(root["profile"]["dev"]["package"]["*"]["debug"], False)
        self.assertNotIn("profile", manifest("designer/Cargo.toml"))
        self.assertNotIn("workspace", manifest("designer/Cargo.toml"))
        self.assertIn("tempfile", manifest("designer/Cargo.toml")["dev-dependencies"])
        self.assertEqual(
            self.files["Cargo.lock"], source.git("show", "HEAD:designer/Cargo.lock")
        )
        for crate in source.CRATES:
            path = f"crates/{crate}/Cargo.toml"
            expected = tomllib.loads(source.git("show", "HEAD:" + path).decode())
            expected.pop("dev-dependencies", None)
            self.assertEqual(manifest(path), expected)

    def test_workspace_accepts_older_release_only_profiles(self):
        files = source.committed_files("HEAD")
        for name in ("designer/Cargo.toml", "Cargo.toml"):
            before, _, rest = files[name].partition(b"[profile.dev]")
            files[name] = before + rest[rest.index(b"[profile.release]") :]
        source.stage_workspace(files)
        self.assertNotIn(
            "profile", tomllib.loads(files["designer/Cargo.toml"].decode())
        )
        self.assertEqual(
            tomllib.loads(files["Cargo.toml"].decode())["profile"],
            {"release": {"strip": True}},
        )

    def test_workspace_refuses_unexpected_manifest_layout(self):
        files = {
            name: source.git("show", "HEAD:" + name)
            for name in source.FILES
            if name.endswith(("Cargo.toml", "Cargo.lock"))
        }
        with self.assertRaisesRegex(ValueError, "workspace"):
            source.stage_workspace(files | {"Cargo.toml": b"[workspace]"})
        files["crates/hug-source/Cargo.toml"] += b"\n[features]\nnew = []\n"
        with self.assertRaisesRegex(ValueError, "test dependencies"):
            source.stage_workspace(files)

    def test_distribution_description_matches_project(self):
        mismatched = {
            name: data.replace(b"Summary: hug studio,", b"Summary: different editor,")
            if name.endswith("PKG-INFO")
            else data
            for name, data in self.members.items()
        }
        self.assertNotEqual(mismatched["PKG-INFO"], self.members["PKG-INFO"])
        with self.assertRaises(ValueError):
            source.inspect_archive(self.write(mismatched), self.files)

    def test_changes_missing_files_and_extra_payloads_fail(self):
        incomplete = self.members.copy()
        incomplete.pop("Cargo.lock")
        for label, members in (
            ("omission", incomplete),
            ("notices", self.members | {"THIRD_PARTY_NOTICES.txt": b"changed"}),
            ("edit", self.members | {"designer/static/editor.js": b"changed"}),
            ("extra", self.members | {"designer/local.env": b"test"}),
            (
                "absolute",
                self.members | {"hug_studio.egg-info/SOURCES.txt": b"/local/file"},
            ),
            (
                "package",
                self.members | {"hug_studio.egg-info/top_level.txt": b"wrong"},
            ),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                source.inspect_archive(self.write(members), self.files)

    def test_reject_a_link_before_extraction(self):
        path = self.root / self.name
        with tarfile.open(path, "w:gz") as dest:
            link = tarfile.TarInfo(self.name.removesuffix(".tar.gz") + "/setup.py")
            link.type = tarfile.SYMTYPE
            link.linkname = "../other.py"
            dest.addfile(link)
        with self.assertRaisesRegex(ValueError, "Unexpected editor archive member"):
            source.inspect_archive(path, self.files)


if __name__ == "__main__":
    unittest.main()

"""Exercise the source archive checks without a compiler or build backend."""

import os
import runpy
import tarfile
import tempfile
import tomllib
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
VERIFY = runpy.run_path(str(ROOT / "tools/check_wheel.py"))["verify_sdist"]


@unittest.skipUnless(
    os.environ.get("HUG_TEST_SDIST"), "requires a built source archive"
)
class SourceHeaders(unittest.TestCase):
    def test_deterministic_gzip_and_tar_headers(self):
        path = Path(os.environ["HUG_TEST_SDIST"])
        epoch = int(os.environ["SOURCE_DATE_EPOCH"])
        with path.open("rb") as stream:
            # Deflate without an embedded filename, comment or optional fields.
            self.assertEqual(stream.read(4), b"\x1f\x8b\x08\x00")
            self.assertEqual(int.from_bytes(stream.read(4), "little"), epoch)
        root = path.name.removesuffix(".tar.gz")
        with tarfile.open(path, "r:gz") as archive:
            members = archive.getmembers()
            self.assertTrue(any(member.isfile() for member in members))
            paths = [PurePosixPath(member.name).parts for member in members]
            self.assertEqual(paths[0], (root,))
            self.assertEqual(paths, sorted(set(paths)))
            for member, parts in zip(members, paths):
                with self.subTest(name=member.name):
                    self.assertEqual(parts[0], root)
                    self.assertNotIn("..", parts)
                    self.assertNotIn("\\", member.name)
                    self.assertTrue(member.isfile() or member.isdir())
                    self.assertEqual(member.mode, 0o755 if member.isdir() else 0o644)
                    self.assertEqual(member.mtime, epoch)
                    self.assertEqual((member.uid, member.gid), (0, 0))
                    self.assertEqual((member.uname, member.gname), ("", ""))
                    self.assertLessEqual(member.pax_headers.keys(), {"path"})


class BetaScripts(unittest.TestCase):
    def test_linux_entry_points_keep_unix_newlines_on_any_build_host(self):
        # stage.py copies these bytes directly. A CR in the shebang changes
        # Python's option and a CR after a function brace breaks Bash.
        for filename in ("launcher.py", "shell.bash"):
            with self.subTest(filename=filename):
                data = (ROOT / "tools/beta" / filename).read_bytes()
                self.assertIn(b"\n", data)
                self.assertNotIn(b"\r", data)


class WheelComparison(unittest.TestCase):
    def test_build_snapshot_keeps_manual_inputs_and_only_reference_examples(self):
        staged = Path(self.enterContext(tempfile.TemporaryDirectory()))
        runpy.run_path(str(ROOT / "tools/compare_wheels.py"))["stage"](staged)
        with (ROOT / "pyproject.toml").open("rb") as stream:
            modules = tomllib.load(stream)["tool"]["hug"]["docs"]["modules"]
        references = {Path(*name.split(".")).with_suffix(".py") for name in modules}
        examples = {
            path.relative_to(staged)
            for path in (staged / "examples").rglob("*")
            if path.is_file()
        }
        self.assertEqual(examples, {p for p in references if p.parts[0] == "examples"})
        guides = {
            path.relative_to(ROOT)
            for path in (ROOT / "docs").rglob("*.md")
            if path.is_file() and not path.is_symlink()
        }
        for name in guides | references | {Path("README.md")}:
            with self.subTest(path=name):
                self.assertEqual(
                    (staged / name).read_bytes(), (ROOT / name).read_bytes()
                )


class SourceExercises(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = self.root / "hug_dev-3.0.0a3.tar.gz"
        self.files = [
            "THIRD_PARTY_NOTICES.txt",
            "tools/check_notices.py",
            "tools/check_reproducibility.py",
            "tools/beta/smoke.py",
            "tools/beta/shell.bash",
            "packaging/notices/ruff-LICENSE",
            "packaging/owner-guide.md",
            "Cargo.lock",
            "Cargo.toml",
            "setup.cfg",
            "crates/new-crate/Cargo.toml",
            "crates/new-crate/src/nested/rule.rs",
            "crates/hug-launch/Cargo.toml",
            "crates/hug-launch/src/lib.rs",
            "crates/hug-author/examples/insert_fixture.rs",
            "crates/hug-render/src/form.css",
            "python/_hug_dev/_native.pyi",
            "python/_hug_dev/_worker.py",
            "docs/insert.md",
            "examples/board/board.py",
            "examples/blog/templates/index.html",
            "examples/shipping/file.hug.json",
            "examples/csv_tool/file.hug.toml",
            "examples/csv_tool/app.hug.toml",
            "examples/image_tool/file.hug.toml",
            "examples/image_tool/app.hug.toml",
            "tests/test_board_benchmark.py",
            "tests/test_editor_benchmark.py",
            "tests/test_retention_benchmark.py",
            "tests/test_cpu_benchmark.py",
            "tests/test_html_oracle.py",
            "tests/test_interruption.py",
            "tests/test_upgrade.py",
            "tools/check_upgrade.py",
            "tests/test_first_minutes.py",
            "tools/check_first_minutes.py",
            "flutter/native_smoke.py",
            "tests/test_mobile_build.py",
            "flutter/mobile/build_offline.py",
            "flutter/mobile/mobile_entry.py",
            "tests/test_packaging_sdist.py",
            "tests/test_generated_insert.py",
            "tests/test_runtime.py",
            "browser_tests/test_flutter_accessibility.py",
            "flutter/test_browser.py",
            "flutter/check_object_workspace_draft.py",
            "flutter/test_startup_hints.py",
            "browser_tests/test_library_browser.py",
            "browser_tests/test_shipping.py",
            "browser_tests/test_accessibility.py",
            "browser_tests/test_unstyled.py",
            "browser_tests/test_tracker.py",
            "browser_tests/dev_server.py",
            "benchmarks/adaptive_discovery.py",
            "benchmarks/library.py",
            "benchmarks/board.py",
            "benchmarks/compare.py",
            "benchmarks/http.py",
            "benchmarks/profile.py",
            "benchmarks/editor.py",
            "benchmarks/retention.py",
            "benchmarks/cpu.py",
            "benchmarks/overload.py",
            "benchmarks/reload.py",
            "benchmarks/board_html.py",
            "benchmarks/summarize_html.py",
            "benchmarks/html_project.py",
            "benchmarks/html_oracle.py",
            "benchmarks/html_replay.py",
            "benchmarks/html_writes.py",
            "benchmarks/html_browser.py",
            "benchmarks/html_control.py",
            "benchmarks/html_control.html",
            "benchmarks/html-requirements.txt",
            "tools/check_docs.py",
            "tools/check_wheel.py",
            "tools/compare_wheels.py",
            "tools/check_proxy.py",
            "tools/check_interruption.py",
            "research/adaptive-web.py",
            "research/numeric-entry.py",
            "research/authoring/demo.hug.toml",
            "research/board-example/post.json",
            "research/usability/score.py",
        ]
        for name in self.files:
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"original")

    def build(self, omit=None, *, extra=()):
        with tarfile.open(self.archive, "w:gz") as bundle:
            for name in self.files:
                if name != omit:
                    bundle.add(self.root / name, f"hug_dev-3.0.0a3/{name}")
            for name, kind in extra:
                member = tarfile.TarInfo(name)
                member.type = kind
                if member.islnk() or member.issym():
                    member.linkname = "hug_dev-3.0.0a3/Cargo.toml"
                bundle.addfile(member)

    def test_setuptools_metadata_and_directories_are_allowed(self):
        root = "hug_dev-3.0.0a3"
        egg = f"{root}/python/hug_dev.egg-info"
        self.build(
            extra=[
                (root, tarfile.DIRTYPE),
                (f"{root}/python", tarfile.DIRTYPE),
                (egg, tarfile.DIRTYPE),
                (f"{root}/PKG-INFO", tarfile.REGTYPE),
                (f"{egg}/PKG-INFO", tarfile.REGTYPE),
                (f"{egg}/SOURCES.txt", tarfile.REGTYPE),
                (f"{egg}/dependency_links.txt", tarfile.REGTYPE),
                (f"{egg}/requires.txt", tarfile.REGTYPE),
                (f"{egg}/top_level.txt", tarfile.REGTYPE),
            ]
        )
        VERIFY(self.archive, self.root)

    def test_reject_unexpected_paths_even_inside_metadata(self):
        for name in (
            "hug_dev-3.0.0a3/python/_hug_dev/extra.py",
            "hug_dev-3.0.0a3/benchmarks/results/local.json",
            "hug_dev-3.0.0a3/python/hug_dev.egg-info/extra.txt",
            "hug_dev-3.0.0a3/other/PKG-INFO",
            "other/PKG-INFO",
        ):
            with self.subTest(name=name):
                self.build(extra=[(name, tarfile.REGTYPE)])
                with self.assertRaises(ValueError):
                    VERIFY(self.archive, self.root)

    def test_duplicate_archive_names_are_rejected_even_when_identical(self):
        for name, kind in (("PKG-INFO", tarfile.REGTYPE), ("python", tarfile.DIRTYPE)):
            with self.subTest(name=name):
                self.build(extra=[(f"hug_dev-3.0.0a3/{name}", kind)] * 2)
                with self.assertRaises(ValueError):
                    VERIFY(self.archive, self.root)
        self.files.append("Cargo.toml")
        self.build()
        with self.assertRaises(ValueError):
            VERIFY(self.archive, self.root)

    def test_reject_unsafe_directories_and_nonregular_metadata(self):
        for name in (
            "/hug_dev-3.0.0a3/python",
            "hug_dev-3.0.0a3/../other",
            "hug_dev-3.0.0a3/python\\hug",
            "other",
        ):
            with self.subTest(name=name):
                self.build(extra=[(name, tarfile.DIRTYPE)])
                with self.assertRaises(ValueError):
                    VERIFY(self.archive, self.root)
        for kind in (
            tarfile.SYMTYPE,
            tarfile.LNKTYPE,
            tarfile.FIFOTYPE,
            tarfile.CHRTYPE,
        ):
            with self.subTest(kind=kind):
                self.build(extra=[("hug_dev-3.0.0a3/PKG-INFO", kind)])
                with self.assertRaises(ValueError):
                    VERIFY(self.archive, self.root)

    def test_missing_workspace_and_exercise_inputs(self):
        for name in self.files:
            self.build(omit=name)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                VERIFY(self.archive, self.root)

    def test_check_local_copy_against_archive(self):
        self.build()
        VERIFY(self.archive, self.root)
        (self.root / "crates/hug-author/examples/insert_fixture.rs").write_bytes(
            b"updated"
        )
        with self.assertRaisesRegex(ValueError, "differs.*insert_fixture"):
            VERIFY(self.archive, self.root)

    def test_previous_release_did_not_ship_the_comparison_driver(self):
        test = "tests/test_packaging_sdist.py"
        self.files.remove(test)
        (self.root / test).unlink()
        self.build(omit="tools/compare_wheels.py")
        VERIFY(self.archive, self.root)

    def test_previous_release_without_interruption_exercise(self):
        test = "tests/test_interruption.py"
        self.files.remove(test)
        (self.root / test).unlink()
        self.build(omit="tools/check_interruption.py")
        VERIFY(self.archive, self.root)

    def test_generated_metadata_is_separate_from_build_configuration(self):
        config = self.root / "setup.cfg"
        config.write_bytes(
            b"[build]\nbuild_base = target\n\n[egg_info]\ntag_date = 0\n"
        )
        self.build()
        VERIFY(self.archive, self.root)
        config.write_bytes(b"[build]\r\nbuild_base = target\r\n")
        VERIFY(self.archive, self.root)
        config.write_bytes(b"[build]\nbuild_base = other\n")
        with self.assertRaisesRegex(ValueError, "differs.*setup.cfg"):
            VERIFY(self.archive, self.root)

    def test_source_selection_ignores_local_results_caches_and_databases(self):
        for name in (
            "benchmarks/results/run.json",
            "benchmarks/unrelated.py",
            "benchmarks/html_local.py",
            "benchmarks/members.json",
            "examples/board/board.sqlite3",
            "python/_hug_dev/__pycache__/module.pyc",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.build()
        VERIFY(self.archive, self.root)

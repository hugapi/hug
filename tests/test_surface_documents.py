"""Import-free documents, trust gates and host restrictions."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug.surface import document, inferred, load, node, save, validate
from hug.surface.distribution import build
from hug.surface.extensions import Extension

import hug


class SurfaceTests(unittest.TestCase):
    def test_group_transfers_preserve_siblings_and_origin(self):
        from hug.surface import VERSION, apply_style, child_orders, place

        model = document(
            "demo",
            "Groups",
            node(
                "column",
                *[node("text", key=k, value=k) for k in ("a", "b", "c")],
                node("row", key="panel"),
            ),
        )
        original = json.dumps(model)
        style = {
            "version": VERSION,
            "tokens": {},
            "orders": {"@root": ["c", "b", "panel", "a"]},
        }
        first = place(model, style, "b", "tools", create="column")
        second = place(model, first, "a", "tools")
        self.assertEqual(first["placements"], {"b": ["@root", "tools"]})
        self.assertEqual(second["orders"]["tools"], ["b", "a"])
        third = place(model, second, "b", "panel")
        self.assertEqual(third["placements"]["b"], ["@root", "panel"])
        back = place(model, third, "b", "@root")
        self.assertNotIn("b", back["placements"])
        self.assertEqual(json.dumps(model), original)
        result = apply_style(model, back)
        self.assertEqual(child_orders(result), {"@root": ["c", "panel", "tools", "b"]})
        self.assertEqual(result["root"]["children"][2]["children"][0]["value"], "a")

    def test_group_moves_are_atomic_across_unnamed_ancestors(self):
        from hug.surface import VERSION, apply_style, place

        model = document(
            "demo",
            "Groups",
            node(
                "column",
                node("row", node("column", node("row", key="deep")), key="section"),
                node("row", key="other"),
            ),
        )
        original = json.dumps(model)
        style = {"version": VERSION, "tokens": {}}
        for edges in [
            {"section": ["@root", "deep"]},
            {"section": ["@root", "other"], "other": ["@root", "section"]},
            {"other": ["section", "deep"]},
            {"other": ["@root", "missing"]},
            {"other": ["@root"]},
        ]:
            with self.assertRaises(ValueError):
                apply_style(model, dict(style, groups={"new": "row"}, placements=edges))
            self.assertEqual(json.dumps(model), original)
        with self.assertRaises(ValueError):
            place(model, style, "other", "deep", create="column")
        ignored = []
        apply_style(
            model,
            dict(style, groups={"deep": "row"}, layouts={"deep": "column"}),
            stale_placements=ignored,
        )
        self.assertTrue(ignored)
        self.assertEqual(json.dumps(model), original)

    def test_group_depth_includes_moved_children(self):
        from hug.surface import VERSION, place

        def chain(name):
            branch = node("row", key=name)
            for _ in range(54):
                branch = node("column", branch)
            return branch

        model = document(
            "demo",
            "Depth",
            node("row", node("column", chain("leaf"), key="source"), chain("target")),
        )
        style = {"version": VERSION, "tokens": {}}
        with self.assertRaisesRegex(ValueError, "100 levels"):
            place(model, style, "source", "target")
        with self.assertRaisesRegex(ValueError, "hyphens"):
            place(model, style, "source", "bad name", create="row")

    def test_identity_slots_and_version(self):
        def layout(body):
            return hug.column(hug.heading("Title"), body)

        self.assertIs(hug.component(layout), layout)
        model = document("example", "Title", layout(hug.text("hello")))
        self.assertEqual(model["root"]["children"][1]["value"], "hello")
        with self.assertRaises(ValueError):
            validate({**model, "version": "future"})

    def test_undo_between_style_stat_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "surface.json"
            save(document("demo", "Test", hug.column(hug.text("Hi"))), path)
            path.with_suffix(".style.json").write_text(
                '{"version":"hug.surface/1","tokens":{"gap":"9px"}}'
            )
            overlay = path.with_suffix(".style.2.json")
            overlay.write_text("{}")
            read = Path.read_bytes

            def concurrent_undo(file):
                if file == overlay:
                    file.unlink()
                return read(file)

            with patch.object(Path, "read_bytes", concurrent_undo):
                self.assertEqual(load(path)["tokens"]["gap"], "9px")
            self.assertFalse(overlay.exists())

    def test_order_changes_only_named_sibling_slots(self):
        from hug.surface import VERSION, apply_style, child_orders

        left = node("text", key="left", value="L")
        right = node("text", key="right", value="R")
        pinned = node("text", value="Fixed")
        group = node("row", left, pinned, right, key="group")
        other = node("column", key="other")
        model = document("demo", "Sketch", node("column", group, other))
        self.assertEqual(
            child_orders(model),
            {"@root": ["group", "other"], "group": ["left", "right"]},
        )

        def change(orders):
            apply_style(model, {"version": VERSION, "tokens": {}, "orders": orders})

        for invalid in [
            None,
            [],
            {"group": "left"},
            {"group": ["right", "right"]},
            {"group": ["left", "other"]},
            {"ghost": ["left", "right"]},
            {"@root": ["group"]},
            {"@root": [[], None]},
        ]:
            with (
                self.subTest(order=invalid),
                self.assertRaises((ValueError, TypeError)),
            ):
                change(invalid)
        with self.assertRaisesRegex(ValueError, "Reset order"):
            change({"@root": ["other", "group"], "ghost": ["right", "left"]})
        self.assertIs(model["root"]["children"][0], group)
        with self.assertRaisesRegex(ValueError, "six-digit"):
            apply_style(
                model,
                {
                    "version": VERSION,
                    "tokens": {"paper": "invalid"},
                    "orders": {"group": ["right", "left"]},
                },
            )
        self.assertIs(group["children"][0], left)
        self.assertEqual(model["tokens"], {})
        change({"@root": ["other", "group"], "group": ["right", "left"]})
        self.assertIs(model["root"]["children"][1], group)
        self.assertEqual(group["children"], [right, pinned, left])
        self.assertIs(group["children"][0], right)

    def test_no_implicit_authority(self):
        with self.assertRaises(ValueError):
            document("app", "Title", node("form", action="https://example.com"))
        with self.assertRaises(ValueError):
            inferred({"version": 1, "public": False, "evidence": "source"})
        with self.assertRaises(ValueError):
            document(
                "app", "Title", hug.text("hello"), tokens={"font": "url(elsewhere)"}
            )
        with self.assertRaises(ValueError):
            document("app", "Title", node("board", key="../private", items=[]))
        with self.assertRaises(ValueError):
            document(
                "app",
                "Title",
                hug.column(
                    node("board", key="same", items=[]),
                    node("board", key="same", items=[]),
                ),
            )

    def test_capability_trust(self):
        cap = Extension(
            "audit-count", ("mcp", "asgi", "web"), {"count": "int"}, "Unavailable"
        )
        for target in ("mcp", "asgi"):
            key = (cap.name, target)
            bindings = {key: lambda count: count + 1}
            with self.assertRaises(PermissionError):
                cap.render(target, {"count": 1}, bindings=bindings, allowed=set())
            self.assertEqual(
                cap.render(target, {"count": 1}, bindings=bindings, allowed={key}), 2
            )
            with self.assertRaises(ValueError):
                cap.render(target, {"count": True}, bindings=bindings, allowed={key})
        with self.assertRaises(ValueError):
            cap.widget(count="1")

    def test_build_allowlist_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("raise RuntimeError('Do not import')")
            model = document("demo", "Title", hug.column(hug.text("Hi")))
            save(model, root / "surface.json")
            (root / "surface.style.json").write_text(
                json.dumps(
                    {
                        "version": model["version"],
                        "layout": "row",
                        "tokens": {"gap": "18px"},
                    }
                )
            )
            self.assertEqual(load(root / "surface.json")["root"]["kind"], "row")
            build(root, "web", root / "site")
            self.assertFalse((root / "site/app.py").exists())
            with self.assertRaises(FileExistsError):
                build(root, "web", root / "site")
            (root / "surface.style.json").write_text("{}")
            with self.assertRaises(ValueError):
                load(root / "surface.json")

    def test_unknown_fields_never_cross_build_boundary(self):
        row = {"title": "Public", "body": "Draft"}
        field = {
            "name": "quantity",
            "label": "Count",
            "type": "int",
            "control": "number",
            "required": False,
        }
        model = document(
            "demo",
            "Title",
            hug.column(
                node("notebook", key="notes", items=[row]),
                node("form", action=None, fields=[field], button="Check"),
            ),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for target, key in (
                (model, "_actor"),
                (model["root"], "_token"),
                (row, "password_hash"),
                (field, "default"),
            ):
                target[key] = "DO NOT PUBLISH"
                (root / "surface.json").write_text(json.dumps(model))
                for platform in ("linux", "web"):
                    with self.assertRaisesRegex(ValueError, "undeclared"):
                        build(root, platform, root / "output")
                    self.assertFalse((root / "output").exists())
                del target[key]

    def test_windows_prerequisites_before_build(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(
                document("demo", "Demo", hug.column(), app_id="org.test.demo"),
                root / "surface.json",
            )
            with (
                patch("sys.platform", "win32"),
                patch("shutil.which", return_value=None),
                self.assertRaisesRegex(ValueError, "Inno Setup"),
            ):
                build(root, "windows", root / "out")
            self.assertFalse((root / "out").exists())

    def test_install_repair(self):
        import shutil
        import subprocess

        from hug.surface import distribution

        if not shutil.which("flock") or not shutil.which("sh"):
            self.skipTest("Linux installer")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "install.sh"
            script.write_text(
                Path(distribution.__file__)
                .with_name("install.sh")
                .read_text()
                .replace("APP_NAME", "demo")
                .replace("BUILD_NUMBER", "1")
            )
            dest = root / "dest"
            (dest / ".install-lock").mkdir(parents=True)
            (root / "bundle").mkdir()
            (root / "bundle/.surface").write_text("org.example.demo\n1\n")
            exe = root / "bundle/demo"
            exe.write_text("version one")
            exe.chmod(0o700)
            shutil.copytree(root / "bundle", dest / "1")
            subprocess.run(["sh", script, dest], check=True, capture_output=True)
            self.assertEqual((dest / "current/demo").read_text(), "version one")
            shutil.copytree(root / "bundle", dest / "2")
            (dest / "2/.surface").write_text("org.example.demo\n2\n")
            self.assertNotEqual(
                subprocess.run(
                    ["sh", script, dest, "switch", "2"],
                    check=False,
                    capture_output=True,
                ).returncode,
                0,
            )
            self.assertEqual((dest / "current").readlink(), Path("1"))
            exe.write_text("replacement")
            self.assertNotEqual(
                subprocess.run(
                    ["sh", script, dest], check=False, capture_output=True
                ).returncode,
                0,
            )
            self.assertEqual((dest / "current/demo").read_text(), "version one")

    def test_local_calculation_bounds_and_projection(self):
        from hug.surface import calculation

        inputs = {"count": {"min": 1, "max": 10, "initial": 3, "label": "Count"}}

        def make(expr):
            return calculation("Subtotal", inputs=inputs, outputs={"Total": expr})

        self.assertEqual(
            make(["*", "count", 25])["outputs"]["Total"], ["*", "count", 25]
        )
        for bad in (
            True,
            "actor",
            ["call", "count", 0],
            ["*", 1000000, ["*", 1000000, 1000000]],
        ):
            with self.assertRaises(ValueError):
                make(bad)
        with self.assertRaisesRegex(ValueError, "descriptive"):
            calculation("Annual", inputs=inputs, outputs={"2027": "count", "2026": 0})
        inputs["count"]["secret"] = "never publish"
        with self.assertRaises(ValueError):
            make("count")

    def test_mobile_binding_requires_two_grants_and_matching_target(self):
        from hug.surface.distribution import bind_ios

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tag = "sample-stamp"
            output = root / "out"
            for targets, widgets in [
                (("flutter",), {tag: b"widget"}),
                (("ios",), {}),
            ]:
                cap = Extension(tag, targets, {}, "No stamp")
                save(
                    document(
                        "demo", "Demo", hug.column(cap.widget()), app_id="org.test.demo"
                    ),
                    root / "surface.json",
                )
                with self.assertRaisesRegex(ValueError, "Declare ios"):
                    build(
                        root,
                        "ios",
                        output,
                        trusted_widgets=widgets,
                        trusted_ios={tag: b"result(nil)"},
                    )
                self.assertFalse(output.exists())
            with self.assertRaisesRegex(ValueError, "iOS target"):
                build(root, "web", output, trusted_ios={tag: b"result(nil)"})
            delegate = root / "AppDelegate.swift"
            delegate.write_text("unknown template")
            with self.assertRaisesRegex(ValueError, "template"):
                bind_ios(delegate, {tag: b"result(nil)"})
            self.assertEqual(delegate.read_text(), "unknown template")
            delegate.write_text(
                "FlutterImplicitEngineDelegate\nGeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)"
            )
            bind_ios(delegate, {tag: b"result(nil)"})
            self.assertIn('name: "hug.surface/sample-stamp"', delegate.read_text())
            self.assertEqual(delegate.read_text().count("result(nil)"), 1)

    def test_launcher_mark_is_explicit_and_portable(self):
        from hug.surface.branding import icon

        model = document("demo", "Demo", hug.column())
        marks = set()
        for symbol in (
            "leaf",
            "note",
            "angle",
            "panels",
            "wave",
            "tide",
            " ".join(["#......#"] * 8),
        ):
            model["tokens"]["icon"] = symbol
            artwork = icon(validate(model), 48)
            self.assertEqual(artwork, icon({**model, "name": "renamed"}, 48))
            self.assertNotIn(artwork, marks)
            marks.add(artwork)
        for value in ("empty", "../image.png", " ".join(["........"] * 8), "#......."):
            model["tokens"]["icon"] = value
            with self.assertRaises(ValueError):
                validate(model)

    def test_extension_binding_is_consistent_across_instances(self):
        widget = Extension(
            "status-badge", ("android", "flutter"), {"score": "int"}, "Badge"
        )
        first = widget.widget(score=1)
        second = widget.widget(score=2)
        document("demo", "Demo", hug.column(first, second))
        other = Extension("status-badge", ("web",), {"score": "int"}, "Browser")
        with self.assertRaisesRegex(ValueError, "consistent targets"):
            document("demo", "Demo", hug.column(first, other.widget(score=2)))

"""Import-free documents, trust gates and host restrictions."""

import json
import tempfile
import unittest
from pathlib import Path

import hug
from hug.surface import document, inferred, load, node, save, validate
from hug.surface.distribution import build
from hug.surface.extensions import Extension


class SurfaceTests(unittest.TestCase):
    def test_identity_slots_and_version(self):
        def layout(body):
            return hug.column(hug.heading("Title"), body)

        self.assertIs(hug.component(layout), layout)
        model = document("example", "Title", layout(hug.text("hello")))
        self.assertEqual(model["root"]["children"][1]["value"], "hello")
        with self.assertRaises(ValueError):
            validate({**model, "version": "future"})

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

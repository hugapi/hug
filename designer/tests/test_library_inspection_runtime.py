"""A private inspection receipt describes a signature, never permission to run."""

import json
import sys
import unittest
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, Project, api, server


class LibraryInspection(Project):
    def start(self, target):
        self.url = self.enterContext(
            server(
                self.project,
                HUG,
                "design",
                "--web",
                "--library",
                target,
                "--no-open",
                python=sys.executable,
            )
        )
        view = api(self.url, "library")
        return {
            "module": view["module"],
            "name": view["selected"],
            "revision": view["revision"],
        }

    def compiled(self, member="sqrt"):
        spec = find_spec("math")
        if not spec or not (spec.origin or "").endswith(tuple(EXTENSION_SUFFIXES)):
            self.skipTest("Requires a file-backed CPython math extension.")
        if Path(spec.origin).with_name("math.pyi").is_file():
            self.skipTest("The installed math extension has a declaration stub.")
        choice = self.start(f"math.{member}")
        view = api(self.url, "library")
        self.assertEqual((view["kind"], view["module_kind"]), ("stdlib", "compiled"))
        (call,) = view["callables"]
        self.assertEqual(call["evidence"], "unverified")
        self.assertEqual(call["fields"], [])
        return choice

    def review(self, choice):
        response = api(self.url, "libraryinspectreview", **choice)
        self.assertEqual(
            set(response), {"approval", "target", "origin", "source", "review"}
        )
        self.assertEqual(response["source"], "stdlib")
        self.assertEqual(response["target"], f"math.{choice['name']}")
        self.assertEqual(response["origin"], response["target"])
        warning = response["review"].lower()
        self.assertIn("import", warning)
        self.assertIn("network", warning)
        self.assertIn("does not call", warning)
        self.assertNotIn(json.dumps(str(self.project))[1:-1], json.dumps(response))
        return response["approval"]

    def inspect(self, approval):
        response = api(self.url, "libraryinspect", approval=approval, trust=True)
        token = response.pop("inspection")
        self.assertTrue(token)
        self.assertNotEqual(token, approval)
        self.assertEqual(
            response,
            {
                "target": "math.sqrt",
                "origin": "math.sqrt",
                "source": "stdlib",
                "fields": [
                    {
                        "name": "x",
                        "binding": "positional_only",
                        "required": True,
                        "annotation": None,
                    }
                ],
            },
        )
        return token

    def test_source_and_project_extensions_are_not_inspection_candidates(self):
        # Never attempt to load a local executable, even for a qualified name.
        local = self.project / "localmod.py"
        local.write_bytes(
            b'open("imported", "w").close()\ndef read(n: int): return n\n'
        )
        (self.project / "localbin.so").write_bytes(b"")
        for target in ("localmod.read", "localbin.read"):
            with self.subTest(target=target):
                selection = self.start(target)
                self.assertEqual(api(self.url, "library")["kind"], "project")
                api(self.url, "libraryinspectreview", **selection, status=409)
        self.assertFalse((self.project / "imported").exists())

    def test_only_the_reviewed_member_can_be_inspected_once_with_trust(self):
        choice = self.compiled()
        for change in ({"name": "sin"}, {"module": "other"}, {"revision": "old"}):
            api(self.url, "libraryinspectreview", **(choice | change), status=409)
        api(
            self.url,
            "libraryinspectreview",
            **choice,
            root=str(self.project),
            status=400,
        )
        expired = self.review(choice)
        replacement = self.review(choice)
        self.assertNotEqual(expired, replacement)
        api(self.url, "libraryinspect", approval=expired, trust=True, status=409)
        denied = self.review(choice)
        api(self.url, "libraryinspect", approval=denied, trust=False, status=409)
        api(self.url, "libraryinspect", approval=denied, trust=True, status=409)
        approval = self.review(choice)
        api(
            self.url,
            "libraryinspect",
            approval=approval,
            trust=True,
            name="sin",
            status=400,
        )
        token = self.inspect(approval)
        api(self.url, "libraryinspect", approval=approval, trust=True, status=409)
        api(self.url, "libraryrun", approval=token, trust=True, status=409)
        self.assertEqual(api(self.url, "runstatus"), {"running": False})
        self.assertEqual(api(self.url, "library")["callables"][0]["fields"], [])
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_missing_member_does_not_leak_worker_errors_or_allow_retry(self):
        approval = self.review(self.compiled("no_such_public_member"))
        failure = api(
            self.url, "libraryinspect", approval=approval, trust=True, status=409
        )
        self.assertIn("inspect", failure.lower())
        for private in (
            "Traceback",
            "AttributeError",
            str(self.project),
            sys.executable,
            approval,
        ):
            self.assertNotIn(private, failure)
        api(self.url, "libraryinspect", approval=approval, trust=True, status=409)
        self.assertEqual(api(self.url, "runstatus"), {"running": False})

    def test_saving_requires_current_inspection_explicit_types_and_a_reviewed_diff(
        self,
    ):
        choice = self.compiled()
        request = choice | {
            "action": "square_root",
            "binding": "calculator",
            "types": {"x": "float"},
            "destination": {
                "kind": "new",
                "path": "app.py",
                "page": "home",
                "title": "Square root",
                "route": "/",
            },
        }
        api(self.url, "libraryform", mode="review", **request, status=409)
        token = self.inspect(self.review(choice))
        request["inspection"] = token
        for invalid in (
            {"inspection": "other"},
            {"types": {}},
            {"types": {"guess": "float"}},
            {"types": {"x": "complex"}},
            {"types": {"x": "float", "extra": "int"}},
        ):
            with self.subTest(change=invalid):
                api(
                    self.url,
                    "libraryform",
                    mode="review",
                    **(request | invalid),
                    status=409,
                )
        first = api(self.url, "libraryform", mode="review", **request)
        approval = self.review(choice)
        api(self.url, "libraryform", mode="review", **request, status=409)
        request["inspection"] = self.inspect(approval)
        self.assertNotEqual(token, request["inspection"])
        api(
            self.url,
            "libraryform",
            mode="save",
            acknowledged=True,
            digest=first["digest"],
            **(request | {"inspection": token}),
            status=409,
        )
        proposal = api(self.url, "libraryform", mode="review", **request)
        self.assertNotEqual(proposal["digest"], first["digest"])
        api(
            self.url,
            "libraryform",
            mode="save",
            acknowledged=True,
            digest=first["digest"],
            **request,
            status=409,
        )
        self.assertIn("x (positional only, required)", " ".join(proposal["review"]))
        self.assertIn("+from math import sqrt\n", proposal["diff"])
        self.assertIn(
            "+square_root = hug.library.bind(sqrt, x=float)\n", proposal["diff"]
        )
        self.assertNotIn("<form", proposal["html"])
        save = request | {"mode": "save", "digest": proposal["digest"]}
        api(self.url, "libraryform", acknowledged=False, **save, status=409)
        self.assertEqual(list(self.project.iterdir()), [self.source])
        saved = api(self.url, "libraryform", acknowledged=True, **save)
        text = (self.project / "app.py").read_text(encoding="utf-8")
        self.assertIn("from math import sqrt\n", text)
        self.assertIn("square_root = hug.library.bind(sqrt, x=float)\n", text)
        self.assertIn("calculator = hug.form(square_root)", text)
        self.assertNotIn(request["inspection"], text)
        self.assertEqual(api(self.url, "runstatus"), {"running": False})
        undo = api(self.url, "libraryundo", token=saved["reverse"])
        self.assertIn("-from math import sqrt", undo["diff"])
        api(
            self.url,
            "libraryundo",
            token=saved["reverse"],
            digest=undo["digest"],
            acknowledged=True,
        )
        self.assertEqual(list(self.project.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()

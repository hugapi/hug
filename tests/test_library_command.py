"""Installed web library browser and a deliberately trusted single-function form."""

import calendar
import json
import math
import re
import shutil
import socket
import sys
import unittest
from html import unescape
from pathlib import Path

import test_web_command
from test_runtime import request


class LibraryCommand(unittest.TestCase):
    setUp = test_web_command.WebCommand.setUp
    launch = test_web_command.WebCommand.launch
    command = test_web_command.WebCommand.command

    def form(self, target, values, *flags):
        with self.launch("web", target, "--no-open", "--trust-library", *flags) as host:
            status, cookie, html = request(host)
            self.assertEqual(status, 200)
            fields = dict(values)
            for name in fields:
                self.assertIn(f'name="{name}"', html)
            headers = {"Cookie": cookie.split(";", 1)[0]}
            self.assertEqual(request(host, fields, **headers)[0], 403)
            fields["_hug_csrf"] = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[
                1
            ]
            for bad in (
                {"Host": "foreign.example"},
                {"Origin": "https://foreign.example"},
            ):
                self.assertEqual(request(host, fields, **headers, **bad)[0], 403)
            status, _, html = request(host, fields, **headers)
            self.assertEqual(status, 200)
            result = re.search(r'id="hug-result">(.*?)</pre>', html, re.DOTALL)
            self.assertIsNotNone(result)
            return json.loads(unescape(result[1]))

    def test_calendar_browsing_and_explicit_integer(self):
        with self.launch("web", "--no-open", "calendar.isleap") as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("isleap", page)
            self.assertNotIn("_hug_csrf", page)
            self.assertEqual(request(host, {"year": "2000"})[0], 405)
        result = self.form("calendar.isleap", {"year": "2000"}, "--type", "year=int")
        self.assertIs(result, True)

    def test_one_scalar_hint_only_for_forms_with_type_choices(self):
        source = self.root / "series.py"
        for signature, expected in (("data, weights", 1), ("data: str", 0)):
            source.write_text(
                'from pathlib import Path\nPath("imported").touch()\n'
                f"def mean({signature}): pass\n"
            )
            with self.launch("web", "--no-open", "series.mean") as host:
                status, _, page = request(host)
                self.assertEqual(status, 200)
                self.assertEqual(page.count("str passes one text value"), expected)
                self.assertEqual(page.count("typed Python wrapper"), expected)
                self.assertFalse((self.root / "imported").exists())

    def test_dotted_collision_requires_a_root_before_any_import(self):
        marker = self.root / "imported"
        (self.root / "calendar.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def isleap(year): return False\n"
        )
        target = "calendar.isleap"
        for args in (
            ("ui", target),
            ("web", "--no-open", target),
            ("web", "--no-open", target, "--trust-library"),
        ):
            with self.subTest(args=args):
                error = self.command(*args)
                self.assertIn("Ambiguous", error)
                self.assertIn("--library-root", error)
                self.assertFalse(marker.exists())
        standard = Path(calendar.__file__).parent
        for root, expected in ((standard, True), (self.root, False)):
            with self.subTest(root=root):
                result = self.form(
                    target,
                    {"year": "2000"},
                    "--library-root",
                    str(root),
                    "--type",
                    "year=int",
                )
                self.assertIs(result, expected)
                self.assertEqual(marker.exists(), root == self.root)

    def test_dotted_local_name_browses_but_explicit_file_runs_directly(self):
        marker = self.root / "imported"
        (self.root / "parcel_rates.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def quote(weight: float): return weight * 1.25\n"
        )
        with self.launch("web", "--no-open", "parcel_rates.quote") as host:
            html = request(host)[2]
            self.assertIn("parcel_rates.quote", html)
            self.assertNotIn("_hug_csrf", html)
        with self.launch("web", "--no-open", "--preview", "parcel_rates.quote") as host:
            self.assertIn("Preview only", request(host)[2])
        self.assertFalse(marker.exists())
        with self.launch("web", "--no-open", "parcel_rates.py:quote") as host:
            self.assertIn("_hug_csrf", request(host)[2])
        self.assertTrue(marker.exists())

    def test_review_depends_on_root_and_freshness_and_never_grants_trust(self):
        self.parcel()
        target = "parcel.quote"
        data = json.loads(self.command("library", target, "--json", expected=0))
        review = data["callables"][0]["review"]
        args = ("web", "--no-open", target, "--library-review", review)
        error = self.command(*args, "--library-root", str(self.root))
        self.assertIn("--trust-library", error)
        error = self.command(*args, "--trust-library")
        self.assertIn("--library-root", error)
        other = self.root / "other"
        shutil.copytree(self.root / "parcel", other / "parcel")

        def rejected(root):
            error = self.command(
                *args,
                "--trust-library",
                "--library-root",
                str(root),
                "--type",
                "weight=float",
            )
            self.assertIn("changed", error)
            self.assertFalse((self.root / "imported").exists())

        rejected(other)
        pricing = self.root / "parcel" / "pricing.py"
        pricing.write_text(
            pricing.read_text().replace("weight * 1.25", "weight * 2.50 + 1")
        )
        rejected(self.root)
        current = json.loads(self.command("library", target, "--json", expected=0))
        result = self.form(
            target,
            {"weight": "10"},
            "--library-root",
            str(self.root),
            "--library-review",
            current["callables"][0]["review"],
            "--type",
            "weight=float",
        )
        self.assertEqual(result, 26.0)

    def test_review_cannot_move_between_standard_and_project_classification(self):
        # With no Python environment to identify this directory, the same
        # explicit root is reviewed as project code. Neither scan imports it.
        root = str(Path(calendar.__file__).parent)
        target = "calendar.isleap"
        args = ("library", target, "--root", root, "--json")
        standard = json.loads(self.command(*args, expected=0))
        self.assertEqual(standard["kind"], "stdlib")
        missing = dict(self.env, HUG_PYTHON=str(self.root / "missing-python"))
        project = json.loads(self.command(*args, env=missing, expected=0))
        self.assertEqual(project["kind"], "project")
        review = next(
            c["review"] for c in standard["callables"] if c["name"] == "isleap"
        )
        error = self.command(
            "web",
            "--no-open",
            target,
            "--trust-library",
            "--library-root",
            root,
            "--library-review",
            review,
            "--type",
            "year=int",
            env=missing,
        )
        self.assertIn("changed", error)

    def test_explicit_unverified_extension(self):
        flags = ("--builtin",) if "math" in sys.builtin_module_names else ()
        result = self.form("math.sqrt", {"x": "81"}, "--type", "x=float", *flags)
        self.assertEqual(result, 9.0)
        self.assertIs(type(result), float)

    def test_compiled_positional_pair(self):
        flags = ("--builtin",) if "math" in sys.builtin_module_names else ()
        result = self.form(
            "math.pow",
            {"x": "2", "y": "5"},
            "--type",
            "x=float",
            "--type",
            "y=float",
            *flags,
        )
        self.assertEqual(result, 32.0)

    def compiled_package(self):
        if not getattr(math, "__file__", None):
            self.skipTest("No file-backed math extension")
        package = self.root / "rates"
        package.mkdir()
        shutil.copy(math.__file__, package)
        source = package / "__init__.py"
        source.write_text(
            'from pathlib import Path\nwith Path("imports").open("a") as log: log.write("x")\n'
        )
        return source

    @staticmethod
    def review_fields(html):
        return {"review": re.search(r'name="review" value="([a-f0-9]+)"', html)[1]}

    def test_inspection_and_launch_are_separate_single_use_reviews(self):
        self.compiled_package()
        imports = self.root / "imports"
        with self.launch("web", "--no-open", "rates.math.sqrt") as host:
            origin = f"http://{host}"
            early = self.review_fields(request(host)[2])
            self.assertEqual(request(host, early, path="/open", Origin=origin)[0], 403)
            self.assertEqual(
                request(host, early, path="/inspect", Origin=origin)[0], 403
            )
            fields = self.review_fields(request(host)[2])
            for headers in (
                {},
                {"Origin": "null"},
                {"Origin": "https://example.com"},
                {"Origin": origin, "Host": "example.com"},
            ):
                self.assertEqual(
                    request(host, fields, path="/inspect", **headers)[0], 403
                )
            self.assertFalse(imports.exists())
            status, _, page = request(host, fields, path="/inspect", Origin=origin)
            self.assertEqual(status, 200, page)
            self.assertIn("str passes one text value", page)
            self.assertEqual(imports.read_text(), "x")
            self.assertEqual(
                request(host, fields, path="/inspect", Origin=origin)[0], 403
            )
            launch = self.review_fields(page)
            self.assertNotEqual(launch, fields)
            wrong = launch | {"type.year": "float"}
            self.assertEqual(request(host, wrong, path="/open", Origin=origin)[0], 400)
            correct = launch | {"type.x": "float"}
            self.assertEqual(
                request(host, correct, path="/open", Origin=origin)[0], 403
            )
            self.assertEqual(imports.read_text(), "x")

    def test_package_change_between_inspection_and_launch_requires_fresh_review(self):
        source = self.compiled_package()
        with self.launch("web", "--no-open", "rates.math.sqrt") as host:
            origin = f"http://{host}"
            fields = self.review_fields(request(host)[2])
            status, _, page = request(host, fields, path="/inspect", Origin=origin)
            self.assertEqual(status, 200, page)
            launch = self.review_fields(page) | {"type.x": "float"}
            pending = self.review_fields(request(host)[2])
            source.write_text(
                source.read_text() + 'raise RuntimeError("private-canary")\n'
            )
            for path, body in (("/inspect", pending), ("/open", launch)):
                with self.subTest(path=path):
                    status, _, message = request(host, body, path=path, Origin=origin)
                    self.assertEqual(status, 409)
                    self.assertIn("changed", message)
                    self.assertNotIn("private-canary", message)
                    self.assertEqual(
                        request(host, body, path=path, Origin=origin)[0], 403
                    )
            self.assertEqual((self.root / "imports").read_text(), "x")

    def test_colorsys_channels_and_tuple_result(self):
        result = self.form(
            "colorsys.rgb_to_hsv",
            {"r": "1", "g": "0", "b": "0"},
            "--type",
            "r=float",
            "--type",
            "g=float",
            "--type",
            "b=float",
        )
        self.assertEqual(result, [0.0, 1.0, 1.0])

    def parcel(self):
        package = self.root / "parcel"
        package.mkdir()
        (package / "__init__.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "from .pricing import cost as quote\n"
        )
        (package / "pricing.py").write_text('''
from pathlib import Path

def cost(weight):
    """Estimate <parcel> cost."""
    with Path("calls").open("a") as log:
        log.write("x")
    return weight * 1.25
''')
        (self.root / "sibling.py").write_text("def private_to_sibling(): pass\n")

    def test_browsing_reexport_search_and_child_stays_in_selected_package(self):
        self.parcel()
        description = json.loads(
            self.command("library", "parcel.quote", "--json", expected=0)
        )
        self.assertEqual(description["function"], "quote")
        self.assertEqual(description["callables"][0]["origin"], "parcel.pricing.cost")
        with self.launch(
            "web", "--no-open", "parcel", "--library-root", str(self.root)
        ) as host:
            for headers in (
                {"Host": "foreign.example"},
                {"Origin": "https://foreign.example"},
            ):
                self.assertEqual(request(host, **headers)[0], 403)
            page = request(host)[2]
            self.assertIn("parcel.quote", page)
            self.assertIn("parcel.pricing.cost", page)
            self.assertIn("&lt;parcel&gt;", page)
            self.assertIn("/module/parcel.pricing", page)
            self.assertNotIn("_hug_csrf", page)
            self.assertIn("parcel.quote", request(host, path="/?q=QuOtE")[2])
            self.assertNotIn("parcel.quote", request(host, path="/?q=unknown")[2])
            self.assertEqual(request(host, path="/module/parcel.pricing")[0], 200)
            self.assertEqual(request(host, path="/module/sibling")[0], 404)
            self.assertEqual(request(host, {"weight": 10})[0], 405)
        self.assertFalse((self.root / "imported").exists())
        result = self.form(
            "parcel.quote",
            {"weight": "10"},
            "--library-root",
            str(self.root),
            "--type",
            "weight=float",
        )
        self.assertEqual(result, 12.5)
        self.assertTrue((self.root / "imported").exists())
        self.assertEqual((self.root / "calls").read_text(), "x")

    def test_typo_or_missing_trust_never_imports_the_package(self):
        self.parcel()
        for args in (
            ("parcel.qupte",),
            ("parcel.qupte", "--trust-library"),
            ("parcel.quote", "--type", "weight=float"),
            ("parcel.quote", "--trust-library", "--type", "weight=arbitrary()"),
            ("parcel", "--trust-library"),
        ):
            with self.subTest(args=args):
                self.command("web", "--no-open", *args)
                self.assertFalse((self.root / "imported").exists())

    def test_browser_trust_binds_one_review_without_submitting(self):
        self.parcel()
        with self.launch("web", "--no-open", "parcel.quote") as host:

            def review():
                page = request(host)[2]
                return re.search(r'name="review" value="([a-f0-9]+)"', page)[1]

            origin = f"http://{host}"
            fields = {"review": review(), "type.weight": "float"}
            for headers in (
                {},
                {"Origin": "null"},
                {"Origin": "https://example.com"},
                {"Origin": origin, "Host": "example.com"},
            ):
                self.assertEqual(request(host, fields, path="/open", **headers)[0], 403)
            denied = fields | {"target": "parcel.pricing.cost"}
            self.assertEqual(request(host, denied, path="/open", Origin=origin)[0], 403)
            self.assertFalse((self.root / "imported").exists())
            status, _, page = request(host, fields, path="/open", Origin=origin)
            self.assertEqual(status, 200, page)
            self.assertEqual(request(host, fields, path="/open", Origin=origin)[0], 403)
            form_host = re.search(r'href="http://(127.0.0.1:\d+)/"', page)[1]
            self.assertIn('name="weight"', request(form_host)[2])
            self.assertTrue((self.root / "imported").exists())
            self.assertFalse((self.root / "calls").exists())
            fresh = review()
            (self.root / "parcel" / "pricing.py").write_text(
                "def cost(weight): return 0\n"
            )
            status, _, _ = request(
                host, fields | {"review": fresh}, path="/open", Origin=origin
            )
            self.assertEqual(status, 409)
        with self.assertRaises(OSError):
            request(form_host)

    def test_import_output_cannot_supply_the_form_address_or_block_launch(self):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            wrong = f"127.0.0.1:{reserved.getsockname()[1]}"
            (self.root / "noisy.py").write_text(
                f"""import os
print("http://{wrong}/", flush=True)
os.write(1, b"startup-canary" * 10000)

def twice(value: int):
    print("result-canary" * 10000, flush=True)
    return value * 2
"""
            )
            with self.launch("web", "--no-open", "noisy.twice") as host:
                catalog = request(host)[2]
                review = re.search(r'name="review" value="([a-f0-9]+)"', catalog)[1]
                status, _, ready = request(
                    host, {"review": review}, path="/open", Origin=f"http://{host}"
                )
                self.assertEqual(status, 200)
                self.assertNotIn(wrong, ready)
                self.assertNotIn("startup-canary", ready)
                form_host = re.search(r'href="http://(127.0.0.1:\d+)/"', ready)[1]
                status, cookie, html = request(form_host)
                self.assertEqual(status, 200)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
                status, _, result = request(
                    form_host,
                    {"_hug_csrf": token, "value": "21"},
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, 200)
                self.assertIn('id="hug-result">42</pre>', result)
                self.assertNotIn("result-canary", result)

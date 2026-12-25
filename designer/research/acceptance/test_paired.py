"""Build a print studio quote and page together. Execute only known local code."""

import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import HUG, RUNTIME, SUFFIX, api, request, server

SIGNATURE = {
    "path": "pricing.py",
    "name": "quote_prints",
    "fields": [
        {
            "name": "copies",
            "kind": "int",
            "nullable": False,
            "initial": {"kind": "required"},
        },
        {
            "name": "paper",
            "kind": "str",
            "choices": ["smooth", "cotton"],
            "nullable": False,
            "initial": {"kind": "value", "value": "smooth"},
        },
        {
            "name": "framed",
            "kind": "bool",
            "nullable": False,
            "initial": {"kind": "value", "value": "false"},
        },
    ],
    "result": "str",
}
PAGE = {
    "path": "app.py",
    "name": "estimate",
    "route": "/prints",
    "heading": "Estimate a print run",
}
STUB = b"""from typing import Literal


def quote_prints(
    *,
    copies: int,
    paper: Literal["smooth", "cotton"] = "smooth",
    framed: bool = False,
) -> str:
    raise NotImplementedError
"""
ENTRY = b"""import hug
from pricing import quote_prints


@hug.page("/prints")
def estimate():
    form = hug.form(quote_prints)
    return hug.column(
        hug.heading("Estimate a print run"),
        form,
    )
"""
WORKING = STUB.replace(
    b"    raise NotImplementedError\n",
    b"""    if not 1 <= copies <= 50:
        return "Choose 1 to 50 prints."
    stock = {"smooth": ("lot-canary-S", 9), "cotton": ("lot-canary-C", 15)}
    _lot, price = stock[paper]
    return f"USD {copies * (price + (12 if framed else 0))}"
""",
)
WORKER = Path(RUNTIME).with_name("hug" + SUFFIX)
UPDATED = ENTRY.replace(
    b"hug.form(quote_prints)", b'hug.form(quote_prints, button="Estimate")'
)


class PrintStudio(unittest.TestCase):
    def setUp(self):
        self.temp = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Print studio "))
        )
        self.root = self.temp / "project"
        self.root.mkdir()
        self.url = self.enterContext(
            server(self.root, HUG, "design", "--no-open", python=sys.executable)
        )
        self.assertEqual(api(self.url, "project")["targets"], [])

    def propose(self, mode="review", *, signature=SIGNATURE, page=PAGE, **kwargs):
        return api(
            self.url, "stub", mode=mode, signature=signature, page=page, **kwargs
        )

    def files(self):
        return {
            p.name: p.read_bytes() if p.is_file() else None for p in self.root.iterdir()
        }

    def create(self):
        review = self.propose()
        self.assertEqual(self.files(), {})
        saved = self.propose("save", digest=review["digest"], acknowledged=True)
        self.assertEqual(self.files(), {"pricing.py": STUB, "app.py": ENTRY})
        self.assertFalse(saved["redo"])
        self.assertEqual(saved["body_line"], 10)
        self.assertNotEqual(saved["target"], saved["function_target"])
        return saved

    def test_review_covers_every_byte_and_the_public_entry(self):
        preview = self.propose("preview")
        self.assertEqual(preview["source"].encode(), STUB)
        self.assertEqual(preview["page_file"], "app.py")
        self.assertNotIn("digest", preview)
        self.assertIn(PAGE["heading"], preview["html"])
        for tag in ("<form", "<script", "_hug_csrf"):
            self.assertNotIn(tag, preview["html"])
        review = self.propose()
        self.assertEqual(preview["html"], review["html"])
        warnings = "\n".join(review["review"])
        for term in (
            "NotImplementedError",
            "from typing import Literal",
            "import hug",
            "from pricing import quote_prints",
            "GET and POST /prints",
            "No access provider",
            "copies",
            "paper",
            "framed",
        ):
            self.assertIn(term, warnings)
        self.assertEqual([f["path"] for f in review["files"]], ["pricing.py", "app.py"])
        for item, expected in zip(review["files"], (STUB, ENTRY)):
            added = "".join(
                line[1:]
                for line in item["diff"].splitlines(keepends=True)
                if line.startswith("+") and not line.startswith("+++")
            )
            self.assertEqual(added.encode(), expected)
        for change in (
            {"acknowledged": False},
            {"page": PAGE | {"route": "/orders"}},
            {"signature": SIGNATURE | {"result": "float"}},
            {"page": None},
        ):
            self.propose(
                "save",
                status=409,
                digest=review["digest"],
                **({"acknowledged": True} | change),
            )
            self.assertEqual(self.files(), {})

    def test_public_quote_after_hand_implementation_and_visual_edit(self):
        saved = self.create()
        target = saved["target"]
        initial = api(self.url, "open", target=target)
        function = api(self.url, "open", target=saved["function_target"])
        self.assertEqual(function["name"], "quote_prints")
        self.assertEqual(initial["page"]["route"], "/prints")
        undo = api(self.url, "reverse", token=saved["reverse"])
        # Leave an editor buffer on disk midway through replacing the placeholder.
        broken = STUB.partition(b"    raise")[0] + b"    if:\n"
        source = self.root / "pricing.py"
        source.write_bytes(broken)
        api(
            self.url,
            "reverse",
            token=saved["reverse"],
            digest=undo["digest"],
            acknowledged=True,
            status=409,
        )
        self.assertEqual(self.files(), {"pricing.py": broken, "app.py": ENTRY})
        marker = b'\nfrom pathlib import Path\nPath("imported").touch()\n'
        source.write_bytes(WORKING + marker)
        api(self.url, "reverse", token=saved["reverse"], status=409)
        reopened = api(self.url, "open", target=target)
        self.assertNotEqual(reopened["revision"], initial["revision"])
        self.assertNotIn("lot-canary", reopened["html"])
        draft = {
            "target": target,
            "revision": reopened["revision"],
            "edits": [{"op": "button", "path": [1], "value": "Estimate"}],
        }
        review = api(self.url, "layout", mode="review", **draft)
        self.assertNotIn("lot-canary", review["diff"])
        api(self.url, "layout", mode="save", digest=review["digest"], **draft)
        self.assertEqual(
            self.files(), {"pricing.py": WORKING + marker, "app.py": UPDATED}
        )
        source.write_bytes(WORKING)
        self.assertEqual(self.files(), {"pricing.py": WORKING, "app.py": UPDATED})
        with server(self.root, WORKER, "dev", "app.py", python=RUNTIME) as app:
            request(app, status=404)
            html, cookie = request(app, "/prints")
            self.assertIn(PAGE["heading"], html)
            self.assertIn(">Estimate</button>", html)
            self.assertIn('value="smooth" selected', html)
            self.assertNotIn("lot-canary", html)
            fields = dict(re.findall(r'name="(_hug_\w+)" value="([^"]+)"', html))
            self.assertEqual(fields["_hug_form"], "quote_prints")
            body = fields | {"copies": "2", "paper": "smooth"}
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            denied, _ = request(app, "/prints", urlencode(body), headers, 403)
            self.assertNotIn("USD", denied)
            headers["Cookie"] = cookie.split(";")[0]
            for invalid in ({"copies": "two"}, {"paper": "metal"}, {"_lot": "spoofed"}):
                failed, _ = request(
                    app, "/prints", urlencode(body | invalid), headers, 400
                )
                self.assertNotIn("USD", failed)
                self.assertNotIn("lot-canary", failed)
            for values, result in (
                ({}, "USD 18"),
                ({"paper": "cotton", "framed": "true"}, "USD 54"),
                ({"copies": "51"}, "Choose 1 to 50 prints."),
            ):
                request(app, "/prints", urlencode(body | values), headers, 303)
                markup, _ = request(app, "/prints", headers=headers)
                self.assertIn(result, markup)
                self.assertNotIn("lot-canary", markup)
                self.assertNotIn("_lot", markup)

    def test_reversal_tracks_both_files_and_retires_after_a_second_consumer(self):
        saved = self.create()
        result = saved
        for removing in (True, False):
            token = result["reverse"]
            plan = api(self.url, "reverse", token=token)
            order = ["app.py", "pricing.py"] if removing else ["pricing.py", "app.py"]
            self.assertEqual([f["path"] for f in plan["files"]], order)
            result = api(
                self.url,
                "reverse",
                token=token,
                digest=plan["digest"],
                acknowledged=True,
            )
            api(self.url, "reverse", token=token, status=409)
            self.assertEqual(result["redo"], removing)
            self.assertEqual(
                self.files(), {} if removing else {"pricing.py": STUB, "app.py": ENTRY}
            )
            for key in ("target", "function_target"):
                self.assertEqual(result[key], None if removing else saved[key])
                api(
                    self.url, "open", target=saved[key], status=409 if removing else 200
                )
        client = b"from pricing import quote_prints\n"
        (self.root / "reports.py").write_bytes(client)
        api(self.url, "reverse", token=result["reverse"], status=409)
        self.assertEqual(
            self.files(), {"pricing.py": STUB, "app.py": ENTRY, "reports.py": client}
        )

    def test_new_module_or_companion_invalidates_review_before_writing_either_file(
        self,
    ):
        for name in ("app.py", "pricing.py", "pricing.hug.toml", "reports.py"):
            approved = self.propose()["digest"]
            other = self.root / name
            other.write_bytes(b"# Other editor's work\n")
            self.propose("save", digest=approved, acknowledged=True, status=409)
            self.assertEqual(self.files(), {name: b"# Other editor's work\n"})
            other.rename(self.temp / name)

    def test_interruption_marker_blocks_writes_and_launch_without_trusting_its_contents(
        self,
    ):
        folder = self.root / ".guibuilder-123456789012345678901234567890ab.recovery"
        record = folder / "review.json"
        fake = b"invalid-manifest-canary"
        approved = self.propose()["digest"]
        folder.mkdir()
        record.write_bytes(fake)
        state = api(self.url, "project")
        self.assertEqual(state["recovery"], [folder.name])
        self.assertNotIn(fake.decode(), str(state))
        message = self.propose("save", digest=approved, acknowledged=True, status=409)
        self.assertIn("interrupted", message)
        self.assertEqual(self.files(), {folder.name: None})
        backup = self.temp / "synthetic"
        folder.rename(backup)
        saved = self.create()
        page = api(self.url, "open", target=saved["target"])
        choice = {"target": saved["target"], "revision": page["revision"]}
        approval = api(self.url, "runreview", **choice)["approval"]
        backup.rename(folder)
        blocked = api(
            self.url, "run", **choice, approval=approval, trust=True, status=409
        )
        self.assertIn("interrupted", blocked)
        self.assertFalse(api(self.url, "runstatus")["running"])
        self.assertEqual(record.read_bytes(), fake)
        self.assertEqual(
            self.files(), {folder.name: None, "pricing.py": STUB, "app.py": ENTRY}
        )


if __name__ == "__main__":
    unittest.main()

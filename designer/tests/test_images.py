"""Author a local image without loading it or granting the page's access policy to it."""

import json
import os
import sys
import unittest
from base64 import b64decode
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_actor_runtime import AUTH, PROVIDER
from test_runtime import HUG, Project, api, server

# Same two-by-two PNG as examples/image_tool/file.py. No image package is needed.
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII="
)
MOUNT = b'hug.assets("/assets", directory="assets")'
GALLERY = b'hug.assets(prefix="/gallery/media", directory="photos-canary")'
APP = (
    b"""import hug
from auth import identify

"""
    + MOUNT
    + b"\n"
    + GALLERY
    + b"""


# Keep the account check and all existing Python.
@hug.page("/library", provide={"_actor": identify})
def library(*, _actor):
    return hug.column(
        hug.heading("Library"),
    )
"""
)
ALT = "Return slot beside the café"
DESK = "/assets/desk.png"
IMAGE = {"kind": "image", "path": DESK, "alt": ALT}
INSERT = {"kind": "insert", "component": IMAGE, "parent": [], "index": 1}
CHANGE = {
    "kind": "set_image",
    "path": [1],
    "image_path": "/gallery/media/line.png",
    "alt": "",
}
CALL = 'hug.image("/assets/desk.png", alt="Return slot beside the café")'.encode()
ADDED = APP.replace(
    b'        hug.heading("Library"),\n',
    b'        hug.heading("Library"),\n        ' + CALL + b",\n",
)
CHANGED = ADDED.replace(CALL, b'hug.image("/gallery/media/line.png", alt="")')


class Library(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(APP)
        self.auth = self.project / "auth.py"
        self.auth.write_bytes(AUTH)
        self.imported = self.project / "imported"

    def editor(self):
        return self.enterContext(
            server(self.project, HUG, "design", ".", "--no-open", python=sys.executable)
        )


class ImageAPI(Library):
    def select(self, url):
        items = api(url, "project")["targets"]
        [target] = [i for i, t in enumerate(items) if t["name"] == "library"]
        opened = api(url, "open", target=target)
        return opened, {"target": target, "revision": opened["revision"]}

    def test_mount_proof_and_untrusted_paths(self):
        url = self.editor()
        opened, page = self.select(url)
        self.assertEqual(opened["asset_prefixes"], ["/assets", "/gallery/media"])
        self.assertNotIn("canary", json.dumps(opened))
        self.assertEqual(opened["actor"]["name"], PROVIDER["name"])
        for value in [
            "/missing/desk.png",
            "/assets2/desk.png",
            "/assets/../desk.png",
            "/assets/desk.svg",
            "/assets/desk.png?copy=1",
            "https://example.invalid/desk.png",
            "//example.invalid/desk.png",
        ]:
            with self.subTest(value=value):
                op = INSERT | {"component": IMAGE | {"path": value}}
                api(url, "manage", mode="review", status=409, operation=op, **page)
        for alt in ["  ", "two\nlines", "other\u202ename"]:
            op = INSERT | {"component": IMAGE | {"alt": alt}}
            api(url, "manage", mode="review", status=409, operation=op, **page)
        for declaration in [
            b"",
            b'hug.assets("/assets",directory=lookup())',
            b'if enabled: hug.assets("/assets",directory="assets")',
            MOUNT + b'\nhug.assets("/assets/sub",directory="other")',
        ]:
            with self.subTest(declaration=declaration):
                source = APP.replace(MOUNT + b"\n" + GALLERY, declaration)
                self.source.write_bytes(source)
                opened, page = self.select(url)
                self.assertFalse(opened.get("asset_prefixes"))
                api(url, "manage", mode="review", operation=INSERT, status=409, **page)
                self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.auth, self.source])

    def test_guard_and_mount_are_rechecked_before_saving(self):
        # Neither asset directory exists. A preview must not inspect one.
        url = self.editor()
        _, page = self.select(url)
        draft = page | {"operation": INSERT}
        preview = api(url, "manage", mode="preview", **draft)
        review = api(url, "manage", mode="review", **draft)
        self.assertEqual(preview["html"], review["html"])
        self.assertIn("Image placeholder", review["html"])
        self.assertIn(ALT, review["html"])
        self.assertNotIn("<img", review["html"])
        self.assertIn("does not protect the asset mount /assets", str(review["review"]))
        self.assertNotIn("canary", json.dumps(review))
        save = draft | {
            "mode": "save",
            "digest": review["digest"],
            "acknowledged": True,
        }
        self.auth.write_bytes(AUTH + b"\n# Provider changed externally\n")
        api(url, "manage", status=409, **save)
        self.assertEqual(self.source.read_bytes(), APP)
        self.auth.write_bytes(AUTH)
        self.source.write_bytes(ADDED)
        _, page = self.select(url)
        bad = CHANGE | {"image_path": "/unknown/desk.png"}
        api(url, "manage", mode="review", status=409, operation=bad, **page)
        draft = page | {"operation": CHANGE}
        review = api(url, "manage", mode="review", **draft)
        self.assertIn("decorative", str(review["review"]))
        self.assertIn(
            "does not protect the asset mount /gallery/media", str(review["review"])
        )
        external = ADDED.replace(GALLERY, b"# Hand edit removed this mount")
        self.source.write_bytes(external)
        api(
            url,
            "manage",
            mode="save",
            status=409,
            acknowledged=True,
            digest=review["digest"],
            **draft,
        )
        self.assertEqual(self.source.read_bytes(), external)
        self.assertEqual(self.auth.read_bytes(), AUTH)
        self.assertCountEqual(self.project.iterdir(), [self.auth, self.source])


class ImageEditor(Library):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def open_library(self):
        self.requests = []
        p = self.page = self.browser.new_page()
        self.addCleanup(p.close)
        p.set_default_timeout(5000)
        editor = self.editor().geturl()
        logo = urljoin(editor, "/logo.png")
        p.on(
            "request",
            lambda r: (
                self.requests.append(r.url)
                if (r.resource_type == "image" and r.url != logo)
                or "/assets/" in r.url
                or "/gallery/media/" in r.url
                else None
            ),
        )
        self.dialog = p.get_by_role("dialog")
        self.preview = p.frame_locator("#preview")
        p.goto(editor)
        self.dialog.get_by_role("button", name="library").click()
        return p

    def start(self):
        p = self.open_library()
        self.preview.locator("h1").click()
        p.get_by_role("button", name="Insert component").click()
        return self.dialog.get_by_role("combobox", name="Component", exact=True)

    def test_a_folder_alone_cannot_offer_an_image(self):
        self.source.write_bytes(APP.replace(MOUNT + b"\n" + GALLERY, b""))
        (self.project / "assets").mkdir()
        choices = self.start()
        expect(choices).to_be_visible()
        expect(choices.locator('option[value="image"]')).to_have_count(0)
        self.assertFalse(self.imported.exists())
        self.assertEqual(self.requests, [])

    def test_protected_attached_draft_needs_no_file_at_design_time(self):
        p = self.open_library()
        p.get_by_role("button", name="Manage page").click()
        panel = self.dialog
        panel.get_by_role("button", name="Add page to this file").click()
        panel.get_by_label("Page access").select_option(index=1)
        panel.get_by_role("button", name="Create draft").click()
        p.locator("#palette-filter").fill("image")
        p.get_by_role("button", name="Add image", exact=True).press("Enter")
        panel.get_by_label("Asset mount").select_option("/assets")
        panel.get_by_label("Image file").fill("desk.png")
        panel.get_by_label("Text alternative").fill("Old description")
        panel.get_by_role("button", name="Add image").press("Enter")
        expect(self.preview.get_by_text("Old description", exact=True)).to_be_visible()
        p.get_by_role("button", name="Edit image").click()
        panel.get_by_label("Text alternative").fill(ALT)
        panel.get_by_role("button", name="Apply image").press("Enter")
        expect(self.preview.get_by_text(ALT, exact=True)).to_be_visible()
        expect(self.preview.locator("img")).to_have_count(0)
        p.keyboard.press("Control+s")
        expect(panel.locator("pre")).to_contain_text(CALL.decode())
        expect(panel.locator("pre")).to_contain_text('provide={"_actor": identify}')
        expect(panel.locator(".review-block")).to_contain_text(
            "does not protect the asset mount /assets"
        )
        self.assertEqual(self.source.read_bytes(), APP)
        panel.locator(".ack input").check()
        panel.get_by_role("button", name="Save changes").click()
        expect(p.locator("#status")).to_have_text("Saved")
        expect(self.preview.get_by_text(ALT, exact=True)).to_be_visible()
        source = self.source.read_bytes()
        self.assertTrue(source.startswith(APP))
        self.assertIn(CALL, source)
        self.assertNotIn(b"Old description", source)
        self.assertEqual(self.auth.read_bytes(), AUTH)
        self.assertCountEqual(self.project.iterdir(), [self.auth, self.source])
        self.assertEqual(self.requests, [])

    def approve(self, before, after, description):
        expect(self.dialog.locator(".review-block")).to_contain_text(
            "does not protect the asset mount"
        )
        expect(self.dialog.locator(".proposed-file pre")).to_contain_text(description)
        proposed = self.dialog.frame_locator("iframe")
        expect(proposed.get_by_text("Image placeholder", exact=True)).to_be_visible()
        expect(proposed.locator("img")).to_have_count(0)
        save = self.dialog.get_by_role("button", name="Save page change")
        expect(save).to_be_disabled()
        self.assertEqual(self.source.read_bytes(), before)
        acknowledgement = self.dialog.locator(".ack input")
        expect(acknowledgement).to_be_in_viewport(ratio=1)
        acknowledgement.check()
        save.press("Enter")
        expect(self.dialog).to_be_hidden()
        self.assertEqual(self.source.read_bytes(), after)
        self.assertEqual(self.auth.read_bytes(), AUTH)
        expect(self.preview.locator("img")).to_have_count(0)
        self.assertFalse(self.imported.exists())
        self.assertEqual(self.requests, [])

    def test_inert_insert_decorative_edit_and_trusted_image(self):
        for folder, name in (("assets", "desk.png"), ("photos-canary", "line.png")):
            asset = self.project / folder / name
            asset.parent.mkdir()
            asset.write_bytes(PNG)
        self.start().select_option("image")
        p = self.page
        panel = self.dialog
        mount = panel.get_by_label("Asset mount")
        file = panel.get_by_label("Image file")
        alt = panel.get_by_label("Text alternative")
        decoration = panel.get_by_role("checkbox", name="Decorative image")
        review = panel.get_by_role("button", name="Review insertion")
        mount.select_option("/assets")
        expect(decoration).not_to_be_checked()
        expect(review).to_be_disabled()
        file.fill("desk.png")
        expect(review).to_be_disabled()
        alt.fill(ALT)
        review.press("Enter")
        self.approve(APP, ADDED, CALL.decode())
        self.preview.get_by_text(ALT, exact=True).click()
        p.get_by_role("button", name="Edit image").click()
        review = panel.get_by_role("button", name="Review image")
        expect(file).to_have_value("desk.png")
        expect(alt).to_have_value(ALT)
        expect(review).to_be_disabled()
        mount.select_option("/gallery/media")
        file.fill("line.png")
        alt.fill("")
        expect(review).to_be_disabled()
        decoration.press("Space")
        expect(alt).to_be_disabled()
        review.press("Enter")
        self.approve(ADDED, CHANGED, 'hug.image("/gallery/media/line.png", alt="")')
        expect(self.preview.get_by_text("Decorative image", exact=True)).to_be_visible()
        p.locator("#reverse").click()
        panel.locator(".ack input").check()
        panel.get_by_role("button", name="Undo page change").press("Enter")
        expect(panel).to_be_hidden()
        expect(self.preview.get_by_text(ALT, exact=True)).to_be_visible()
        self.assertEqual(self.source.read_bytes(), ADDED)
        p.locator("#run").click()
        trust = panel.get_by_role("button", name="Trust and run")
        expect(trust).to_be_visible()
        self.assertFalse(self.imported.exists())
        self.assertEqual(self.requests, [])
        trust.click()
        link = panel.get_by_role("link", name="Open running app")
        expect(link).to_be_visible()
        address = link.get_attribute("href")
        url = urlsplit(address)
        self.assertEqual(
            (url.scheme, url.hostname, url.path), ("http", "127.0.0.1", "/library")
        )
        self.assertTrue(self.imported.exists())
        self.assertEqual(p.context.request.get(address).status, 403)
        # A denied visitor can still fetch the mounted public image.
        response = p.context.request.get(urljoin(address, DESK))
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body(), PNG)
        app = self.browser.new_page(extra_http_headers={"Authorization": "test writer"})
        self.addCleanup(app.close)
        self.assertEqual(app.goto(address).status, 200)
        image = app.get_by_role("img", name=ALT)
        expect(image).to_have_attribute("src", DESK)
        self.assertEqual(image.evaluate("node=>node.naturalWidth"), 2)
        self.assertEqual(self.requests, [])
        app.close()
        panel.get_by_role("button", name="Stop app").click()
        expect(p.locator("#run")).to_have_text("Run locally")


if __name__ == "__main__":
    unittest.main()

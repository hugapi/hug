"""Composed image references stay within explicit public asset mounts."""

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

import hug
from test_runtime import FIXTURE, request, server

APP = """
import hug

hug.assets("/assets", directory="public")

@hug.get("/api/desk.png")
def report():
    return "ordinary endpoint"

@hug.page("/")
def library():
    return hug.column(
        hug.image("/assets/desk.png", alt='The "Returns" slot & <desk>'),
        hug.image("/assets/divider.png", alt=""),
    )

@hug.page("/choose")
def choose(path: str, description: str = "Cover"):
    return hug.image(path, alt=description)
"""


class PageImages(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def start(self, source=APP):
        (self.root / "public").mkdir()
        (self.root / "app.py").write_text(source, encoding="utf-8")
        return self.enterContext(server(self.root, "app.py", dev=True))

    def test_alt_requires_an_explicit_choice(self):
        with self.assertRaises(TypeError):
            hug.image("/assets/desk.png")
        with self.assertRaises(TypeError):
            hug.image("/assets/desk.png", "Cover")
        with self.assertRaises(TypeError):
            hug.image(Path("public/desk.png"), alt="Cover")
        for alt in (None, 123, " ", "two\nlines", "tab\there", "a\u202eb"):
            with self.subTest(alt=alt), self.assertRaises((TypeError, ValueError)):
                hug.image("/assets/desk.png", alt=alt)

    def test_alt_is_text_and_missing_asset_is_an_independent_404(self):
        host = self.start()
        status, _, body = request(host)
        self.assertEqual(status, 200)
        self.assertEqual(body.count("<img "), 2)
        self.assertIn('alt="The &quot;Returns&quot; slot &amp; &lt;desk&gt;"', body)
        self.assertIn('alt=""', body)
        self.assertEqual(request(host, path="/assets/desk.png")[0], 404)

    def test_an_image_reference_cannot_publish_a_directory(self):
        assets = self.root / "assets"
        assets.mkdir()
        (assets / "desk.png").write_text("unpublished", encoding="utf-8")
        source = APP.replace('hug.assets("/assets", directory="public")', "")
        host = self.start(source)
        self.assertEqual(request(host)[0], 500)
        self.assertEqual(request(host, path="/assets/desk.png")[0], 404)

    def test_runtime_checks_the_resolved_path_including_mount_boundaries(self):
        host = self.start()
        for path in (
            "/assets/north_desk/return-slot.v2.PNG",
            "/assets/art.gif",
            "/assets/desk.jpeg",
            "/assets/desk.jpg",
            "/assets/thumb.webp",
        ):
            with self.subTest(path=path):
                url = "/choose?" + urlencode({"path": path, "description": "Café 📚"})
                status, _, body = request(host, path=url)
                self.assertEqual(status, 200)
                self.assertIn(f'src="{path}"', body)
                self.assertIn('alt="Café 📚"', body)
        for path in (
            "/api/desk.png",
            "/assets2/desk.png",
            "/public/desk.png",
            "assets/desk.png",
            "//example.org/desk.png",
            "https://example.org/desk.png",
            "data:image/png;base64,AAA",
            "/assets/foo.svg",
            "/assets/site.css",
            "/assets/x.png?name=1",
            "/assets/x.png#detail",
            "/assets//desk.png",
            "/assets/.private/x.png",
            "/assets/../x.png",
            "/assets/%2e%2e/x.png",
            "/assets/{name}/x.png",
            "/assets/é.png",
            "/assets/name here.png",
            "/assets/dot./desk.png",
            "/assets/back\\slash.png",
        ):
            with self.subTest(path=path):
                url = "/choose?" + urlencode({"path": path})
                status, _, body = request(host, path=url)
                self.assertEqual(status, 500)
                self.assertNotIn("<img", body)

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "install hug[templates]")
    def test_blog_photo_recipe_uses_the_existing_mount_and_links_to_home(self):
        blog = self.root / "journal"
        shutil.copytree(FIXTURE.parents[1] / "blog", blog)
        guide = (blog / "README.md").read_text(encoding="utf-8")
        (recipe,) = [
            block.split("```")[0]
            for block in guide.split("```python\n")[1:]
            if "def photo()" in block
        ]
        with (blog / "blog.py").open("a", encoding="utf-8") as source:
            source.write("\n\n" + recipe)
        host = self.enterContext(server(self.root, "journal/blog.py", dev=True))
        status, _, page = request(host, path="/photo")
        self.assertEqual(status, 200)
        self.assertIn('src="/assets/inlet.jpg"', page)
        self.assertIn('href="/">Back to the journal', page)
        self.assertIn("Notes from the inlet", request(host)[2])

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "install hug[templates]")
    def test_link_from_public_image_does_not_grant_template_access(self):
        (self.root / "templates").mkdir()
        (self.root / "templates" / "details.html").write_text(
            "<p>{{ note }}</p>", encoding="utf-8"
        )
        source = (
            APP
            + """
from pathlib import Path

def curator(request):
    if request.authorization != "Demo curator":
        raise PermissionError
    return "curator"

@hug.page("/details", template="details.html", provide={"_actor": curator})
def details(*, _actor):
    Path("viewed").touch()
    return {"note": f"Private note for {_actor}"}

@hug.page("/preview")
def preview():
    return hug.column(
        hug.image("/assets/desk.png", alt="Library desk"),
        hug.link("Read notes", "/details"),
    )
"""
        )
        host = self.start(source)
        status, _, preview = request(host, path="/preview")
        self.assertEqual(status, 200)
        self.assertIn('href="/details">Read notes', preview)
        self.assertNotIn("Private note", preview)
        self.assertEqual(request(host, path="/details")[0], 403)
        self.assertFalse((self.root / "viewed").exists())
        status, _, notes = request(host, path="/details", Authorization="Demo curator")
        self.assertEqual(status, 200)
        self.assertIn("Private note for curator", notes)
        self.assertTrue((self.root / "viewed").exists())

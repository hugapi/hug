"""Exercise authored HTML and changes to the shared template from another cwd."""

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from test_runtime import FIXTURE, request, server


class Website(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = self.root / "web"
        self.app.mkdir()
        self.script = self.app / "site.py"

    def test_plain_text_and_trusted_markup(self):
        self.script.write_text(
            "import hug\n"
            "@hug.page('/')\ndef home(): return '<em>text</em>'\n"
            "@hug.page('/about')\ndef about(): return hug.html('<em>author</em>')\n"
        )
        with server(self.root, "web/site.py", dev=True) as host:
            self.assertIn("&lt;em&gt;text&lt;/em&gt;", request(host)[2])
            self.assertIn("<em>author</em>", request(host, path="/about")[2])

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "requires hug[templates]")
    def test_shared_layout_escape_and_live_css(self):
        shutil.copy(FIXTURE.parents[1] / "timer/timer.py", self.script)
        with self.script.open("a") as f:
            f.write("""
@hug.page("/", template="home.html")
def home(title: str="Tools"):
    return {"title": title, "_hidden": "private-marker"}

@hug.page("/about", template="about.html")
def about():
    return {"title":"About"}

hug.assets("/assets",directory="assets")
""")
        templates = self.app / "templates"
        templates.mkdir()
        assets = self.app / "assets"
        assets.mkdir()
        css = assets / "site.css"
        css.write_text("body{color:navy}")
        base = templates / "base.html"
        base.write_text(
            '<nav><a href="/">Home</a> <a href="/about">About</a></nav>{% block content %}{% endblock %}'
        )
        for slug, body in (
            ("home", '<a href="/timer">Convert a duration</a>'),
            ("about", "Multiply minutes by 60."),
        ):
            (templates / f"{slug}.html").write_text(
                '{% extends "base.html" %}{% block content %}<h1>{{ title }}</h1>'
                + body
                + "{% endblock %}"
            )
        with server(self.root, "web/site.py", dev=True) as host:
            page = request(host, path="/?title=%3Cem%3Etest%3C%2Fem%3E")[2]
            self.assertIn("<h1>&lt;em&gt;test&lt;/em&gt;</h1>", page)
            self.assertNotIn("private-marker", page)
            self.assertIn('href="/timer"', page)
            self.assertIn('href="/"', request(host, path="/about")[2])
            self.assertEqual(request(host, path="/timer")[0], 200)
            self.assertEqual(request(host, path="/seconds?minutes=2")[2], "120")
            self.assertIn("navy", request(host, path="/assets/site.css")[2])
            css.write_text("body{color:teal}")
            self.assertIn("teal", request(host, path="/assets/site.css")[2])
            base.write_text("Updated " + base.read_text())
            for path in ("/", "/about"):
                self.assertIn("Updated", request(host, path=path)[2])
            base.write_text("{{ _hidden }}")
            self.assertEqual(request(host)[0], 500)
            self.assertNotIn("private-marker", request(host)[2])
            self.assertEqual(request(host, path="/templates/base.html")[0], 404)

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "requires hug[templates]")
    def test_template_uses_the_same_query_converters(self):
        self.script.write_text("""
from datetime import date
import hug

@hug.page("/", template="date.html")
def home(when: date, /):
    return {"year": when.year}
""")
        templates = self.app / "templates"
        templates.mkdir()
        (templates / "date.html").write_text("<p>{{ year }}</p>")
        with server(self.root, "web/site.py", dev=True) as host:
            self.assertEqual(request(host, path="/?when=2023-02-29")[0], 400)
            self.assertEqual(request(host, path="/?when=2024-02-29")[2], "<p>2024</p>")

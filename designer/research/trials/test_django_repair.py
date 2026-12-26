"""Local observer's rename exercise at two reference maintenance checkpoints."""

import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_edits import change_set, edit, write_files
from equivalent import EMAIL, call, files, params, read, serve, visit


def rename(source, rows):
    """Rename the input and keep Post.text. Leave one stale success target."""
    source = source.copy()
    source["posts/forms.py"] = f"""from django import forms

from .models import Post


class Message(forms.ModelForm):
    message = forms.CharField(widget=forms.Textarea(attrs={{"rows": {rows}}}))

    class Meta:
        model = Post
        fields = ("email", "message")

    def save(self, commit=True):
        self.instance.text = self.cleaned_data["message"]
        return super().save(commit=commit)
"""
    return source


class Repair(unittest.TestCase):
    def setUp(self):
        self.python = Path(os.environ["GUIBUILDER_DJANGO_PYTHON"])
        pw = self.enterContext(sync_playwright())
        self.browser = pw.chromium.launch()
        self.addCleanup(self.browser.close)

    def test_stale_success_target_after_rename(self):
        source = {p: data.decode() for p, data in files(True).items()}
        for step in range(1, 11):
            path, *pairs = change_set(True, step)
            for old, new in pairs:
                source[path] = edit(source[path], old, new)
            if step in (2, 10):
                with (
                    self.subTest(step=step),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    self.exercise(
                        Path(directory), rename(source, 5 if step == 2 else 7)
                    )

    def exercise(self, root, source):
        write_files(root, source)
        call(
            root,
            self.python,
            "-BE",
            "manage.py",
            "migrate",
            "--run-syncdb",
            "--noinput",
        )
        call(root, self.python, "-BE", "manage.py", "check")
        with ExitStack() as stack:
            url = stack.enter_context(serve(root, self.python, True))
            page = visit(stack, self.browser, url)
            form = params(page) | {"email": EMAIL, "message": "Original column"}
            post = page.request.post(url.geturl(), form=form, max_redirects=0)
            self.assertEqual(post.status, 303)
            # The redirect target fails after the commit. Do not replay the write.
            failed = page.request.get(url.geturl())
            self.assertEqual(failed.status, 500)
            self.assertNotIn("KeyError", failed.text())
            self.assertEqual(
                [r["text"] for r in read(root, self.python, True)["items"]],
                ["Original column"],
            )

        path = root / "posts/views.py"
        fixed = edit(source["posts/views.py"], 'fields["text"]', 'fields["message"]')
        path.write_bytes(fixed.encode())
        with ExitStack() as stack:
            url = stack.enter_context(serve(root, self.python, True))
            page = visit(stack, self.browser, url)
            expect(page.locator("tbody")).to_contain_text("Original column")
            email = page.get_by_label("Email")
            field = page.get_by_label("Message")
            email.fill(EMAIL)
            field.fill("   ")
            button = page.locator("form button")
            with page.expect_response(lambda r: r.request.method == "POST") as bad:
                button.press("Enter")
            self.assertEqual(bad.value.status, 400)
            expect(field).to_have_attribute("aria-invalid", "true")
            field.fill("New message")
            button.press("Enter")
            expect(page.locator("tbody")).to_contain_text("New message")
            expect(field).to_be_focused()
            expect(field).to_have_value("")
            expect(email).to_have_value(EMAIL)
            expect(page.locator('[aria-invalid="true"]')).to_have_count(0)
            self.assertNotIn(EMAIL, page.locator("tbody").inner_html())
            items = read(root, self.python, True)["items"]
            self.assertEqual(
                [row["text"] for row in items], ["New message", "Original column"]
            )


if __name__ == "__main__":
    unittest.main()

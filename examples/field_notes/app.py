"""A small, finite notebook."""

from pathlib import Path

import hug

hug.assets("/assets", directory="assets")

notes = {post.slug: post for post in hug.collection(Path(__file__).parent / "content")}


def posts():
    return notes.keys()


@hug.page("/", static=True)
def home():
    """Field notes."""
    links = "\n".join(
        f"- [{post.title}](/posts/{post.slug})" for post in notes.values()
    )
    return hug.markdown(f"# Field notes\n\n{links}")


@hug.page("/posts/{slug}", generate=posts)
def detail(slug: str):
    """From the shore · Field notes."""
    post = notes[slug]
    return hug.markdown(f"# {post.title}\n\n{post.body}\n\n[All notes](/)")

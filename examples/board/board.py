from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

import hug
from hug import store


@dataclass
class Post:
    _email: str
    text: str
    created: datetime


posts = store.sqlite("board.sqlite3").collection("posts", Post)


def create_post(
    email: Annotated[str, hug.Email()],
    text: Annotated[str, hug.NonEmpty()],
):
    """Share a message."""
    posts.add(Post(email, text, datetime.now(timezone.utc)))


def recent_posts(cursor: str | None = None, limit: int = 20):
    """Read public messages, newest first."""
    page = posts.recent(cursor=cursor, limit=limit)
    return hug.Page(page.items, next_cursor=page.next_cursor)


@hug.page("/")
def home():
    composer = hug.form(
        create_post,
        clear_on_success=["text"],
        focus_on_success="text",
    )
    return hug.column(
        hug.heading("Post board"),
        composer,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=20,
            refresh_on=composer.success,
            refresh_every=30,
        ),
    )

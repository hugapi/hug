from django.db import models


class Post(models.Model):
    email = models.EmailField()
    text = models.TextField()
    created = models.DateTimeField(auto_now_add=True)


def recent_posts(cursor=None, limit=20):
    posts = Post.objects.order_by("-pk")
    if cursor is not None:
        posts = posts.filter(pk__lt=cursor)
    rows = list(posts.values("pk", "created", "text")[: limit + 1])
    return {
        "items": [
            {"created": row["created"].isoformat(), "text": row["text"]}
            for row in rows[:limit]
        ],
        "next_cursor": rows[limit - 1]["pk"] if len(rows) > limit else None,
    }

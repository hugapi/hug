"""Apply a concrete resource edit in a disposable copy and check the wire contract."""

import json
from difflib import unified_diff

from cases import check


def add_author(app):
    edits = (
        [
            ("item: int, title: str):", "item: int, title: str, author: str):"),
            ("hug.Response(title,", "hug.Response(items[shelf, item],"),
        ]
        if app.native
        else [
            (
                "    response: Response,",
                "    author: Annotated[str, Body()],\n    response: Response,",
            ),
            (
                "title: Annotated[str, Body(embed=True)]",
                "title: Annotated[str, Body()], author: Annotated[str, Body()]",
            ),
        ]
    )
    edits.extend(
        [
            (
                "items[shelf, item] = title",
                'items[shelf, item] = {"title": title, "author": author}',
            ),
            ("return title", "return items[shelf, item]"),
        ]
    )
    source = app.source
    for before, after in edits:
        check(before in source, f"missing edit target {before}")
        source = source.replace(before, after)
    (app.cwd / "app.py").write_text(source)
    collection = "/shelves/1/items"
    item = collection + "/7"
    original = {"title": "seed", "author": "Sun"}
    updated = {"title": "tree", "author": "Moon"}
    with app.serve() as api:
        api.reject(collection, "author", {"item": 7, "title": "seed"})
        api.request(item, status=404)
        response, body = api.request(
            collection, "POST", {"item": 7, **original}, status=201
        )
        check(
            response.getheader("Location") == item and json.loads(body) == original,
            body,
        )
        api.get(item, original)
        _, body = api.request(item, "PUT", {"title": "oak"}, status=(400, 422))
        check(b"author" in body, body)
        api.get(item, original)
        _, body = api.request(item, "PUT", updated)
        check(json.loads(body) == updated, body)
        api.get(item, updated)
        api.request("/shelves/2/items/7", status=404)
        api.request(item, "DELETE", status=204)
        api.request(item, status=404)
    patch = list(
        unified_diff(
            app.source.splitlines(), source.splitlines(), "before", "after", lineterm=""
        )
    )
    return {
        "added": sum(line.startswith("+") for line in patch[2:]),
        "removed": sum(line.startswith("-") for line in patch[2:]),
        "diff": "\n".join(patch),
        "checks": "Required author, correction, create, read, replace, scope and delete passed",
    }

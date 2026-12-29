"""Validate a personal transaction. The browser owns the local journal."""

from typing import Annotated

import hug

routes = hug.Group()


@routes.post("/api/record")
def record(
    label: str,
    cents: Annotated[int, hug.Range(ge=-100000000, le=100000000)],
):
    if not label.strip() or not cents or abs(cents) > 100000000:
        return hug.Response(
            {"error": "Use a label and a non-zero amount up to a million dollars."},
            status=400,
        )
    return {"label": label.strip(), "cents": cents}


if __name__ == "__main__":
    import uvicorn

    from hug.surface.web import application

    uvicorn.run(
        application(routes, "site", host="127.0.0.1:8731"), host="127.0.0.1", port=8731
    )

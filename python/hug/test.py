"""Legacy HTTP test spelling, backed by the real in-process router."""

from functools import partial
from types import SimpleNamespace

from ._client import TestClient


def call(method, api_or_module, url, body=None, headers=None, params=None, **kwargs):
    options = {}
    if body is not None:
        options["content" if isinstance(body, (bytes, str)) else "json"] = body
    with TestClient(api_or_module) as client:
        response = client.request(
            method, url, headers=headers, params={**(params or {}), **kwargs}, **options
        )
    media = response.headers.get("content-type", "")
    data = response.content
    if data and "application/json" in media:
        data = response.json()
    elif media.startswith("text/"):
        data = response.text
    return SimpleNamespace(
        status=response.status_code,
        data=data,
        headers_dict=dict(response.headers.items()),
        content_type=media,
    )


get = partial(call, "GET")
post = partial(call, "POST")
put = partial(call, "PUT")
patch = partial(call, "PATCH")
delete = partial(call, "DELETE")

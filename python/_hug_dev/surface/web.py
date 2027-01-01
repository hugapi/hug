"""Build an offline static site from an explicit public document."""

import base64
import hashlib
import json
import re
from html import escape
from pathlib import Path

from . import load
from .branding import icon, token_asset


def build(source, output, *, trusted_modules=None):
    model = load(source / "surface.json")

    root = Path(__file__).parent
    files = {name: (root / name).read_bytes() for name in ("surface.css", "surface.js")}

    files["icon.png"] = icon(model, 512)
    files["manifest.webmanifest"] = json.dumps(
        {
            "name": model["title"],
            "short_name": model["name"],
            "display": "standalone",
            "start_url": "./",
            "background_color": model["tokens"].get("paper", "#ffffff"),
            "theme_color": model["tokens"].get("accent", "#4140c9"),
            "icons": [{"src": "icon.png", "type": "image/png", "sizes": "512x512"}],
        }
    ).encode()
    for key in ("fontFile", "backgroundImage"):
        if filename := model["tokens"].get(key):
            if filename in files:
                raise ValueError("Reserved asset name")
            files[filename] = token_asset(source, filename)
            if key == "fontFile":
                files["surface.css"] += (
                    f"@font-face{{font-family:Custom;src:url(./{filename})}}body{{font-family:Custom,var(--font,system-ui)}}".encode()
                )
            else:
                files["surface.css"] += (
                    f"body{{background-image:url(./{filename});background-size:cover}}".encode()
                )
    enabled = set()

    def public_content(item):
        if (
            item["kind"] == "extension"
            and "web" in item["targets"]
            and item["tag"] in (trusted_modules or {})
        ):
            enabled.add(item["tag"])
        if item["kind"] == "album":
            for row in item["items"]:
                name = row["photo"]
                if (
                    not re.fullmatch(r"[a-zA-Z0-9_-]+\.jpg", name)
                    or (source / name).is_symlink()
                ):
                    raise ValueError("Use an adjacent JPEG photo")
                data = token_asset(source, name)
                if not data.startswith(b"\xff\xd8"):
                    raise ValueError("Expected JPEG")
                files[name] = data
        if item["kind"] == "story":
            return "".join(
                "<article><h2>"
                + escape(story["title"])
                + "</h2>"
                + "".join("<p>" + escape(p) + "</p>" for p in story["paragraphs"])
                + "</article>"
                for story in item["items"]
            )
        return "".join(map(public_content, item["children"]))

    content = public_content(model["root"])
    if set(trusted_modules or {}) != enabled:
        raise ValueError("Widget was not declared for web")
    for tag in sorted(enabled):
        files[tag + ".js"] = trusted_modules[tag]
    if enabled:
        files["surface.js"] = (
            "".join(f'import "./{tag}.js";\n' for tag in sorted(enabled))
        ).encode() + files["surface.js"]
    files["surface.json"] = json.dumps(model, ensure_ascii=False).encode()
    files["index.html"] = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(model["title"])}</title><meta name="description" content="{escape(model["description"])}">
<link rel="manifest" href="./manifest.webmanifest"><link rel="icon" href="./icon.png"><link rel="stylesheet" href="./surface.css"><main></main><noscript>{content}</noscript><output role="status"></output>
<script type="module" src="./surface.js"></script></html>""".encode()
    output.mkdir(parents=True)
    integrity = {}
    for name, data in files.items():
        (output / name).write_bytes(data)
        integrity[name] = "sha256-" + base64.b64encode(
            hashlib.sha256(data).digest()
        ).decode("ascii")
    # Include the worker itself and the filename-to-content mapping in the
    # revision. A rollback to identical content can reuse the active cache.
    worker = (root / "offline.js").read_text()
    revision = hashlib.sha256(
        (worker + json.dumps(integrity, sort_keys=True)).encode()
    ).hexdigest()
    worker = worker.replace("REVISION", revision).replace(
        "ASSETS", json.dumps(integrity)
    )
    (output / "offline.js").write_text(worker)


def application(routes, directory, *, host):
    """Mount only the built static site next to the existing Hug ASGI router."""
    from starlette.exceptions import HTTPException
    from starlette.staticfiles import StaticFiles

    from hug.asgi import Application

    api = Application(routes, host=host)
    site = StaticFiles(directory=directory, html=True)

    async def serve(scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/api/"):
            return await api(scope, receive, send)
        if [v for k, v in scope["headers"] if k == b"host"] != [host.encode("ascii")]:
            await send({"type": "http.response.start", "status": 400, "headers": []})
            return await send({"type": "http.response.body", "body": b""})

        async def secure(message):
            if message["type"] == "http.response.start":
                message = dict(
                    message,
                    headers=[
                        *message.get("headers", []),
                        (b"x-frame-options", b"DENY"),
                        (b"x-content-type-options", b"nosniff"),
                        (
                            b"content-security-policy",
                            b"default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'",
                        ),
                    ],
                )
            await send(message)

        try:
            if scope["method"] not in ("GET", "HEAD"):
                return await api(scope, receive, send)
            return await site(scope, receive, secure)
        except HTTPException as exc:
            if exc.status_code == 404:
                return await api(scope, receive, send)
            await secure(
                {
                    "type": "http.response.start",
                    "status": exc.status_code,
                    "headers": [],
                }
            )
            return await send({"type": "http.response.body", "body": b""})

    return serve

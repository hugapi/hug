"""Build an offline static site from an explicit public document."""

import hashlib
import json
from html import escape
from pathlib import Path

from . import load


def build(source, output):
    model = load(source / "surface.json")
    output.mkdir(parents=True)
    root = Path(__file__).parent
    files = {name: (root / name).read_bytes() for name in ("surface.css", "surface.js")}
    files["surface.json"] = json.dumps(model, ensure_ascii=False).encode()
    files["index.html"] = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(model["title"])}</title><meta name="description" content="{escape(model["description"])}">
<link rel="stylesheet" href="./surface.css"><main></main><output role="status"></output>
<script type="module" src="./surface.js"></script></html>""".encode()
    digest = hashlib.sha256()
    for name, data in files.items():
        (output / name).write_bytes(data)
        digest.update(data)
    worker = (
        (root / "offline.js")
        .read_text()
        .replace("ASSETS", json.dumps(list(files)))
        .replace("REVISION", digest.hexdigest())
    )
    (output / "offline.js").write_text(worker)

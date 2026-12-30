"""Validate a served inventory schema and exercise freshly generated clients.

Install the Hug wheel in an isolated environment with openapi-spec-validator
0.9.0 and openapi-python-client 0.30.0. See docs/application-openapi.md for
the optional Node prefix. No generator or package manager runs in Hug itself.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen

from openapi_spec_validator import validate

import hug

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_http_uploads import APP as UPLOAD_APP
from test_runtime import server

PYTHON = """
import sys
from sdk.client import AuthenticatedClient
from sdk.api.stock import get_items_sku, put_items_sku, delete_items_sku
from sdk.models.put_items_sku_body import PutItemsSkuBody

with AuthenticatedClient(base_url=sys.argv[1], token="invalid") as client:
    assert get_items_sku.sync_detailed(9, client=client).status_code == 403
with AuthenticatedClient(base_url=sys.argv[1], token="demo") as client:
    for stock, expected in [(7, 201), (6, 200)]:
        response = put_items_sku.sync_detailed(9, client=client, body=PutItemsSkuBody(stock=stock))
        assert response.status_code == expected, response
        assert response.parsed.to_dict() == {"sku":9,"stock":stock}
        assert response.headers["Location"] == "/items/9"
    item = get_items_sku.sync(9, client=client)
    assert item.to_dict() == {"sku":9,"stock":6}
    removed = delete_items_sku.sync_detailed(9, client=client)
    assert removed.status_code == 204 and not removed.content
    missing = get_items_sku.sync_detailed(9, client=client)
    assert missing.status_code == 404 and missing.parsed.detail == "Unknown item"
print("Python inventory client passed denial, create, update, read, delete and typed 404")
"""

UPLOAD = """
import sys
from io import BytesIO
from upload_sdk.api.files import post_upload, post_imports
from upload_sdk.api.default import get_colors
from upload_sdk.models.post_imports_body import PostImportsBody
from upload_sdk.client import Client
from upload_sdk.models.post_upload_body import PostUploadBody
from upload_sdk.types import File

with Client(base_url=sys.argv[1]) as client:
    colors = get_colors.sync_detailed(client=client, x_color="red,green,blue")
    assert colors.status_code == 200 and colors.parsed == ["red","green","blue"], colors
    for size, expected in [(3, 200), (52000, 200), (65536, 413)]:
        part = File(payload=BytesIO(bytes([255]) * size), file_name="a.dat",
                    mime_type="application/octet-stream")
        response = post_upload.sync_detailed(client=client, body=PostUploadBody(data=part))
        assert response.status_code == expected, response
        if expected == 200:
            assert response.parsed == size, response
    for flag,count,expected in [(True,2,200),(False,30,200),(True,31,400),(False,0,400)]:
        part = File(payload=BytesIO(b"hi"), file_name="a.dat", mime_type="application/octet-stream")
        body = PostImportsBody(source=part, enabled=flag, labels=["a"]*count)
        response = post_imports.sync_detailed(client=client, body=body)
        assert response.status_code == expected, response
        if expected==200:
            assert response.parsed is flag
        else:
            assert response.parsed.to_dict().keys() & {"errors","error"}
print("Python client passed repeated headers and small, spooled and over-limit uploads")
"""

TYPESCRIPT = """
import createClient from "openapi-fetch";
import type { paths } from "./inventory.js";
declare const process: { argv: string[] };
const api = createClient<paths>({
    baseUrl: process.argv[2],
    headers: {Authorization: "Bearer demo"}
});
const params = {path: {sku: 13}};
const path = "/items/{sku}";
const created = await api.PUT(path, {params, body: {stock: 8}});
if (created.response.status !== 201 || created.data?.stock !== 8) throw Error("PUT");
const read = await api.GET(path, {params});
if (read.data?.sku !== 13 || "_editor" in read.data) throw Error("GET");
const removed = await api.DELETE(path, {params});
if (removed.response.status !== 204) throw Error("DELETE");
const missing = await api.GET(path, {params});
if (missing.response.status !== 404) throw Error("Missing item");
console.log("TypeScript inventory client passed create, read, delete and 404");
"""


def run(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, timeout=90)


def check_uploads(root):
    app = root / "uploads"
    app.mkdir()
    (app / "app.py").write_text(
        UPLOAD_APP
        + """
@app.post("/imports", tags=["files"])
def submit(source: hug.UploadFile, enabled: bool, labels: list[str]) -> bool:
    return enabled

@app.get("/colors", inputs={"colors": ("header", "X-Color")})
def colors(colors: list[str]) -> list[str]:
    return colors

hug.mount(app)
""",
        encoding="utf-8",
    )
    with server(app, "app.py", api=True) as host:
        base = f"http://{host}"
        with urlopen(base + "/openapi.json", timeout=10) as response:
            document = json.load(response)
        validate(document)
        document = hug.openapi_for_python_client(document)
        validate(document)
        schema = root / "uploads.json"
        schema.write_text(json.dumps(document), encoding="utf-8")
        run(
            root,
            "openapi-python-client",
            "generate",
            "--path",
            schema,
            "--meta",
            "none",
            "--output-path",
            "upload_sdk",
        )
        run(root, sys.executable, "-c", UPLOAD, base)


def check(root, prefix):
    app = root / "project"
    shutil.copytree(
        ROOT / "examples/inventory",
        app,
        ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__"),
    )
    with server(app, "app.py", dev=True) as host:
        base = f"http://{host}"
        with urlopen(base + "/openapi.json", timeout=10) as response:
            document = json.load(response)
        validate(document)
        print(
            "Validated OpenAPI",
            document["openapi"],
            "with openapi-spec-validator",
            version("openapi-spec-validator"),
            flush=True,
        )
        schema = root / "inventory.json"
        schema.write_text(json.dumps(document, indent=2), encoding="utf-8")
        print(
            "Generating with openapi-python-client",
            version("openapi-python-client"),
            flush=True,
        )
        run(
            root,
            "openapi-python-client",
            "generate",
            "--path",
            schema,
            "--meta",
            "none",
            "--output-path",
            "sdk",
        )
        run(root, sys.executable, "-c", PYTHON, base)
        if prefix:
            tools = prefix / "node_modules" / ".bin"
            (root / "check.mts").write_text(TYPESCRIPT, encoding="utf-8")
            run(root, tools / "openapi-typescript", schema, "-o", "inventory.d.ts")
            run(
                root,
                tools / "tsc",
                "--strict",
                "--target",
                "es2022",
                "--module",
                "nodenext",
                "check.mts",
            )
            run(root, "node", "check.mjs", base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--typescript",
        type=Path,
        help="Local npm prefix with openapi-typescript, openapi-fetch and typescript",
    )
    prefix = parser.parse_args().typescript
    if prefix:
        prefix = prefix.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=prefix) as tmp:
        check(Path(tmp), prefix)
        check_uploads(Path(tmp))

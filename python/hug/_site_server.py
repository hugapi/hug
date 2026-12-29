"""Local hybrid host. Serve only manifest files and explicitly dynamic routes."""

import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ._client import TestClient
from ._site_plan import entry, matches
from ._website import digest, verify
from ._worker import _load


class Site:
    def __init__(self, args, folder):
        self.folder = folder
        self.args = args
        self.source = None
        self.version = 0
        self.client = None
        if (args.target / "routes.json").is_file():
            self.out = args.target.resolve()
        else:
            self.source = entry(args.target)
            self.out = folder / "dist"
        self.reload()

    def snapshot(self):
        return [
            (str(p), p.stat().st_mtime_ns, p.stat().st_size)
            for p in sorted(self.source.parent.rglob("*"))
            if not any(
                part.startswith(".") or part in ("dist", "__pycache__")
                for part in p.relative_to(self.source.parent).parts
            )
            and not p.is_symlink()
            and p.is_file()
        ]

    def reload(self):
        if self.source:
            self.seen = self.snapshot()
            cmd = [
                sys.executable,
                "-I",
                "-B",
                "-m",
                "hug._website",
                "build",
                str(self.source),
                "--static" if self.args.static else "--hybrid",
                "--output",
                str(self.out),
            ]
            if self.args.base_url:
                cmd.extend(["--base-url", self.args.base_url])
            if self.args.base_path:
                cmd.extend(["--base-path", self.args.base_path])
            subprocess.run(cmd, check=True)
        info = verify(self.out)
        if not info:
            raise ValueError("Missing site manifest")
        new = None
        if info["entry"]:
            path = self.out / "backend" / info["entry"]
            if (
                path.parent != self.out / "backend"
                or "backend/" + path.name not in info["files"]
            ):
                raise ValueError("Invalid backend entry")
            runtime = self.folder / f"runtime-{self.version}"
            shutil.copytree(path.parent, runtime)
            # A dev rebuild owns a fresh copy of every local module. Do
            # not reuse Python helpers cached by the previous generation.
            for name, module in tuple(sys.modules.items()):
                source = getattr(module, "__file__", None)
                if isinstance(source, str) and Path(source).is_relative_to(self.folder):
                    del sys.modules[name]
            sys.path[:] = [
                p for p in sys.path if not Path(p).is_relative_to(self.folder)
            ]
            new = TestClient(_load(runtime / path.name))
            new.__enter__()
        if self.client:
            self.client.close()
        self.info, self.client = info, new
        self.base = info["base"]
        self.version += 1


def rebase(value, base):
    if value.startswith("/") and not value.startswith("//"):
        return base + value
    return value


def dynamic_response(response, base):
    data = response.content
    headers = []
    for name, value in response.headers.items():
        if name.lower() == "location":
            value = rebase(value, base)
        elif name.lower() == "set-cookie" and base:
            value = re.sub(
                r"(?i)(;\s*path=)/", lambda match: match[1] + base + "/", value
            )
        headers.append((name, value))
    if base and data and response.headers.get_content_type() == "text/html":
        from bs4 import BeautifulSoup

        doc = BeautifulSoup(data.decode("utf8"), "html.parser")
        for tag in doc.find_all(True):
            for attr in ("href", "action", "formaction", "src", "poster"):
                if attr in tag.attrs:
                    tag[attr] = rebase(tag[attr], base)
        data = str(doc).encode()
    return data, headers


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, status, data, mime, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in headers:
            if key.lower() not in (
                "content-length",
                "content-type",
                "cache-control",
                "connection",
                "transfer-encoding",
            ):
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        site = self.server.site
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        if (
            self.headers.get_all("Host") != [self.server.host]
            or parsed.netloc
            or not path.startswith(site.base + "/")
        ):
            return self.send_error(404)
        if self.headers.get_all("Origin", []) not in (
            [],
            ["http://" + self.server.host],
        ):
            return self.send_error(403)
        path = path[len(site.base) :]
        dev = site.args.action == "dev" and site.source
        if dev and path == "/_hug-reload":
            if site.seen != site.snapshot():
                try:
                    site.reload()
                except (subprocess.CalledProcessError, ValueError, OSError):
                    return self.send_error(503)
            return self.reply(200, str(site.version).encode(), "text/plain")
        url = path.removesuffix("/") or "/"
        if (
            any(p in (".", "..") for p in path.split("/"))
            or "\\" in path
            or "%2f" in parsed.path.lower()
            or any(ord(c) < 32 for c in path)
        ):
            return self.send_error(404)
        prefix = "public/" if site.info["entry"] else ""
        name = prefix + path[1:]
        read = self.command in ("GET", "HEAD")
        if read and (
            name.rstrip("/") + "/index.html" in site.info["files"] or path == "/"
        ):
            if not path.endswith("/"):
                return self.reply(
                    308, b"", "text/plain", [("Location", site.base + path + "/")]
                )
            name += "index.html"
        if read and name in site.info["files"]:
            data = (site.out / name).read_bytes()
            if digest(data) != site.info["files"][name]:
                return self.send_error(503)
            if dev and name.endswith(".html"):
                data += f"""<script>setInterval(async()=>{{let r=await fetch('{site.base}/_hug-reload');if(r.ok && await r.text()!='{site.version}')location.reload()}},750)</script>""".encode()
            return self.reply(
                200, data, mimetypes.guess_type(name)[0] or "application/octet-stream"
            )
        if not site.client or not any(
            r["mode"] == "dynamic"
            and matches(r["pattern"], url)
            and (
                "methods" not in r
                or self.command in r["methods"]
                or self.command == "HEAD"
                and "GET" in r["methods"]
            )
            for r in site.info["routes"]
        ):
            present = (
                prefix + url.strip("/") + ("/" if url != "/" else "") + "index.html"
            )
            return self.send_error(
                405
                if present in site.info["files"]
                or name in site.info["files"]
                or any(
                    r["mode"] == "dynamic" and matches(r["pattern"], url)
                    for r in site.info["routes"]
                )
                else 404
            )
        length = self.headers.get("Content-Length", "0")
        if (
            not length.isdecimal()
            or len(length) > 8
            or int(length) > 1048576
            or "Transfer-Encoding" in self.headers
        ):
            return self.send_error(413)
        response = site.client.request(
            self.command,
            (parsed.path[len(site.base) :].removesuffix("/") or "/")
            + ("?" + parsed.query if parsed.query else ""),
            headers=[
                (k, v)
                for k, v in self.headers.items()
                if k.lower() not in ("host", "origin")
            ],
            content=self.rfile.read(int(length)),
        )
        data, headers = dynamic_response(response, site.base)
        self.reply(
            response.status_code,
            data,
            response.headers.get("Content-Type", "application/octet-stream"),
            headers,
        )

    do_OPTIONS = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_GET


def serve(args):
    with (
        tempfile.TemporaryDirectory() as temp,
        HTTPServer(("127.0.0.1", args.port), Handler) as server,
    ):
        site = server.site = Site(args, Path(temp))
        server.host = f"127.0.0.1:{server.server_port}"
        print(f"http://{server.host}{site.base}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if site.client:
                site.client.close()

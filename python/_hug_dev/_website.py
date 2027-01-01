"""Trusted website compiler. Only source planning runs before the trust boundary."""

import argparse
import ast
import ctypes
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from ._site_plan import entry, local, plan


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tree(root):
    for file in sorted(root.rglob("*")):
        if file.is_symlink():
            raise ValueError(f"Symlink in site: {file.name}")
        if file.is_dir():
            continue
        if not file.is_file():
            raise ValueError("Only regular files are supported")
        yield file.relative_to(root).as_posix(), file


def inventory(root):
    return {
        key: digest(file.read_bytes())
        for key, file in tree(root)
        if key != "routes.json"
    }


def verify(out):
    if out.is_symlink():
        raise ValueError("Refusing symlink output")
    if not out.exists() or not any(out.iterdir()):
        return {}
    manifest = out / "routes.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Choose an empty output directory or a previous Hug website")
    old = json.loads(manifest.read_bytes())
    if old.get("format") != "hug.site/1" or old.get("files") != inventory(out):
        raise ValueError(
            "Stale or modified website output. Review it and choose a clean output."
        )
    return old


def swap(stage, out, old):
    if verify(out) != old:
        raise ValueError("Website changed during build")
    if not out.exists() or not old:
        os.replace(stage, out)
        return
    if sys.platform == "darwin":
        swap_dirs = ctypes.CDLL(None, use_errno=True).renamex_np
        if swap_dirs(os.fsencode(stage), os.fsencode(out), 2):
            raise OSError(
                ctypes.get_errno(), "Cannot atomically exchange site directories"
            )
        return
    exchange = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if exchange is None:
        raise ValueError(
            "Atomic replacement unavailable. Choose a new output directory."
        )
    if exchange(-100, os.fsencode(stage), -100, os.fsencode(out), 2):
        raise OSError(ctypes.get_errno(), "Cannot atomically replace website")


def expand(binding):
    if binding.generate is None:
        yield local(binding.name)
        return
    names = re.findall(r"{(\w+)}", binding.name)
    for i, item in enumerate(binding.generate()):
        if i >= 10000:
            raise ValueError("Generation limit of 10,000 exceeded")
        if not isinstance(item, dict) and len(names) == 1:
            item = {names[0]: item}
        if not isinstance(item, dict) or set(item) != set(names):
            raise ValueError(f"Expected generated values for {names}")
        for val in item.values():
            if type(val) not in (int, str) or "/" in str(val):
                raise ValueError("Expected one slug or integer per path field")
            local("/" + str(val))
        yield local(binding.name.format_map(item))


def routes(app, path, rows, hybrid):
    from ._lifespan import registered
    from ._local_calls import function_checks
    from ._registry import _METHODS, bindings

    guard = any(
        vars(app).get(k)
        for k in ("__hug_middleware__", "__hug_context_factory__", "__hug_fallbacks__")
    ) or registered(app)
    result = []
    for b in bindings(app):
        if not b.http:
            continue
        fn = b.function
        row = next(
            (
                r
                for r in rows
                if r["path"] == b.name
                and r["function"] == fn.__name__
                and r["line"]
                == getattr(getattr(fn, "__code__", None), "co_firstlineno", 0)
                and Path(fn.__code__.co_filename) == path
            ),
            None,
        )
        why = row["reason"] if row else "unverified registration"
        if b.kind != "page":
            why = "HTTP operation"
        if (
            guard
            or b.provide
            or b.security
            or b.group_checks
            or b.callbacks
            or getattr(fn, "__hug_effects__", None)
            or function_checks(fn)
            or getattr(b.generate, "__hug_effects__", None)
            or function_checks(b.generate)
        ):
            why = "guarded or runtime dependency"
        if b.static is False:
            why = "static disabled"
        if why and (not hybrid or b.static or b.generate):
            raise ValueError(
                f"{b.name}: {why}. Use --hybrid and leave this route dynamic."
            )
        result.append(
            {
                "pattern": b.name,
                "methods": list(_METHODS[b.kind]) if why else ["GET", "HEAD"],
                "kind": b.kind,
                "reason": why,
                "mode": "dynamic" if why else row["mode"],
                "paths": [] if why else list(expand(b)),
                "template": b.template if not why else None,
            }
        )
    if not result:
        raise ValueError("No registered website routes")
    return result


def mounted(app, config):
    files = {}
    for prefix, folder in vars(app).get("__hug_assets__", ()):
        for name, path in tree(Path(folder)):
            url = local(prefix + "/" + name)
            if url in files or path.suffix.lower() not in [
                ".png",
                ".jpg",
                ".jpeg",
                ".gif",
                ".webp",
                ".ico",
                ".css",
                ".js",
                ".mjs",
                ".woff",
                ".woff2",
                ".svg",
            ]:
                raise ValueError(f"Unsupported or duplicate public asset: {url}")
            if path.stat().st_size > 8 * 1024 * 1024:
                raise ValueError(f"Public asset exceeds 8 MiB: {url}")
            data = path.read_bytes()
            if config.get("optimize") and path.suffix.lower() in (
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
            ):
                from io import BytesIO

                from PIL import Image, ImageOps

                with Image.open(path) as image:
                    if getattr(image, "is_animated", False):
                        files[url] = data
                        continue
                    buffer = BytesIO()
                    ImageOps.exif_transpose(image).save(
                        buffer, format=image.format, optimize=True
                    )
                    data = buffer.getvalue()
            files[url] = data
    return files


def inputs(path, config, extra=()):
    root = path.parent
    files = {p.name: p for p in [*root.glob("*.py"), *root.glob("*.toml")]}
    for name in ["templates", "content", *config.get("include", []), *extra]:
        local("/" + name)
        folder = root / name
        if folder.resolve() != folder:
            raise ValueError("Symlinked website input")
        if folder.is_symlink():
            raise ValueError("Symlinked website input")
        if folder.is_dir():
            for key, file in tree(folder):
                files[name + "/" + key] = file
        elif folder.is_file():
            files[name] = folder
    if any(f.is_symlink() for f in files.values()):
        raise ValueError("Symlinked website input")
    return {key: file.read_bytes() for key, file in sorted(files.items())}


def in_environment(path, root):
    """Do not treat dependencies installed inside a project as app modules."""
    for directory in path.parents:
        if directory == root:
            return False
        if directory == Path(sys.prefix) or (directory / "pyvenv.cfg").is_file():
            return True
    return False


def local_imports(root, entry, loaded):
    """Include project-local imports even when they are inside a lazy helper."""
    pending = [entry, *(root / name for name in loaded if name.endswith(".py"))]
    found = set()
    while pending:
        file = pending.pop()
        if file in found:
            continue
        if file.resolve() != file:
            raise ValueError("Symlinked Python dependency")
        found.add(file)
        for node in ast.walk(ast.parse(file.read_bytes(), filename=str(file))):
            if isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
                base = root
            elif isinstance(node, ast.ImportFrom):
                base = root if not node.level else file.parents[node.level - 1]
                if not base.is_relative_to(root):
                    raise ValueError("Import outside the website project")
                imports = [
                    ".".join(filter(None, (node.module, alias.name)))
                    for alias in node.names
                ]
            else:
                continue
            for name in imports:
                folder = base
                for part in name.split("."):
                    if part == "*":
                        break
                    folder = folder / part
                    if (folder / "pyvenv.cfg").is_file():
                        break
                    if folder.is_symlink():
                        raise ValueError("Symlinked Python package")
                    init = folder / "__init__.py"
                    if init.is_file():
                        pending.append(init)
                    elif folder.with_suffix(".py").is_file():
                        pending.append(folder.with_suffix(".py"))
                        break
                    elif not folder.is_dir():
                        break
    return {file.relative_to(root).as_posix() for file in found}


def dependency_keys(sources, table, assets, base, origin):
    # Invalidate all Python and collection consumers conservatively. Follow
    # literal Jinja inheritance/includes, falling back to the whole tree.
    shared = {
        k: digest(v) for k, v in sources.items() if not k.startswith("templates/")
    }
    templates = {
        k[10:]: digest(v) for k, v in sources.items() if k.startswith("templates/")
    }
    versions = {
        p: importlib.metadata.version(p)
        for p in (
            "hug",
            "Markdown",
            "Pygments",
            "Jinja2",
            "beautifulsoup4",
            "Pillow",
            "PyYAML",
        )
    }
    common = json.dumps(
        [shared, table, sorted(assets), base, origin, versions, 3], sort_keys=True
    )
    keys = {}
    for row in table:
        selected = {}
        pending = [row["template"]] if row["template"] else []
        while pending:
            from jinja2 import Environment, meta

            name = pending.pop()
            if name in selected:
                continue
            if name not in templates:
                selected = templates
                break
            selected[name] = templates[name]
            pending.extend(
                meta.find_referenced_templates(
                    Environment().parse(sources["templates/" + name].decode())
                )
            )
        key = digest((common + json.dumps(selected, sort_keys=True)).encode())
        for url in row["paths"]:
            keys[url] = key
    return keys


def manual_files():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "manual"
        subprocess.run(
            [
                str(Path(sys.executable).with_name("hug")),
                "docs",
                "--manual",
                "--build",
                str(root),
            ],
            check=True,
        )
        return {name: file.read_bytes() for name, file in tree(root)}


def build(args):
    from ._client import TestClient
    from ._effects import reading
    from ._site_html import publish
    from ._worker import _load

    path = entry(args.target)
    root = path.parent
    rows = plan(path)
    if args.plan:
        print(json.dumps(rows, indent=2))
        return
    config_path = root / "site.toml"
    if config_path.is_symlink():
        raise ValueError("Symlinked site.toml")
    config = tomllib.loads(config_path.read_text()) if config_path.exists() else {}
    unknown = config.keys() - {
        "title",
        "theme",
        "updated",
        "description",
        "lang",
        "locales",
        "alternates",
        "include",
        "manual",
        "optimize",
        "base_url",
        "base_path",
    }
    if unknown:
        raise ValueError(f"Unknown site.toml keys: {sorted(unknown)}")
    for key in ("optimize", "manual"):
        if type(config.get(key, False)) is not bool:
            raise TypeError(f"{key} must be a boolean")
    for key in ("lang", "description", "theme", "title", "base_url", "base_path"):
        if not isinstance(config.get(key, ""), str):
            raise TypeError(f"{key} must be text")
    for key in ("locales", "alternates"):
        if not isinstance(config.get(key, {}), dict):
            raise TypeError(f"{key} must be a table")
    if not isinstance(config.get("include", []), list):
        raise TypeError("include must be a list of local inputs")
    location = urlsplit(
        args.base_url or config.get("base_url", "https://example.invalid")
    )
    if (
        location.scheme not in ("https", "http")
        or not location.hostname
        or location.username
        or location.query
        or location.fragment
        or not re.fullmatch(r"[\w.:-]+", location.netloc)
    ):
        raise ValueError("Expected a public HTTP(S) base URL")
    origin = location._replace(path="").geturl()
    base = local(
        (
            args.base_path or config.get("base_path") or location.path or "/"
        ).removesuffix("/")
        or "/"
    ).removesuffix("/")
    out = args.output or root / "dist"
    if out.is_symlink() or out.resolve() in path.parents:
        raise ValueError("Unsafe output directory")
    out = out.resolve()
    if any(
        out.is_relative_to(root / name)
        for name in ("content", "templates", *config.get("include", []))
    ):
        raise ValueError("Output overlaps website inputs")
    old = verify(out)
    if old and sys.platform == "win32":
        raise ValueError(
            "Atomic replacement is unavailable on Windows. Choose a new --output directory."
        )
    from ._content import _collections

    existing_modules = set(sys.modules)
    initial = inputs(path, config)
    observed = set()
    token = _collections.set(observed)
    try:
        app = _load(path)
        if vars(app).get("__hug_pwa__"):
            raise ValueError("Root PWA installation requires the original runtime host")
        with reading():
            table = routes(app, path, rows, args.hybrid)
    finally:
        _collections.reset(token)
    extra = set()
    for directory in observed:
        if directory == root or not directory.is_relative_to(root):
            raise ValueError("Keep public Markdown in a project subdirectory")
        extra.add(directory.relative_to(root).as_posix())
    for module_name in set(sys.modules) - existing_modules:
        filename = getattr(sys.modules[module_name], "__file__", None)
        if (
            isinstance(filename, str)
            and filename.endswith(".py")
            and Path(filename).is_relative_to(root)
            and not in_environment(Path(filename), root)
        ):
            extra.add(Path(filename).relative_to(root).as_posix())
    extra.update(local_imports(root, path, extra))
    if any(not (root / item).exists() for item in config.get("include", [])):
        raise ValueError("Missing site.toml include dependency")
    sources = inputs(path, config, sorted(extra))
    if any(sources.get(k) != v for k, v in initial.items()):
        raise ValueError("Website inputs changed during import")
    if any(out.is_relative_to(root / name) for name in extra):
        raise ValueError("Output overlaps a website dependency")
    if any(
        out.is_relative_to(folder) for _, folder in vars(app).get("__hug_assets__", ())
    ):
        raise ValueError("Output overlaps an asset mount")
    assets = mounted(app, config)
    pages = {}
    dynamic = {}
    for route in table:
        if route["mode"] == "dynamic":
            dynamic.setdefault(route["pattern"], set()).update(route["methods"])
    for route in table:
        for url in route["paths"]:
            if url in pages or url in assets:
                raise ValueError(f"Duplicate route {url}")
            pages[url] = None
    manual = manual_files() if config.get("manual") else {}
    reserved = {
        "/routes.json",
        "/search.html",
        "/rss.xml",
        "/atom.xml",
        "/sitemap.xml",
        "/robots.txt",
    }
    if (
        reserved.intersection(pages.keys() | dynamic.keys() | assets.keys())
        or manual
        and any(
            p == "/manual" or p.startswith("/manual/")
            for p in pages.keys() | dynamic.keys() | assets.keys()
        )
    ):
        raise ValueError("Route conflicts with generated website files")
    keys = dependency_keys(sources, table, assets, base, origin)
    manifest = {
        "dependencies": keys,
        "format": "hug.site/1",
        "base": base,
        "origin": origin,
        "routes": table,
        "entry": path.name if args.hybrid else None,
    }
    prefix = "public/" if args.hybrid else ""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".hug-site-") as tmp:
        stage = Path(tmp) / "site"
        stage.mkdir(mode=0o700 if args.hybrid else 0o755)

        def put(name, data):
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as handle:
                handle.write(data)

        if args.hybrid:
            for key, data in sources.items():
                if (
                    key == path.name
                    or key in extra
                    or any(key.startswith(d + "/") for d in extra)
                    or key.startswith(("templates/", "content/"))
                    or key in ("site.toml", path.stem + ".hug.toml")
                    or any(
                        key == p or key.startswith(p + "/")
                        for p in config.get("include", [])
                    )
                ):
                    put("backend/" + key, data)
            for _, folder in vars(app).get("__hug_assets__", ()):
                rel = Path(folder).relative_to(root)
                for key, file in tree(Path(folder)):
                    put("backend/" + rel.as_posix() + "/" + key, file.read_bytes())
            # Check imports in a separate process without the original project on sys.path.
            with tempfile.TemporaryDirectory() as validation:
                backend = Path(validation) / "backend"
                shutil.copytree(stage / "backend", backend)
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        "import sys; from pathlib import Path; from hug._worker import _load; _load(Path(sys.argv[1]))",
                        str(backend / path.name),
                    ],
                    cwd=backend,
                    check=True,
                )
        reused = set()
        for url, key in keys.items():
            name = prefix + url.strip("/") + ("/" if url != "/" else "") + "index.html"
            if (
                not args.clean
                and old.get("dependencies", {}).get(url) == key
                and name in old["files"]
            ):
                pages[url] = (out / name).read_bytes().decode()
                reused.add(url)
        if pages.keys() - reused:
            with TestClient(app) as client, reading():
                for url in pages:
                    if url in reused:
                        continue
                    late = set()
                    token = _collections.set(late)
                    try:
                        response = client.get(url)
                    finally:
                        _collections.reset(token)
                    if late - observed:
                        raise ValueError(
                            "Load hug.collection at module scope before generating pages"
                        )
                    if (
                        response.status_code != 200
                        or response.headers.get_content_type() != "text/html"
                        or "set-cookie" in response.headers
                    ):
                        raise ValueError(
                            f"Cannot prerender {url}: HTTP {response.status_code}. Check typed parameters and template variables."
                        )
                    pages[url] = response.text
        files = publish(pages, assets, dynamic, base, origin, config, reused, manual)
        for name, data in files.items():
            put(prefix + name[1:], data)
        if (
            inputs(path, config, sorted(extra)) != sources
            or mounted(app, config) != assets
        ):
            raise ValueError("Website inputs changed during build")
        manifest["files"] = inventory(stage)
        put("routes.json", json.dumps(manifest, sort_keys=True, indent=2).encode())
        if old != manifest:
            swap(stage, out, old)
    print(
        f"{len(pages)} public pages, {len(reused)} reused, {len(dynamic)} dynamic routes → {out}"
    )


def main():
    parser = argparse.ArgumentParser(prog="hug")
    parser.add_argument("action", choices=["build", "serve", "dev"])
    parser.add_argument("target", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--static", action="store_true")
    mode.add_argument("--hybrid", action="store_true")
    parser.add_argument("--plan", "--preview", action="store_true")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--base-url")
    parser.add_argument("--base-path")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    try:
        if args.action == "build":
            build(args)
        else:
            from ._site_server import serve

            serve(args)
    except ImportError as exc:
        parser.error(f"{exc}. Install hug[sites] and application dependencies.")
    except (
        OSError,
        ValueError,
        TypeError,
        RuntimeError,
        SyntaxError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

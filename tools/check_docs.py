"""Check the static output of hug docs offline, without executing page scripts."""

import argparse
import json
import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.ids = set()
        self.refs = []
        self.assets = []
        self.labels = set()
        self.current = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if identifier := attrs.get("id"):
            if identifier in self.ids:
                raise ValueError(f"{self.name}: duplicate id {identifier!r}")
            self.ids.add(identifier)
        for attr in ("for", "aria-controls", "aria-labelledby", "aria-describedby"):
            self.labels.update(attrs.get(attr, "").split())
        if tag == "a":
            self.refs.append(attrs["href"])
            if attrs.get("aria-current") == "page":
                self.current.append(attrs["href"])
        elif tag in ("img", "script", "link"):
            self.assets.append(attrs["href" if tag == "link" else "src"])


def target(source, url, files, *, external=False):
    # Compare URL paths with the inventory. Never open a link as a filesystem path.
    parts = urlsplit(url)
    if external and parts.scheme in ("https", "http", "mailto"):
        return None
    path = unquote(parts.path)
    if not url or parts.scheme or parts.netloc or path.startswith("/") or "\\" in path:
        raise ValueError(f"{source}: expected an offline relative URL, got {url!r}")
    resolved = source
    if path:
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if resolved not in files:
        raise ValueError(f"{source}: missing destination for {url!r}")
    return resolved


def audit(root):
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in export: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = path
    if "index.html" not in files:
        raise ValueError("Missing index.html")
    pages = {}
    for name, path in files.items():
        if name.endswith(".html"):
            page = Page(name)
            page.feed(path.read_text(encoding="utf-8"))
            page.close()
            pages[name] = page

    for name, page in pages.items():
        if missing := page.labels - page.ids:
            raise ValueError(f"{name}: missing control or label {sorted(missing)}")
        if "#hug-content" not in page.refs:
            raise ValueError(f"{name}: missing skip link")
        if [target(name, ref, files) for ref in page.current] != [name]:
            raise ValueError(f"{name}: incorrect current page in navigation")
        for ref in page.refs:
            dest = target(name, ref, files, external=True)
            fragment = unquote(urlsplit(ref).fragment)
            if (
                dest
                and fragment
                and (dest not in pages or fragment not in pages[dest].ids)
            ):
                raise ValueError(f"{name}: missing anchor in {ref!r}")
        assets = {target(name, ref, files) for ref in page.assets}
        for asset in ("_hug/theme.css", "_hug/index.js", "_hug/search.js"):
            if asset not in assets:
                raise ValueError(f"{name}: missing asset reference {asset}")
        for asset in assets:
            if not files[asset].stat().st_size:
                raise ValueError(f"{name}: empty asset {asset}")

    css = files["_hug/theme.css"].read_text(encoding="utf-8")
    for url in re.findall(
        r"""(?:url\(\s*|@import\s+)["']?([^\s"')]+)""", css, re.IGNORECASE
    ):
        target("_hug/theme.css", url, files)

    # The JS wrapper enables file:// search without fetch. Check it as data.
    index = files["_hug/index.json"].read_text(encoding="utf-8")
    script = files["_hug/index.js"].read_text(encoding="utf-8")
    if script.strip() != f"window.hugIndex = {index};":
        raise ValueError("_hug/index.js differs from _hug/index.json")
    rows = json.loads(index)
    indexed = [target("index.html", row["url"], files) for row in rows]
    if sorted(indexed) != sorted(pages):
        raise ValueError("_hug/index.json should list each HTML page exactly once")
    return len(pages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "site", type=Path, help="directory produced by hug docs --build"
    )
    try:
        count = audit(parser.parse_args().site)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Documentation check failed: {exc}\n")
    print(f"Checked {count} pages, links, anchors, local assets and search offline.")

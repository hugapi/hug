"""Link a closed set of public documents and produce discovery files."""

import json
import re
from datetime import UTC
from html import escape
from urllib.parse import unquote, urljoin, urlsplit

from ._site_plan import local, matches


def publish(pages, assets, dynamic, base, origin, config, reused, manual):
    from bs4 import BeautifulSoup

    docs = {path: BeautifulSoup(html, "html.parser") for path, html in pages.items()}
    index = []
    files = {}

    def link(value, source, method="GET"):
        if not value and method == "GET":
            return value
        url = urlsplit(value)
        if url.scheme in ("https", "http", "mailto", "tel", "data") or url.netloc:
            return value
        if url.scheme or "\\" in value or "%2f" in value.lower():
            raise ValueError(f"Unsafe URL on {source}")
        if any(
            part in (".", "..") for part in unquote(url.path).split("/")
        ) and url.path.startswith("/"):
            raise ValueError(f"Unsafe URL on {source}")
        initial = source if source in assets else source.rstrip("/") + "/"
        target = unquote(urljoin(initial, url.path)).rstrip("/") or "/"
        if any(
            method in methods and matches(pattern, target)
            for pattern, methods in dynamic.items()
        ):
            if any(part in (".", "..") for part in target.split("/")):
                raise ValueError(f"Unsafe URL on {source}")
            return url._replace(path=base + target).geturl()
        if method != "GET":
            raise ValueError(
                f"{source} needs a {method} handler for {target}. Declare the operation and build with --hybrid."
            )
        local(target)
        if target in docs:
            if url.fragment and not docs[target].find(id=unquote(url.fragment)):
                raise ValueError(f"Broken fragment {value} on {source}")
            if not url.path:
                return value
            target = target.rstrip("/") + "/"
        elif manual and (target == "/manual" or target.startswith("/manual/")):
            key = target.removeprefix("/manual").lstrip("/")
            if (key + "/" if key else "") + "index.html" in manual:
                target += "/"
            elif key not in manual:
                raise ValueError(f"Broken manual link {value} on {source}")
        elif target not in assets and target not in (
            "/search.html",
            "/rss.xml",
            "/atom.xml",
            "/sitemap.xml",
        ):
            raise ValueError(f"Broken link {value} on {source}")
        return url._replace(path=base + target).geturl()

    def css(text, path):
        text = re.sub(
            r"""@import\s+(['"])(.*?)\1""",
            lambda m: '@import "' + link(m[2], path) + '"',
            text,
        )
        return re.sub(
            r"""url\(\s*(['"]?)([^'"()]+)\1\s*\)""",
            lambda m: (
                'url("' + link(m[2], path) + '")'
                if not m[2].startswith(("#", "data:"))
                else m[0]
            ),
            text,
        )

    for path, data in assets.items():
        files[path] = (
            css(data.decode(), path).encode() if path.endswith(".css") else data
        )
    for path, doc in docs.items():
        if not doc.head or not doc.title or not doc.body:
            raise ValueError(f"{path} needs a complete HTML document with a title")
        url = origin + base + path.rstrip("/") + "/"
        if path in reused:
            for tag in doc.find_all(href=True):
                ref = urlsplit(tag["href"])
                if ref.fragment and not ref.scheme and not ref.netloc:
                    dest = unquote(ref.path).removeprefix(base).rstrip("/") or (
                        path if not ref.path else "/"
                    )
                    if dest in docs and not docs[dest].find(id=unquote(ref.fragment)):
                        raise ValueError(f"Broken fragment on {path}")
            index.append(
                {
                    "title": doc.title.get_text(strip=True),
                    "url": url,
                    "text": (doc.main or doc.body).get_text(" ", strip=True),
                }
            )
            files[path.rstrip("/") + "/index.html"] = pages[path].encode()
            continue
        if doc.find("base"):
            raise ValueError("Use --base-path instead of <base>")
        actions = {id(form): form.get("action", "") for form in doc.find_all("form")}
        for tag in doc.find_all(True):
            if tag.name == "style" and "composed" in doc.body.get("class", []):
                tag.attrs.pop("nonce", None)
            for attr in ("href", "src", "poster"):
                if attr in tag.attrs:
                    tag[attr] = link(tag[attr], path)
            if (
                tag.name == "form"
                or "formaction" in tag.attrs
                or "formmethod" in tag.attrs
            ):
                if tag.name == "form":
                    form, attr = tag, "action"
                else:
                    form = (
                        doc.find("form", id=tag["form"])
                        if "form" in tag.attrs
                        else tag.find_parent("form")
                    )
                    attr = "formaction"
                default = form.get("method", "get") if form else "get"
                method = tag.get("formmethod", default).upper()
                if method != "DIALOG":
                    action = tag.get(attr, actions.get(id(form), ""))
                    target = link(action, path, method)
                    if attr in tag.attrs:
                        tag[attr] = target
            if "srcset" in tag.attrs:
                tag["srcset"] = ", ".join(
                    " ".join([link(p[0], path), *p[1:]])
                    for p in (item.split() for item in tag["srcset"].split(","))
                )
            if tag.name == "style" and tag.string:
                tag.string = css(tag.string, path)
            if "style" in tag.attrs:
                tag["style"] = css(tag["style"], path)
        url = origin + base + path.rstrip("/") + "/"
        title = doc.title.get_text(strip=True)
        body = (doc.main or doc.body).get_text(" ", strip=True)
        locale = config.get("locales", {}).get(path.split("/")[1])
        if locale:
            doc.html["lang"] = locale
        elif config.get("lang"):
            doc.html["lang"] = config["lang"]
        if config.get("locales"):
            for language, href in config.get("alternates", {}).get(path, {}).items():
                doc.head.append(
                    doc.new_tag(
                        "link",
                        rel="alternate",
                        hreflang=language,
                        href=origin + link(href, path),
                    )
                )
        if not doc.find("link", type="application/atom+xml"):
            doc.head.append(
                doc.new_tag(
                    "link",
                    rel="alternate",
                    type="application/atom+xml",
                    href=base + "/atom.xml",
                )
            )
        if not doc.find("link", rel="canonical"):
            doc.head.append(doc.new_tag("link", rel="canonical", href=url))
        for key, val in {
            "og:title": title,
            "og:url": url,
            "description": config.get("description", body[:155]),
            "og:description": body[:155],
        }.items():
            attr = {"property" if key.startswith("og:") else "name": key}
            if not doc.find("meta", attrs=attr):
                doc.head.append(doc.new_tag("meta", attrs=attr, content=val))
        if config.get("theme"):
            doc.head.append(
                doc.new_tag("link", rel="stylesheet", href=link(config["theme"], path))
            )
        index.append({"title": title, "url": url, "text": body})
        files[path.rstrip("/") + "/index.html"] = str(doc).encode()
    feed_count = len(index)
    if manual:
        for key, data in manual.items():
            name = "/manual/" + key
            if name in files:
                raise ValueError("Manual mount conflict")
            files[name] = data
            if key.endswith("index.html"):
                page = BeautifulSoup(data, "html.parser")
                index.append(
                    {
                        "title": page.title.get_text(strip=True),
                        "url": origin + base + name[:-10],
                        "text": (page.main or page.body).get_text(" ", strip=True),
                    }
                )
    title = escape(config.get("title", "Hug"))
    home = escape(origin + base + "/")
    from datetime import date, datetime

    stamp = config.get("updated", "1970-01-01T00:00:00Z")
    if isinstance(stamp, datetime):
        stamp = stamp.isoformat()
    if isinstance(stamp, date):
        stamp = stamp.isoformat() + "T00:00:00Z"
    parsed = datetime.fromisoformat(stamp)
    if not parsed.tzinfo:
        raise ValueError("Use a date or an ISO publication time with timezone")
    stamp = parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    rss = f'<rss version="2.0"><channel><title>{title}</title><link>{home}</link><description>{title}</description>'
    atom = f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title><id>{home}</id><author><name>{title}</name></author><link rel="self" href="{home}atom.xml"/><updated>{escape(stamp)}</updated>'
    sitemap = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    for position, row in enumerate(index):
        u, t = escape(row["url"]), escape(row["title"])
        if position < feed_count:
            rss += f"<item><title>{t}</title><link>{u}</link></item>"
            atom += f'<entry><title>{t}</title><id>{u}</id><link href="{u}"/><summary>{t}</summary><updated>{escape(stamp)}</updated></entry>'
        sitemap += f"<url><loc>{u}</loc></url>"
        row["url"] = row["url"][len(origin) :]
    files.update(
        {
            "/rss.xml": (rss + "</channel></rss>").encode(),
            "/atom.xml": (atom + "</feed>").encode(),
            "/sitemap.xml": (sitemap + "</urlset>").encode(),
            "/robots.txt": f"User-agent: *\nSitemap: {origin}{base}/sitemap.xml\n".encode(),
        }
    )
    data = json.dumps(index).replace("<", r"\u003c")
    files["/search.html"] = (
        """<!doctype html><html lang="en"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Search</title><style>body{font:120% system-ui;margin:6vw auto;padding:1rem;max-width:42rem}input{font:inherit;width:100%}li{margin:1rem}</style><main><h1>Search</h1><label>Find a page<input type=search></label><ul aria-live=polite></ul></main><script>const pages="""
        + data
        + """;const input=document.querySelector("input"),list=document.querySelector("ul");input.oninput=()=>{list.replaceChildren();for(const p of pages)if((p.title+" "+p.text).toLowerCase().includes(input.value.toLowerCase())){let a=document.createElement("a");a.href=p.url;a.textContent=p.title;list.appendChild(document.createElement("li")).append(a)}};input.oninput()</script></html>"""
    ).encode()
    return files

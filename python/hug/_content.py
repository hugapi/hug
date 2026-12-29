"""Explicitly public, author-controlled local Markdown."""

import re
from dataclasses import dataclass
from pathlib import Path

from ._pages import HTML


def markdown(text: str) -> HTML:
    """Render trusted Markdown. Raw HTML is allowed, including scripts."""
    from markdown import markdown as render

    return HTML(
        render(
            text,
            extensions=["fenced_code", "codehilite", "tables", "toc"],
            extension_configs={"codehilite": {"guess_lang": False, "noclasses": True}},
        )
    )


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    body: str
    description: str = ""
    lang: str = "en"


def collection(directory: str | Path) -> tuple[Post, ...]:
    """Load public posts by filename. Reject unknown publication metadata."""
    import yaml

    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a local content directory")
    result = []
    for path in sorted(root.glob("*.md")):
        if path.is_symlink() or not re.fullmatch(r"[\w-]+", path.stem):
            raise ValueError(f"Unsafe post path: {path.name}")
        text = path.read_text("utf8")
        meta = {}
        if text.startswith("---\n"):
            header, sep, text = text[4:].partition("\n---\n")
            if not sep:
                raise ValueError(f"Unclosed front matter: {path.name}")
            meta = yaml.safe_load(header)
            if not isinstance(meta, dict) or meta.keys() - {
                "title",
                "lang",
                "description",
                "draft",
                "private",
            }:
                raise ValueError(f"Invalid front matter: {path.name}")
            if any(type(meta.get(k, False)) is not bool for k in ("draft", "private")):
                raise ValueError("Use boolean draft/private")
            if meta.pop("draft", False) or meta.pop("private", False):
                continue
            if any(type(v) is not str or not v.strip() for v in meta.values()):
                raise ValueError("Use text for title, lang and description")
        meta.setdefault("title", path.stem)
        result.append(Post(path.stem, body=text, **meta))
    return tuple(result)

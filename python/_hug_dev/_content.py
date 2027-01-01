"""Explicitly public, author-controlled local Markdown."""

import re
import sys
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from ._pages import HTML

_collections: ContextVar[set[Path] | None] = ContextVar(
    "website_collections", default=None
)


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

    class FrontMatter(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            values = super().construct_mapping(node, deep=deep)
            if len(values) != len(node.value):
                raise ValueError("Duplicate front matter keys")
            return values

    root = Path(directory)
    if not root.is_absolute() and (
        module := sys._getframe(1).f_globals.get("__file__")
    ):
        root = Path(module).resolve().parent / root
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a local content directory")
    if (observed := _collections.get()) is not None:
        observed.add(root.resolve())
    result = []
    for path in sorted(root.glob("*.md")):
        if path.is_symlink() or not re.fullmatch(r"[\w-]+", path.stem):
            raise ValueError(f"Unsafe post path: {path.name}")
        text = path.read_text("utf-8-sig")
        meta = {}
        if text.lstrip().startswith("---") and not text.startswith("---\n"):
            raise ValueError(
                f"Start front matter with --- on its own line: {path.name}"
            )
        if text.startswith("---\n"):
            header, sep, text = text[4:].partition("\n---\n")
            if not sep:
                raise ValueError(f"Unclosed front matter: {path.name}")
            try:
                meta = yaml.load(header, Loader=FrontMatter)
            except yaml.YAMLError:
                raise ValueError(f"Invalid front matter: {path.name}") from None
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

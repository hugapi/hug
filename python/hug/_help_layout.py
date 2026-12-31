"""Command help. Keep usage words and option labels intact."""

import os
import sys


def columns(markup):
    if markup:
        return None
    setting = os.environ.get("COLUMNS", "")
    if setting.isascii() and setting.isdecimal() and len(setting) <= 5 and int(setting):
        return max(20, int(setting))
    if not getattr(sys.stdout, "isatty", lambda: False)():
        return None
    try:
        return max(20, os.get_terminal_size(sys.stdout.fileno()).columns or 80)
    except (AttributeError, OSError, ValueError):
        return 80


def usage(width, program, *words):
    lines = ["Usage: " + program]
    for word in words:
        if width and len(lines[-1]) + len(word) + 1 > width:
            lines.append("  " + word)
        else:
            lines[-1] += " " + word
    return "\n".join(lines)


def reflow(text, *, first_only=False):
    """Join soft line breaks, leaving blank lines and examples in place."""
    if not text or "\n" not in text:
        return text
    from itertools import groupby

    lines = []
    keep_layout = False
    for blank, group in groupby(text.split("\n"), key=lambda line: not line.strip()):
        if blank or keep_layout:
            lines.extend(group)
            continue
        paragraph = list(group)
        if any(line.startswith((" ", "\t")) or "\b" in line for line in paragraph):
            lines.extend(paragraph)
        else:
            lines.append(" ".join(line.rstrip() for line in paragraph))
        keep_layout = first_only
    return "\n".join(lines)


def prose(width, text, indent="  "):
    """Keep explicit line breaks and leave preformatted paragraphs alone."""
    if not text or (not width and "\b" not in text):
        return text
    import textwrap

    raw = False
    lines = []
    for line in text.split("\n"):
        if line.strip() == "\b":
            raw = True
            continue
        line = line.replace("\b", "")
        if not line.strip():
            raw = False
        if (
            width
            and not raw
            and len(line) + len(indent) > width
            and not line.startswith((" ", "\t"))
            and "\x1b" not in line
        ):
            line = textwrap.fill(
                line,
                width,
                initial_indent=indent,
                subsequent_indent=indent,
                break_on_hyphens=False,
                # A flag or example path is more useful intact than split.
                break_long_words=all(
                    word.isalpha()
                    for word in line.split()
                    if len(word) > width - len(indent)
                ),
            )
        lines.append(line)
    return "\n".join(lines)


def option(width, label, description):
    row = f"  {label}  {description}".rstrip()
    if not width or not description or len(row) <= width or "\x1b" in row:
        return row
    indent = "    "
    details = prose(width, description, indent)
    lines = [
        line if not line or line.startswith(indent) else indent + line
        for line in details.split("\n")
    ]
    return f"  {label}\n" + "\n".join(lines)


def summary(width, longest, text):
    text = text.replace("\b", "").strip()
    if width and "\x1b" not in text:
        limit = max(3, width - longest - 6)
        if len(text) > limit:
            import textwrap

            return textwrap.shorten(
                text, limit, placeholder="...", break_on_hyphens=False
            )
    return text


def section(title, rows, markup):
    """Frame formatted sections only when every row fits without folding."""
    body = "\n".join(rows)
    plain = f"\n{title}:\n{body}"
    if not markup:
        return plain

    from rich.cells import cell_len
    from rich.console import Console
    from rich.panel import Panel
    from rich.text import Text

    console = Console(file=sys.stdout, force_terminal=sys.stdout.isatty())
    if console.options.ascii_only:
        return plain
    # Rows already contain rendered descriptions and literal labels. Never
    # process tags or emoji codes in the assembled text a second time.
    text = Text.from_ansi(body) if "\x1b" in body else Text(body)
    text.expand_tabs()
    width = console.width
    if cell_len(title) + 8 > width or any(
        cell_len(line) + 4 > width for line in text.plain.splitlines()
    ):
        return plain
    with console.capture() as capture:
        console.print(Panel.fit(text, title=Text(title), title_align="left"))
    return "\n" + capture.get().rstrip("\n")

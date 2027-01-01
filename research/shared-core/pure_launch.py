"""The saved-plan launcher in Python, to measure what the Rust one adds.

It loads only sys and os, which every interpreter has already loaded. typing,
re, inspect, dataclasses, json and textwrap each cost more than the whole run.
"""

import os
import sys

DIGITS = frozenset("0123456789")
MAX_DIGITS = 4300


class Stop(Exception):
    """A mistake in the words, with the message to show."""


def _integer(text):
    digits = text[1:] if text[:1] in ("+", "-") else text
    if not digits or len(digits) > MAX_DIGITS or not DIGITS.issuperset(digits):
        raise ValueError
    return int(text)


def _negative_number(word):
    whole, dot, part = word[1:].partition(".")
    if not DIGITS.issuperset(whole) or not DIGITS.issuperset(part):
        return False
    return bool(part if dot else whole)


def _label(item):
    return "/".join(item["flags"])


class _Parser:
    def __init__(self, plan):
        self.plan = plan
        self.items = plan["items"]
        self.flags = {flag: i for i in self.items for flag in i.get("flags", ())}

    def switch(self, word):
        if word[:1] not in ("-", "/") or word == "-":
            return False
        name = word.partition("=")[0]
        if word[0] == "/":
            return name in self.flags
        if _negative_number(word):
            return False
        return " " not in word or word[:2] in self.flags or name in self.flags

    def convert(self, item, label, value):
        kind = item["kind"]
        if kind == "int" and type(value) is not int:
            try:
                value = _integer(value)
            except ValueError:
                raise Stop(f"argument {label}: invalid int value: {value!r}") from None
        elif kind == "path":
            from pathlib import Path

            value = Path(value)
        choices = item.get("choices")
        if choices and value not in choices:
            listed = ", ".join(map(str, choices))
            raise Stop(
                f"argument {label}: invalid choice: {value!r} (choose from {listed})"
            )
        return value

    def resolve(self, word, words):
        """The option, its attached value, and the flag as declared."""
        flags = self.flags
        name, equals, suffix = word.partition("=")
        if name in flags:
            return flags[name], suffix if equals else None, name
        if (name[:2] == "--" or name == "-") and self.plan["abbreviate"]:
            matches = [flag for flag in flags if flag.startswith(name)]
            if len(matches) > 1:
                listed = ", ".join(matches)
                raise Stop(f"ambiguous option: {word} could match {listed}")
            if matches:
                return flags[matches[0]], suffix if equals else None, matches[0]
            return None, None, name
        item = flags.get(name[:2])
        if item is None:
            return None, None, name
        if item["kind"] == "bool":
            words.append("-" + word[2:])
            return item, None, name[:2]
        return item, word[2:], name[:2]

    def run(self, argv):
        found, exclusive, extras = {}, {}, []
        pending = iter([item for item in self.items if "flags" not in item])
        positional = next(pending, None)
        words = list(reversed(argv))
        while words:
            word = words.pop()
            if word == "--" or not self.switch(word):
                run, accepted = [], positional is not None
                while True:
                    if word == "--":
                        if not accepted:
                            run.append(word)
                        run.extend(reversed(words))
                        words.clear()
                        break
                    run.append(word)
                    if not words or words[-1] != "--" and self.switch(words[-1]):
                        break
                    word = words.pop()
                for word in run:
                    if positional is None:
                        extras.append(word)
                        continue
                    name = positional["name"]
                    value = self.convert(positional, name, word)
                    if positional.get("many"):
                        found.setdefault(name, []).append(value)
                    else:
                        found[name] = value
                        positional = next(pending, None)
                if positional and positional["name"] in found:
                    positional = None
                continue
            item, suffix, flag = self.resolve(word, words)
            if item is None:
                extras.append(word)
                continue
            label, name = _label(item), item["name"]
            if item["kind"] == "bool":
                if suffix is not None:
                    raise Stop(
                        f"argument {label}: ignored explicit argument {suffix!r}"
                    )
                value = flag not in item.get("negatives", ())
            elif suffix is not None:
                value = self.convert(item, label, suffix)
            elif words and not self.switch(words[-1]):
                value = self.convert(item, label, words.pop())
            elif "implicit" in item:
                value = self.convert(item, label, item["implicit"])
            else:
                raise Stop(f"argument {label}: expected one argument")
            if item is self.items[0]:
                return "help", None
            if item is self.items[1] and self.plan["version"] is not None:
                return "version", None
            if "exclusive" in item:
                other = exclusive.setdefault(item["exclusive"], label)
                if other != label:
                    raise Stop(f"argument {label}: not allowed with argument {other}")
            if item.get("many"):
                found.setdefault(name, []).append(value)
            elif name in found and not self.plan["repeat_last"]:
                raise Stop(f"argument {label}: specified more than once")
            else:
                found[name] = value
        unmet = [i for i in self.items if i.get("required") and i["name"] not in found]
        if unmet:
            named = [_label(item) for item in unmet if "flags" in item]
            named += [item["name"] for item in unmet if "flags" not in item]
            raise Stop("the following arguments are required: " + ", ".join(named))
        if extras:
            raise Stop("unrecognized arguments: " + " ".join(extras))
        names = [item["name"] for item in self.items]
        return "values", {name: found[name] for name in names if name in found}


def _letter(text, at):
    return 0 <= at < len(text) and (text[at].isalpha() or text[at] == "_")


def _joins(text, at):
    return 0 <= at and (text[at].isalnum() or text[at] in "_!\"'&.,?")


def _dash(text, at):
    """The length of a dash of two or more hyphens between words, or 0."""
    end = at
    while text[end : end + 1] == "-":
        end += 1
    after = text[end : end + 1]
    joined = (after.isalnum() or after == "_") and _joins(text, at - 1)
    return end - at if end - at >= 2 and joined else 0


def _pieces(text):
    """Split one word where textwrap would allow a line to break."""
    start = 0
    while start < len(text):
        end = start + _dash(text, start)
        if end == start:
            end = text.find("-", start + 1)
            while end >= 0:
                before = _letter(text, end - 1) and (
                    _letter(text, end - 2)
                    or text[end - 2 : end - 1] == "-"
                    and _letter(text, end - 3)
                )
                after = _letter(text, end + 1) and (
                    _letter(text, end + 2)
                    or text[end + 2 : end + 3] == "-"
                    and _letter(text, end + 3)
                )
                if before and after:
                    end += 1
                    break
                if _dash(text, end):
                    break
                end = text.find("-", end + 1)
            else:
                end = len(text)
        yield text[start:end]
        start = end


def wrap(text, width):
    text = text.expandtabs()
    for space in "\n\x0b\x0c\r":
        text = text.replace(space, " ")
    chunks, gap = [], 0
    for word in text.split(" "):
        if word:
            if gap:
                chunks.append(" " * gap)
                gap = 0
            chunks.extend(_pieces(word) if "-" in word else (word,))
        gap += 1
    if gap > 1:
        chunks.append(" " * (gap - 1))
    chunks.reverse()
    lines = []
    while chunks:
        line, used = [], 0
        if lines and not chunks[-1].strip():
            del chunks[-1]
        while chunks and used + len(chunks[-1]) <= width:
            used += len(chunks[-1])
            line.append(chunks.pop())
        if chunks and len(chunks[-1]) > width:
            long = chunks[-1]
            end = width - used
            hyphen = long.rfind("-", 0, end)
            if hyphen > 0 and long[:hyphen].strip("-"):
                end = hyphen + 1
            line.append(long[:end])
            chunks[-1] = long[end:]
        if line and not line[-1].strip():
            del line[-1]
        if line:
            lines.append("".join(line))
    return lines


def _heading(item):
    if "flags" not in item:
        return item["name"]
    if item["kind"] == "bool":
        return ", ".join(item["flags"])
    value = item["name"].upper()
    if "choices" in item:
        value = "{" + ",".join(map(str, item["choices"])) + "}"
    if "implicit" in item:
        value = f"[{value}]"
    return ", ".join(f"{flag} {value}" for flag in item["flags"])


def _usage(plan, prog, width):
    usage = plan["usage"]
    if usage and isinstance(usage, str):
        return "usage: " + usage.rstrip()
    if usage:
        prefix = f"usage: {prog} "
        line = prefix.rstrip()
        for part in usage:
            if len(line.rsplit("\n", 1)[-1]) + len(part) + 1 > width:
                line += "\n" + " " * len(prefix) + part
            else:
                line += " " + part
        return line
    line = f"usage: {prog} [options]"
    for item in plan["items"]:
        if "flags" not in item:
            name = item["name"]
            if item.get("many"):
                required = item.get("required")
                name = f"{name} [{name} ...]" if required else f"[{name} ...]"
            line += " " + name
    return line


def format_help(plan, prog, columns):
    width = max(32, columns - 2)
    blocks = [_usage(plan, prog, width)]
    if plan["description"]:
        blocks.append("\n".join(wrap(plan["description"], width)))
    sections = {}
    for item in plan["items"]:
        sections.setdefault(item["section"], []).append(item)
    for item in plan["items"]:
        if "flags" not in item:
            if item["name"] == plan["leading"]:
                title = item["section"]
                sections = {title: sections[title], **sections}
            break
    widest = max(len(_heading(item)) for item in plan["items"])
    column = min(widest + 4, 24, width - 20)
    for title, items in sections.items():
        lines = [title + ":"]
        for item in items:
            line = "  " + _heading(item)
            details = wrap(" ".join(item.get("help", "").split()), width - column)
            if details and len(line) <= column - 2:
                line = line.ljust(column) + details.pop(0)
            lines.append(line)
            lines.extend(" " * column + detail for detail in details)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _columns():
    try:
        columns = int(os.environ["COLUMNS"])
    except (KeyError, ValueError):
        columns = 0
    if columns <= 0:
        try:
            columns = os.get_terminal_size(sys.__stdout__.fileno()).columns
        except (AttributeError, ValueError, OSError):
            columns = 0
    return columns or 80


def _diagnostic(text):
    if text.isprintable():
        return text
    table = {c: f"\\x{c:02x}" for c in (*range(32), *range(127, 160))}
    return text.translate({**table, 0x2028: "\\u2028", 0x2029: "\\u2029"})


def parse(plan, argv, prog):
    try:
        kind, values = _Parser(plan).run(argv)
    except Stop as problem:
        prog = _diagnostic(prog)
        message = _diagnostic(str(problem))
        print(_usage(plan, prog, max(32, _columns() - 2)), file=sys.stderr)
        print(plan["error_format"].format(prog=prog, message=message), file=sys.stderr)
        raise SystemExit(2) from None
    if kind == "values":
        return values
    print(format_help(plan, prog, _columns()) if kind == "help" else plan["version"])
    raise SystemExit(0)


def launch(plan):
    if plan["plan"] != 1:
        raise ValueError("Rebuild this command with the installed Hug.")
    values = parse(plan, sys.argv[1:], os.path.basename(sys.argv[0]))
    module, _, name = plan["handler"].partition(":")
    __import__(module)
    status = getattr(sys.modules[module], name)(**values)
    if status is None:
        return 0
    if type(status) is not int or not 0 <= status <= 255:
        raise TypeError("Console handlers must return None or an exit status (0..255).")
    return status

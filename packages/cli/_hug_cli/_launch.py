"""Read command words, show help and start the function from a saved plan.

hug.Command uses the same code with a plan made on the spot, so there is one
parser. A saved command starts here. It may import only sys, os and the light
half of the core. typing, re, inspect, dataclasses, json and textwrap each cost
more than the whole run.
"""

import os
import sys
from contextvars import ContextVar

from hug._check import GuaranteeError, Prepared, read_text
from hug._errors import InputError, _safe_message

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

PLAN = 1
# True while a saved command imports the live one, which then builds no plan.
starting: "ContextVar[bool]" = ContextVar("starting", default=False)
DIGITS = frozenset("0123456789")
# Where the answer to hug.action(confirm=) stands among the values.
AGREED = "--yes"


class Stop(Exception):
    """A mistake in the words, with the message to show."""


def _negative_number(word):
    whole, dot, part = word[1:].partition(".")
    if not DIGITS.issuperset(whole) or not DIGITS.issuperset(part):
        return False
    return bool(part if dot else whole)


def _shown(item, value):
    """Repeat a wrong value, unless the name says it is a secret."""
    return "" if item.get("sensitive") else f": {value!r}"


def _label(item):
    return "/".join(item["flags"])


class _Parser:
    def __init__(self, plan):
        self.plan = plan
        self.items = plan["items"]
        self.flags = {flag: i for i in self.items for flag in i.get("flags", ())}
        self.placed = [i for i in self.items if "flags" not in i or i.get("placed")]

    def switch(self, word):
        if word[:1] not in ("-", "/") or word == "-":
            return False
        name = word.partition("=")[0]
        if word[0] == "/":
            return name in self.flags
        if _negative_number(word):
            return False
        if word[1:].lower() in ("inf", "infinity") and word[:2] not in self.flags:
            return False
        return " " not in word or word[:2] in self.flags or name in self.flags

    def convert(self, item, label, value):
        kind = item["kind"]
        # An implicit value is declared in Python and already has its type.
        if kind != "str" and type(value) is str:
            try:
                value = read_text(kind, value)
            except ValueError:
                shown = _shown(item, value)
                raise Stop(f"argument {label}: invalid {kind} value{shown}") from None
        choices = item.get("choices")
        if choices and value not in choices:
            listed = ", ".join(map(str, choices))
            raise Stop(
                f"argument {label}: invalid choice{_shown(item, value)} "
                f"(choose from {listed})"
            )
        return value

    def resolve(self, word, words):
        """The option, its attached value, and the flag as declared."""
        flags = self.flags
        name, equals, suffix = word.partition("=")
        if name in flags:
            return flags[name], suffix if equals else None, name
        if (name[:2] == "--" or name == "-") and self.plan["abbreviate"]:
            matches = [
                flag for flag in flags if flag != AGREED and flag.startswith(name)
            ]
            if len(matches) > 1:
                listed = ", ".join(matches)
                raise Stop(f"ambiguous option: {word} could match {listed}")
            if matches:
                return flags[matches[0]], suffix if equals else None, matches[0]
            return None, None, name
        item = flags.get(name[:2])
        if item is None:
            return None, None, name
        if item["kind"] == "bool" and not item.get("takes_value"):
            if AGREED in flags and word[2:].startswith("-"):
                raise Stop("Use --yes as a separate option.")
            words.append("-" + word[2:])
            return item, None, name[:2]
        return item, word[2:], name[:2]

    def run(self, argv):
        found, exclusive, extras = {}, {}, []
        pending = iter(self.placed)
        positional = next(pending, None)
        words = list(reversed(argv))
        while words:
            word = words.pop()
            if word == "--" or not self.switch(word):
                # An input already given by name leaves its place to the next.
                while (
                    positional and "flags" in positional and positional["name"] in found
                ):
                    positional = next(pending, None)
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
                        continue
                    found[name] = value
                    positional = next(pending, None)
                    while positional and positional["name"] in found:
                        positional = next(pending, None)
                if positional and positional["name"] in found:
                    positional = None
                continue
            item, suffix, flag = self.resolve(word, words)
            if item is None:
                extras.append(word)
                continue
            label, name = _label(item), item["name"]
            if item["kind"] == "bool" and not item.get("takes_value"):
                if suffix is not None:
                    shown = "" if item.get("sensitive") else f" {suffix!r}"
                    raise Stop(f"argument {label}: ignored explicit argument{shown}")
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
    if item["kind"] == "bool" and not item.get("takes_value"):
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
        if "flags" not in item or item.get("placed"):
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
    if text := plan["describes"].get("return_description"):
        blocks.append("\n".join(wrap(f"Returns: {text}", width)))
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


def say(text):
    """A diagnostic. Without standard error it is lost and never in the output."""
    if sys.stderr is not None:
        print(text, file=sys.stderr)


def show(*lines):
    """Print lines. A reader that stops early, such as head, is no failure."""
    try:
        for line in lines:
            print(line)
        if sys.stdout is not None:
            sys.stdout.flush()
    except BrokenPipeError:
        if sys.stdout is not sys.__stdout__:
            raise
        # Or Python would write the rest to the closed pipe when it ends.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())


def program():
    return os.path.basename(sys.argv[0])


def stop(plan, message, prog, item=None):
    """Report a mistake in the words and leave with status 2."""
    if item is not None:
        message = (
            f"argument {_label(item) if 'flags' in item else item['name']}: {message}"
        )
    prog, message = _diagnostic(prog), _diagnostic(message)
    say(_usage(plan, prog, max(32, _columns() - 2)))
    say(plan["error_format"].format(prog=prog, message=message))
    raise SystemExit(2)


def parse(plan, argv, prog):
    """Return the supplied values. Help, a version or a mistake ends here."""
    try:
        kind, values = _Parser(plan).run(argv)
    except Stop as problem:
        message = str(problem)
    else:
        if kind == "values":
            return values
        show(format_help(plan, prog, _columns()) if kind == "help" else plan["version"])
        raise SystemExit(0)
    stop(plan, message, prog)


def inputs(values):
    """What was typed for the function itself."""
    return {
        name: value for name, value in values.items() if name not in (AGREED, "--json")
    }


def agreed(text, prog):
    """Ask the person at the terminal. Without one nobody can agree."""
    if sys.stdin is None or not sys.stdin.isatty() or sys.stderr is None:
        return None
    sys.stderr.write(f"{_diagnostic(text)} Continue? [y/N] ")
    sys.stderr.flush()
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def _watched(call):
    """Show hug.progress on one line of the terminal, which goes away at the end."""
    from hug import running

    if running._sink.get():  # Another interface runs this command.
        return call()

    shown = ""

    def report(progress):
        nonlocal shown
        text = f"{int(progress.fraction * 100)}% {_diagnostic(progress.message)}"
        text = text.rstrip()[: _columns() - 1]
        if text != shown:
            sys.stderr.write(f"\r{text.ljust(len(shown))}")
            sys.stderr.flush()
            shown = text

    try:
        with running.execution(report):
            return call()
    finally:
        if shown:
            sys.stderr.write(f"\r{' ' * len(shown)}\r")
            sys.stderr.flush()


def _printer(prepared, groups=(), target="text"):
    """Prepare public record output before a command can have effects."""
    result = prepared.description["result"]
    if (
        not any(group._formats for group in groups)
        and target == "text"
        and not (
            getattr(prepared.function, "__hug_formats__", None)
            or prepared.function.__globals__.get("__hug_formats__")
        )
        and result
        and result["kind"] in ("bool", "str", "int", "float")
    ):
        return None  # Already checked by the core, including scalar lists.
    from typing import Any, get_type_hints

    from hug._formats import formats, projection

    hint = get_type_hints(prepared.function, include_extras=True).get("return", Any)
    return projection(
        hint, formats(prepared.function, target, "cli", groups), wire=target == "json"
    )


def invoke(plan, prepared, values, prog, *, publish=None):
    """Call the function. A correction meant for the caller reads like a mistake."""
    values, answer = inputs(values), values.get(AGREED)
    try:
        if prepared.confirm and answer is None:
            values = prepared.read(values)  # Ask about a call that can work.
            answer = agreed(prepared.confirm, prog)
            if answer is None:
                stop(plan, f"{prepared.confirm} Add --yes to confirm.", prog)
            if not answer:
                say(f"{_diagnostic(prog)}: stopped. Nothing was done.")
                raise SystemExit(1)
        if sys.stderr is not None and sys.stderr.isatty():
            return _watched(
                lambda: prepared.call(values, confirmed=bool(answer), publish=publish)
            )
        return prepared.call(values, confirmed=bool(answer), publish=publish)
    except InputError as error:
        error = prepared.correct(error)
        if type(error) is not InputError or not _safe_message(error.message):
            raise
        named = {item["name"]: item for item in plan["items"]}
        message, item = error.message, named.get(error.field)
    stop(plan, message, prog, item)


def finish(plan, result):
    """Present a result as the command declares, and return its exit status."""
    policy = plan["result"]
    if policy == "json":
        import json

        show(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if policy == "print" and result is not None:
        show(*result if type(result) is list else (result,))
    if policy != "status" or result is None:
        return 0
    if type(result) is not int or not 0 <= result <= 255:
        raise TypeError(
            "A command returns None or an exit status from 0 to 255. Use "
            'result="print" to show another value.'
        )
    return result


def run(plan, prepared, values, prog, *, groups=()):
    """Call, present and turn a withheld result into a failure without details."""

    if values.get("--json") and plan["result"] == "print":
        plan = {**plan, "result": "json"}
    policy = plan["result"]
    publish = (
        _printer(prepared, groups, "json" if policy == "json" else "text")
        if policy in ("json", "print")
        else None
    )
    try:
        result = invoke(plan, prepared, values, prog, publish=publish)
    except GuaranteeError as error:
        say(f"{_diagnostic(prog)}: {error}")
        return 1
    return finish(plan, result)


def summary(text):
    return text.partition("\n")[0]


def choose(plan, words):
    """Follow the words to a command: its plan, its path and the words left.

    Return the exit status instead where the words ask for help or are wrong.
    """
    path, words = (), list(words)
    while "commands" in plan:
        word = words.pop(0) if words else "--help"
        if word in ("-h", "--help"):
            about = [plan["description"], ""] if plan["description"] else []
            inside = plan["commands"].items()
            show(*about, *(f"{n} {summary(part['description'])}" for n, part in inside))
            return 0
        if word == "--version" and plan["version"] is not None:
            show(plan["version"])
            return 0
        if word not in plan["commands"]:
            say("Unknown command. Use --help to list commands.")
            return 2
        plan, path = plan["commands"][word], (*path, word)
    return plan, path, words


def permitted(permit, prog):
    """Ask the checks of the group. Say so when one refuses."""
    try:
        permit()
    except PermissionError as error:
        say(f"{_diagnostic(prog)}: {error}")
        return False
    return True


def resolve(target):
    """Import module:name. An entry point such as command.main names its command."""
    module, _, path = target.partition(":")
    __import__(module)
    found = sys.modules[module]
    for name in path.split("."):
        found = getattr(found, name)
    return getattr(found, "__self__", found)


def run_saved(
    plan: "dict[str, Any]",
    argv: "list[str] | None" = None,
    *,
    source: str,
) -> int:
    """Run a command saved with python -m hug save. Return its exit status.

    source names the live command. Only words that are right import it. It then
    supplies the function, its rules and the checks of its group, and it takes
    over where the plan no longer fits.
    """
    given, prog = list(sys.argv[1:] if argv is None else argv), program()
    if plan["plan"] != PLAN:  # Saved for another version of Hug.
        return _main(resolve(source), given)
    found = choose(plan, given)
    if type(found) is int:
        return found
    plan, path, words = found
    prog = " ".join((prog, *path))
    values = parse(plan, words, prog)
    from ._command import find

    token = starting.set(True)
    try:
        live = resolve(source)
        entry, command = find(live, path) or (None, None)
        prepared = _fitted(plan, command)
    finally:
        starting.reset(token)
    if prepared is None:
        print(
            f"{_diagnostic(prog)}: {source} changed after this command was saved. "
            f"Run: python -m hug save {source}",
            file=sys.stderr,
        )
        return _main(live, given)
    permit = entry.permit if entry is not None else None
    groups = (live, *(i.group for i in entry.within)) if entry else ()
    return int(command._run(plan, prepared, values, prog, permit, groups))


def check_defaults(plan, defaults):
    """Hold each default to the choices of its option. The core knows no options."""
    for item in plan["items"]:
        held = defaults.get(item["name"])
        if held is None or not item.get("choices"):
            continue
        known = [(type(choice), choice) for choice in item["choices"]]
        for value in held if type(held) in (list, tuple) else (held,):
            plain = type(value) in (bool, int, float, str)  # Not a marker.
            if plain and (type(value), value) not in known:
                raise ValueError(
                    f"{item['name']}: the default must be one of the choices."
                )


def _fitted(plan, command):
    """The live function with the saved description, or nothing if they differ."""
    try:
        if command is not None and command.stamp() == plan["stamp"]:
            prepared = Prepared(command.handler, plan["describes"])
            check_defaults(plan, prepared.defaults)
            return prepared
    except Exception:  # noqa: BLE001 - the live command says what is wrong
        return None
    return None


def _main(command, words):
    return int(command.main(words))

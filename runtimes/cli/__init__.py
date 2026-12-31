"""Python console entry points. No implicit discovery or registration."""

import sys

from hug_core import InputError, require

from ._argument import Argument, Option
from ._command import Command, Flag

require("@VERSION@")
__all__ = ["Argument", "Command", "Flag", "Group", "InputError", "Option"]


class _Member(Command):
    def __init__(self, name, handler, result, settings):
        super().__init__(handler, **settings)
        self.name = name
        self.result_policy = result

    def _usage(self, prog, width):
        return super()._usage(f"{prog} {self.name}", width)


class Group:
    """Explicitly select one synchronous command. No implicit handler fallback."""

    def __init__(self):
        self.commands = {}

    def command(self, name, *, result="status", **settings):
        if result not in ("status", "print", "silent"):
            raise ValueError("Choose status, print or silent.")

        def register(handler):
            if (
                not name.replace("-", "_").isidentifier()
                or name.startswith("-")
                or name in self.commands
            ):
                raise ValueError("Use a unique command name.")
            self.commands[name] = _Member(name, handler, result, settings)
            return handler

        return register

    def complete(self, words):
        """Complete the current word, including an empty word after a space."""
        *path, prefix = words or [""]
        if not path:
            choices = self.commands
        elif path[0] in self.commands and "--" not in path:
            choices = self.commands[path[0]].flags
        else:
            return []
        return [choice for choice in choices if choice.startswith(prefix)]

    def main(self, argv=None):
        words = list(sys.argv[1:] if argv is None else argv)
        if not words or words[0] in ("-h", "--help"):
            for name, command in self.commands.items():
                print(name, (command.description or "").split("\n")[0])
            return 0
        command = self.commands.get(words.pop(0))
        if command is None:
            print("Unknown command. Use --help to list commands.", file=sys.stderr)
            return 2
        try:
            if command.result_policy == "status":
                return command.main(words)
            result = command.invoke(words)
            if command.result_policy == "print":
                print(result)
            return 0
        except ValueError as exc:
            from hug_core import normalize
            from hug_core._errors import public_correction

            error = normalize(exc)
            if not isinstance(error, InputError):
                raise
            correction = public_correction(error)
            if correction and correction[0] in command._order:
                print(*correction, sep=": ", file=sys.stderr)
            else:
                print("Invalid input.", file=sys.stderr)
            return 2

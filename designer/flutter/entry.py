"""Installed Flutter launch adapter for hug design."""

import sys

from .launch import run
from .session import StudioError


def main(args):
    if not sys.flags.isolated:
        raise StudioError("Use hug design to start the editor.")
    no_open = args[-1:] == ["--no-open"]
    if no_open:
        args = args[:-1]
    if not args or args[-1] not in ("--web", "--native"):
        raise StudioError("Reinstall matching hug and hug studio packages.")
    return run(args[:-1], web=args[-1] == "--web", no_open=no_open)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except (StudioError, OSError, RuntimeError) as exc:
        print(
            str(exc)
            if isinstance(exc, StudioError)
            else "Check the Flutter installation and workspace permissions.",
            file=sys.stderr,
        )
        sys.exit(2)

"""python -m hug_tasks task|worker|tasks, where hug-dev has hug task and so on."""

import sys

from . import cli


def main(words):
    commands = {"task": cli.task, "worker": cli.worker, "tasks": cli.tasks}
    if not words or words[0] not in commands:
        print("Use task, worker or tasks. Add --help for more.", file=sys.stderr)
        return 2
    try:
        commands[words[0]](words[1:])
    except (ImportError, LookupError, PermissionError, ValueError) as error:
        print(f"{words[0]}: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

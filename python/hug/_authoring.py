"""Offline project guidance and entry points for static development tools."""

import argparse
import difflib
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import tomllib
from contextlib import contextmanager
from pathlib import Path

GUIDE = Path(__file__).with_name("SKILL.md").read_text(encoding="utf8")
HEADER, BODY = GUIDE.split("# Hug 3 authoring", 1)
BODY = "# Hug 3 authoring" + BODY
TARGETS = {
    "agents": "AGENTS.md",
    "claude": "CLAUDE.md",
    "skill": ".agents/skills/hug/SKILL.md",
    "claude-skill": ".claude/skills/hug/SKILL.md",
}
START = "<!-- hug:begin "
END = "<!-- hug:end -->"
SAMPLE = '''def travel_minutes(distance_km: float, speed_kmh: float) -> float:
    """Estimate travel time at constant speed."""
    if distance_km < 0 or speed_kmh <= 0:
        raise ValueError("Use nonnegative distance and positive speed")
    return 60 * distance_km / speed_kmh
'''


@contextmanager
def parent_directory(path, *, create=False):
    """Keep the selected directory pinned through reads and replacements on POSIX."""
    if os.name != "posix":
        for part in (*reversed(path.parents), path):
            if part.is_symlink() or getattr(part, "is_junction", lambda: False)():
                raise ValueError(f"Refusing link at {part}")
        if create:
            path.parent.mkdir(parents=True, exist_ok=True)
        yield None
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor or ".", flags)
    try:
        parts = path.parent.parts[1:] if path.anchor else path.parent.parts
        for part in parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_target(path, parent, *, scan=False):
    filename = path.name if parent is not None else path
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    with open(
        filename, "rb", opener=lambda name, _: os.open(name, flags, dir_fd=parent)
    ) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or (not scan and info.st_nlink != 1):
            raise ValueError(f"Expected a regular file without hard links at {path}")
        data = file.read(2**20 + 1)
        if len(data) > 2**20:
            raise ValueError(f"Expected at most 1 MiB at {path}")
        try:
            return data.decode("utf8")
        except UnicodeDecodeError as error:
            raise ValueError(f"Expected UTF-8 at {path}") from error


def read_local(path, *, scan=False):
    try:
        with parent_directory(path) as parent:
            return read_target(path, parent, scan=scan)
    except FileNotFoundError:
        return None


def settings(root):
    data = tomllib.loads(read_local(root / "pyproject.toml") or "")
    for key in ("tool", "hug", "authoring"):
        data = data.get(key, {})
        if not isinstance(data, dict):
            raise ValueError(f"Expected a table for {key}")  # noqa: TRY004 - TOML value
    return data


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def plan(path, old, skill):
    content = old or ""
    newline = "\r\n" if "\r\n" in content else "\n"
    block = f"{START}{digest(BODY)} -->\n{BODY}{END}".replace("\n", newline)
    if "hug:begin" not in content and "hug:end" not in content:
        if BODY.splitlines()[0] in content:
            raise ValueError(f"{path}: conflict, restore missing markers")
        prefix = content + newline * 2 if content else HEADER if skill else ""
        return "missing", prefix + block + newline
    match = re.search(
        r"(?m)^<!-- hug:begin ([0-9a-f]{64}) -->\r?\n([\s\S]*?\n)<!-- hug:end -->\r?$",
        content,
    )
    if (
        not match
        or content.count("hug:begin") != 1
        or content.count("hug:end") != 1
        or digest(match[2].replace("\r\n", "\n")) != match[1]
    ):
        raise ValueError(
            f"{path}: conflict, review edits and restore the managed block"
        )
    if match[2].replace("\r\n", "\n") == BODY:
        return "current", content
    return "stale", content[: match.start()] + block + content[
        match.end(2) + len(END) :
    ]


def replace(path, old, new):
    with parent_directory(path, create=True) as parent:
        target = path.name if parent is not None else path
        temp = path.with_name(f".hug-{secrets.token_hex(12)}.tmp")
        name = temp.name if parent is not None else temp
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        fd = os.open(name, flags, 0o666 if old is None else 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as file:
                if old is not None:
                    mode = os.stat(target, dir_fd=parent, follow_symlinks=False).st_mode
                    if parent is not None:
                        os.fchmod(fd, stat.S_IMODE(mode))
                    else:
                        os.chmod(name, stat.S_IMODE(mode))
                file.write(new.encode())
                file.flush()
                os.fsync(file.fileno())
            if old is None:
                # A competing creator wins. Never overwrite their new file.
                os.link(name, target, src_dir_fd=parent, dst_dir_fd=parent)
            else:
                if read_target(path, parent) != old:
                    raise ValueError(f"{path}: concurrent edit")
                os.replace(name, target, src_dir_fd=parent, dst_dir_fd=parent)
        finally:
            try:
                os.unlink(name, dir_fd=parent)
            except FileNotFoundError:
                pass


def manage(args):
    if args.operation == "instructions":
        print(BODY, end="")
        return 0
    root = Path(args.directory)
    if root != Path(".") and (
        len(root.parts) != 1
        or root.name.startswith(".")
        or root.is_symlink()
        or (root.exists() and not root.is_dir())
    ):
        raise ValueError("Choose a child directory or omit it for this project")
    new_project = not root.exists()
    config = settings(root).get("agents", {})
    if not isinstance(config, dict):
        raise ValueError("Expected [tool.hug.authoring.agents]")  # noqa: TRY004 - TOML value
    targets = args.target or config.get("targets", ["agents"])
    if (
        not isinstance(targets, list)
        or not targets
        or any(not isinstance(t, str) or t not in TARGETS for t in targets)
    ):
        raise ValueError("Select agents, claude, skill or claude-skill")
    changes = []
    if new_project:
        changes.append((root / "file.py", None, SAMPLE))
    stale = False
    for target in dict.fromkeys(targets):
        path = root / TARGETS[target]
        old = read_local(path)
        status, new = plan(path, old, path.name == "SKILL.md")
        if len(new.encode()) > 2**20:
            raise ValueError(f"{path}: guidance would exceed 1 MiB")
        print(f"{path}: {status}")
        if status != "current":
            changes.append((path, old, new))
            stale |= status == "stale"
    if args.diff:
        for path, old, new in changes:
            print(
                "".join(
                    difflib.unified_diff(
                        (old or "").splitlines(True),
                        new.splitlines(True),
                        str(path),
                        str(path),
                    )
                ),
                end="",
            )
    if args.operation == "check":
        return int(bool(changes))
    if args.operation == "init" and stale:
        raise ValueError("Use hug agents update for stale guidance")
    if not (args.diff or args.dry_run):
        if new_project:
            root.mkdir()
        for path, old, new in changes:
            replace(path, old, new)
    return 0


def main():
    parser = argparse.ArgumentParser(prog="hug", allow_abbrev=False)
    commands = parser.add_subparsers(required=True, dest="command")
    init = commands.add_parser("init", allow_abbrev=False)
    init.add_argument("directory", nargs="?", default=".")
    init.add_argument("--agents", action="store_true", required=True)
    init.set_defaults(operation="init")
    agents = commands.add_parser("agents", allow_abbrev=False)
    agents.add_argument(
        "operation", choices=["init", "update", "instructions", "check"]
    )
    agents.set_defaults(directory=".")
    for command in (init, agents):
        command.add_argument("--target", choices=TARGETS, action="append")
        command.add_argument("--dry-run", action="store_true")
        command.add_argument("--diff", action="store_true")
    check = commands.add_parser("check", allow_abbrev=False)
    check.add_argument("--readability", action="store_true", required=True)
    check.add_argument("path", type=Path, nargs="?", default=Path("."))
    check.add_argument("--json", action="store_true")
    mcp = commands.add_parser("mcp", allow_abbrev=False)
    mcp.add_argument("--development", action="store_true", required=True)
    mcp.add_argument("--allow", action="append", default=[])
    args = parser.parse_args()
    if args.command == "mcp":
        from ._development import serve

        return serve(args.allow, BODY)
    if args.command == "check":
        from ._readability import project

        path = args.path
        # Resolve only the user-selected ancestor (e.g. /var on macOS).
        # Keep the final component and every child subject to no-follow.
        if path.is_absolute():
            path = path.parent.resolve() / path.name
        report, failed = project(path, settings(path if path.is_dir() else Path(".")))
        if args.json:
            print(json.dumps(report, sort_keys=True))
        else:
            for row in report["findings"]:
                print(
                    "{path}:{line}:{column} {id} [{confidence}] {why} {fix}".format(
                        **row
                    )
                )
            print(f"{report['files']} files reviewed. Static hints only.")
        return int(failed)
    return manage(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RecursionError) as error:
        sys.exit(f"hug: {error}")

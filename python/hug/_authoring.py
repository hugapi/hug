"""Offline project guidance and entry points for static development tools."""

import argparse
import difflib
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import tomllib
from pathlib import Path

GUIDE = Path(__file__).with_name("SKILL.md").read_text(encoding="utf8")
HEADER, BODY = GUIDE.split("# Hug 3 authoring", 1)
BODY = "# Hug 3 authoring" + BODY
TARGETS = {
    "agents": "AGENTS.md",
    "claude": "CLAUDE.md",
    "skill": ".agents/skills/hug/SKILL.md",
}
START = "<!-- hug:begin "
END = "<!-- hug:end -->"
SAMPLE = '''def travel_minutes(distance_km: float, speed_kmh: float) -> float:
    """Estimate travel time at constant speed."""
    if distance_km < 0 or speed_kmh <= 0:
        raise ValueError("Use nonnegative distance and positive speed")
    return 60 * distance_km / speed_kmh
'''


def read_local(path):
    for part in (*path.parents, path):
        if part.is_symlink():
            raise ValueError(f"Refusing link at {part}")
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2**20:
        raise ValueError(f"Expected a regular unlinked file up to 1 MiB at {path}")
    return path.read_bytes().decode("utf8")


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
    path.parent.mkdir(parents=True, exist_ok=True)
    if read_local(path) != old:
        raise ValueError(f"{path}: changed during planning")
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            name = Path(temp.name)
            temp.write(new.encode())
            temp.flush()
            os.fsync(temp.fileno())
        if old is None:
            os.link(name, path)
        else:
            name.chmod(stat.S_IMODE(path.stat().st_mode))
            if read_local(path) != old:
                raise ValueError(f"{path}: concurrent edit")
            os.replace(name, path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def manage(args):
    if args.operation == "instructions":
        print(BODY, end="")
        return 0
    root = Path(args.directory)
    if root != Path(".") and (
        len(root.parts) != 1
        or root.name.startswith(".")
        or root.exists()
        or root.is_symlink()
    ):
        raise ValueError("Choose a new child directory or omit it for this project")
    config = settings(root).get("agents", {})
    if not isinstance(config, dict):
        raise ValueError("Expected [tool.hug.authoring.agents]")  # noqa: TRY004 - TOML value
    targets = args.target or config.get("targets", ["agents"])
    if (
        not isinstance(targets, list)
        or not targets
        or any(not isinstance(t, str) or t not in TARGETS for t in targets)
    ):
        raise ValueError("Select agents, claude or skill")
    changes = []
    if root != Path("."):
        changes.append((root / "file.py", None, SAMPLE))
    stale = False
    for target in dict.fromkeys(targets):
        path = root / TARGETS[target]
        old = read_local(path)
        status, new = plan(path, old, target == "skill")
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
        if root != Path("."):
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

        report, failed = project(
            args.path, settings(args.path if args.path.is_dir() else Path("."))
        )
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

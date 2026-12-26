"""Seed personal beta projects once from a small, explicit file list."""

import stat
from pathlib import Path

SAMPLES = {
    "shipping": ("file.py", "file.calculate_shipping.hug.json"),
    "board": ("board.py", "board.home.hug.json"),
    "quotes": ("README.md", "file.py", "file.quote_shipping.hug.json"),
    "library": ("books.py", "README.md"),
    "blank": (),
    "express": ("file.py",),
}


def _plain(path: Path, *, directory=True) -> bool:
    """Check components in order, including Windows junctions and dangling links."""
    if ".." in path.parts:
        raise ValueError("Use sample paths without parent steps.")
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            return False
        kind = stat.S_ISDIR if directory or component != path else stat.S_ISREG
        if not kind(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(
                "Use plain local sample files and directories without links."
            )
    return True


def seed(home: Path, source: Path) -> None:
    """Copy trusted checkout examples into an absent projects directory only."""
    projects = home / "projects"
    if _plain(projects):
        return

    # Validate all source files before claiming the directory. Never copy a
    # developer's database, settings, bytecode or other incidental files.
    copies = {}
    for project, names in SAMPLES.items():
        for name in names:
            path = source / project / name
            if not _plain(path, directory=False):
                raise FileNotFoundError(f"Missing sample {project}/{name}.")
            copies[project, name] = path.read_bytes()

    home.mkdir(parents=True, exist_ok=True)
    projects.mkdir()
    for project, names in SAMPLES.items():
        folder = projects / project
        folder.mkdir()
        for name in names:
            with (folder / name).open("xb") as stream:
                stream.write(copies[project, name])

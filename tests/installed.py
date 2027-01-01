"""The folders that the installed hug, hug-dev and what it needs own."""

import shutil
from pathlib import Path

import _hug_storage
import _hug_tui

import _hug_cli
import _hug_dev
import hug

FOLDERS = tuple(
    Path(part.__file__).parent
    for part in (hug, _hug_cli, _hug_storage, _hug_tui, _hug_dev)
)


def link(site):
    """Make the installed Hug importable from another site-packages folder."""
    for folder in FOLDERS:
        (Path(site) / folder.name).symlink_to(folder, target_is_directory=True)


def copy(site):
    """Copy it, for a test that changes its files. Return the hug-dev folder."""
    for folder in FOLDERS:
        shutil.copytree(
            folder,
            Path(site) / folder.name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    return Path(site) / "_hug_dev"

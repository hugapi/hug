"""Use only the native editor installed in this interpreter's scripts directory."""

import os
import sys
import sysconfig
from pathlib import Path


def main():
    if not sys.flags.isolated:
        sys.exit("Start GuiBuilder with hug design or python -I -m hug_designer.")
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug-designer.exe" if os.name == "nt" else "hug-designer"
    )
    if not binary.is_file():
        sys.exit("GuiBuilder is missing. Reinstall hug-designer in this environment.")
    os.execv(binary, [str(binary), *sys.argv[1:]])


if __name__ == "__main__":
    main()

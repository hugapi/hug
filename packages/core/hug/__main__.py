"""python -m hug save. The work belongs to the interface that owns it."""

import sys

from . import _load

if __name__ == "__main__":
    _load("launch")  # Says what to install when hug-cli is missing.
    from _hug_cli._save import main

    sys.exit(main())

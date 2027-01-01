"""python -m hug save. The work belongs to the interface that owns it."""

import sys

from . import _load

if __name__ == "__main__":
    try:
        _load("launch")  # Says what to install when hug-cli is missing.
    except ImportError as error:
        sys.exit(f"hug: {error}")
    from _hug_cli._save import main

    sys.exit(main())

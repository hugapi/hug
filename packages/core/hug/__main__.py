"""python -m hug. The work belongs to the package that owns it."""

import sys

from . import _dev, _load

if __name__ == "__main__":
    if _dev and sys.argv[1:2] != ["save"]:
        from hug._run_tool import main

        main()
    try:
        _load("run_saved")  # Says what to install when hug-cli is missing.
    except ImportError as error:
        sys.exit(f"hug: {error}")
    from _hug_cli._save import main

    sys.exit(main())

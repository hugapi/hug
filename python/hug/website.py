"""Import-free website planning and explicit command-line export for editors."""

from ._site_plan import entry, local, matches, plan

__all__ = ["entry", "local", "matches", "plan"]

if __name__ == "__main__":
    from ._website import main

    main()

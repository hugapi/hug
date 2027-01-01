"""Verify a selected script's requirements before its directory is on sys.path."""

import sys


def verify(requires_python: str | None, dependencies: list[str]) -> None:
    """Check installed metadata only. Never import a declared package or install it."""
    if not requires_python and not dependencies:
        return

    try:
        from packaging.requirements import Requirement
        from packaging.specifiers import SpecifierSet
        from packaging.version import Version
    except ImportError:
        raise ValueError(
            f"Cannot check script requirements in {sys.executable}. "
            "Install the hug[scripts] extra in that environment."
        ) from None

    import platform
    from importlib import metadata

    def error(reason):
        return ValueError(f"{sys.executable}: {reason}")

    repair = (
        "Set HUG_PYTHON to a prepared interpreter that meets the script requirements."
    )
    if requires_python:
        try:
            supported = SpecifierSet(requires_python)
        except ValueError:
            raise error("Fix the script's invalid requires-python specifier.") from None
        current = platform.python_version()
        if not supported.contains(current, prereleases=True):
            raise error(
                f"Script requires Python {supported}, found {current}. {repair}"
            )

    for index, dependency in enumerate(dependencies):
        try:
            requirement = Requirement(dependency)
            if requirement.marker and not requirement.marker.evaluate():
                continue
        except (ValueError, KeyError):
            # Avoid echoing malformed URLs which may include credentials.
            raise error(
                f"Fix the invalid requirement or marker in script dependencies[{index}]."
            ) from None

        name = requirement.name
        if requirement.url or requirement.extras:
            raise error(
                f"Cannot verify {name} from installed versions alone. "
                "Declare direct dependencies by name and version without URLs or extras."
            )
        expected = f"{name}{requirement.specifier}"
        try:
            installed = Version(metadata.version(name))
        except metadata.PackageNotFoundError:
            raise error(
                f"Script requires {expected}, which is not installed. {repair}"
            ) from None
        except (ValueError, TypeError, KeyError):
            raise error(
                f"Invalid installed version metadata for {name}. {repair}"
            ) from None
        if not requirement.specifier.contains(installed, prereleases=True):
            raise error(f"Script requires {expected}, found {installed}. {repair}")

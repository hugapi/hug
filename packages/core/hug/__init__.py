"""Say what a function means once. Every Hug interface understands it.

The core has the rules, the checks and the description of a function. Each
interface is a package of its own and loads on first use, so an application
installs and imports only what it ships.
"""

# Type checkers read this name as true. Importing typing would cost 8 ms.
TYPE_CHECKING = False

__version__ = "3.0.0a3"

# Every public name and the module that owns it. Nothing else is looked up.
_CORE = {
    "Busy": "_errors",
    "Duration": "_rules",
    "Email": "_rules",
    "Group": "_group",
    "Entry": "_group",
    "GuaranteeError": "_check",
    "InputError": "_errors",
    "Length": "_rules",
    "NonEmpty": "_rules",
    "Prepared": "_check",
    "Range": "_rules",
    "RuleError": "_check",
    "describe": "_describe",
    "ensure": "_rules",
    "example": "_examples",
    "local": "_local",
    "not_before": "_rules",
    "prepare": "_describe",
    "require": "_rules",
    "required_if": "_rules",
    "requires_positive": "_rules",
}
_INTERFACES = {
    "Argument": "_hug_cli",
    "Command": "_hug_cli",
    "Option": "_hug_cli",
    "launch": "_hug_cli",
}

if TYPE_CHECKING:
    from _hug_cli import Argument as Argument
    from _hug_cli import Command as Command
    from _hug_cli import Option as Option
    from _hug_cli import launch as launch

    from ._check import GuaranteeError as GuaranteeError
    from ._check import Prepared as Prepared
    from ._check import RuleError as RuleError
    from ._describe import describe as describe
    from ._describe import prepare as prepare
    from ._errors import Busy as Busy
    from ._errors import InputError as InputError
    from ._examples import example as example
    from ._group import Entry as Entry
    from ._group import Group as Group
    from ._local import local as local
    from ._rules import Duration as Duration
    from ._rules import Email as Email
    from ._rules import Length as Length
    from ._rules import NonEmpty as NonEmpty
    from ._rules import Range as Range
    from ._rules import ensure as ensure
    from ._rules import not_before as not_before
    from ._rules import require as require
    from ._rules import required_if as required_if
    from ._rules import requires_positive as requires_positive


def _match(version):
    """An interface calls this, so a mixed installation stops at once."""
    if version != __version__:
        raise ImportError(
            f"This interface needs hug {version}, and hug {__version__} is "
            "installed. Install matching versions."
        )


def _owned(owner, name, shown):
    """Something that belongs to an interface, or what to install for it."""
    try:
        return getattr(__import__(owner, fromlist=[name]), name)
    except ModuleNotFoundError as error:
        if error.name != owner:
            raise
        extra = owner.removeprefix("_hug_")
        raise ImportError(
            f"hug.{shown} needs hug-{extra}. "
            f'Install it with: pip install "hug[{extra}]"',
            name=owner,
        ) from None


def _load(name):
    if name in _CORE:
        module = __import__(f"{__name__}.{_CORE[name]}", fromlist=[name])
        value = getattr(module, name)
    elif name in _INTERFACES:
        value = _owned(_INTERFACES[name], name, name)
    elif name == "__all__":
        from importlib.util import find_spec

        present = [n for n, owner in _INTERFACES.items() if find_spec(owner)]
        return sorted([*_CORE, *present])
    else:
        raise AttributeError(f"module 'hug' has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    return sorted({*globals(), *_load("__all__")})


# A type checker that sees this would accept any misspelled name.
if not TYPE_CHECKING:
    __getattr__ = _load

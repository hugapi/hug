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
    "output_format": "output_format",
    "present": "_formats",
    "override": "_formats",
    "ServerSentEvent": "_meaning",
    "provider": "_group",
    "File": "_meaning",
    "text": "_meaning",
    "link": "_meaning",
    "image": "_meaning",
    "heading": "_meaning",
    "Busy": "_errors",
    "Duration": "_rules",
    "Email": "_rules",
    "Group": "_group",
    "Entry": "_group",
    "GuaranteeError": "_check",
    "InputError": "_errors",
    "Length": "_rules",
    "NonEmpty": "_rules",
    "Page": "_meaning",
    "Prepared": "_check",
    "Range": "_rules",
    "RuleError": "_check",
    "NotConfirmed": "_errors",
    "action": "_rules",
    "describe": "_describe",
    "ensure": "_rules",
    "example": "_examples",
    "local": "_check",
    "not_before": "_rules",
    "prepare": "_describe",
    "progress": "running",
    "require": "_rules",
    "required_if": "_rules",
    "requires_positive": "_rules",
}
_INTERFACES = {
    "MCP": "_hug_mcp",
    "MCPClient": "_hug_mcp",
    "TestClient": "_hug_http",
    "Argument": "_hug_cli",
    "Command": "_hug_cli",
    "Option": "_hug_cli",
    "run_saved": "_hug_cli",
    "Reference": "_hug_storage",
    "Unique": "_hug_storage",
    "store": "_hug_storage",
    "tui": "_hug_tui",
    "ui": "_hug_tui",
}
# The module of each name of hug-storage and hug-tui. These join this package.
_JOINED = {
    "Reference": "_references",
    "Unique": "_unique",
    "store": "store",
    "tui": "tui",
    "ui": "_ui",
}

# What hug-dev adds. It keeps the table of owners and gives the values. These are
# the names only, to say what to install. They include names of Hug 2.
_DEV = """
Abort BackgroundTasks BinaryInput BinaryOutput CLI CliRunner CommandError
EffectError Exit FileResponse MissingParameter
ParameterConflict Post PydanticDatetime Response
TextAppend TextArea TextExclusive TextInput TextOutput UNSET
UnknownOption UploadFile UsageError add_middleware argument assets auth
authentication bind bounds call cli collection column commands component config_dir
confirm console context_factory count debug default_input_format
default_output_format delete delete_context directive directives docs echo effect
effect_policy effect_worker effects exception exceptions extend_api extensions form get handle
head html inject input_format launch library lifespan managed markdown mcp
middleware middleware_class mount not_found openapi openapi_for_python_client option
options page parse patch post preview preview_image preview_table
progressbar prompt prompts put pwa redirect refresh
reqresp_middleware request_middleware response_middleware route row run schedule
sink site startup static stream style surface table test type types
use version_diff web
"""

if TYPE_CHECKING:
    from _hug_cli import Argument as Argument
    from _hug_cli import Command as Command
    from _hug_cli import Option as Option
    from _hug_cli import run_saved as run_saved

    from ._check import GuaranteeError as GuaranteeError
    from ._check import Prepared as Prepared
    from ._check import RuleError as RuleError
    from ._check import local as local
    from ._describe import describe as describe
    from ._describe import prepare as prepare
    from ._errors import Busy as Busy
    from ._errors import InputError as InputError
    from ._errors import NotConfirmed as NotConfirmed
    from ._examples import example as example
    from ._formats import override as override
    from ._formats import present as present
    from ._group import Entry as Entry
    from ._group import Group as Group
    from ._group import provider as provider
    from ._meaning import File as File
    from ._meaning import Page as Page
    from ._meaning import ServerSentEvent as ServerSentEvent
    from ._meaning import heading as heading
    from ._meaning import image as image
    from ._meaning import link as link
    from ._meaning import text as text
    from ._rules import Duration as Duration
    from ._rules import Email as Email
    from ._rules import Length as Length
    from ._rules import NonEmpty as NonEmpty
    from ._rules import Range as Range
    from ._rules import action as action
    from ._rules import ensure as ensure
    from ._rules import not_before as not_before
    from ._rules import require as require
    from ._rules import required_if as required_if
    from ._rules import requires_positive as requires_positive
    from .output_format import namespace as output_format  # noqa: F401
    from .running import progress as progress


def _match(version):
    """An interface calls this, so a mixed installation stops at once."""
    if version != __version__:
        raise ImportError(
            f"This interface needs hug {version}, and hug {__version__} is "
            "installed. Install matching versions."
        )


# hug-dev keeps its modules in a folder of its own. The folder joins this package,
# so hug.store has one name, and no file in hug/ belongs to another distribution.
try:
    import _hug_dev as _dev
except ModuleNotFoundError:
    _dev = None
else:
    _match(_dev.__version__)
    __path__.append(_dev.FOLDER)

# These have modules of their own too, such as hug.store and hug.asgi. hug-dev is
# first, because it has a fuller form of hug.asgi.
for _name in ("_hug_http", "_hug_storage", "_hug_tui"):
    try:
        __path__.append(__import__(_name).FOLDER)
    except ModuleNotFoundError as _error:
        if _error.name != _name:
            raise


def _missing(owner, shown):
    extra = owner.removeprefix("_hug_")
    return f'hug.{shown} needs hug-{extra}. Install it with: pip install "hug[{extra}]"'


def _owned(owner, name, shown):
    """Something that belongs to an interface, or what to install for it."""
    try:
        return getattr(__import__(owner, fromlist=[name]), name)
    except ModuleNotFoundError as error:
        if error.name != owner:
            raise
        raise ImportError(_missing(owner, shown), name=owner) from None


def _from_dev(name):
    """A name of hug-dev. Nothing is kept here, so extensions can come and go."""
    return __import__("hug._names", fromlist=["load"]).load(name)


# hug-dev has a fuller form of these.
_FULLER = ("_hug_http", "_hug_mcp")


def _light(name):
    """The fuller MCP needs its SDK. Without that the small package answers."""
    from importlib.util import find_spec

    small = _INTERFACES[name] == "_hug_mcp" and find_spec("_hug_mcp")
    return small and not find_spec("mcp")


def _load(name):
    if name == "output_format":
        return __import__("hug.output_format", fromlist=["json_convert"])
    if name in _CORE:
        module = __import__(f"{__name__}.{_CORE[name]}", fromlist=[name])
        value = getattr(module, name)
    elif _dev and _INTERFACES.get(name) in _FULLER and not _light(name):
        return _from_dev(name)  # The same names, with everything that it adds.
    elif name in _JOINED:
        path = f"{__name__}.{_JOINED[name]}"
        try:
            found = __import__(path, fromlist=[name])
        except ModuleNotFoundError as error:
            if error.name != path:
                raise
            text = _missing(_INTERFACES[name], name)
            raise ImportError(text, name=error.name) from None
        value = found if name == _JOINED[name] else getattr(found, name)
    elif name in _INTERFACES:
        value = _owned(_INTERFACES[name], name, name)
    elif name == "__all__":
        from importlib.util import find_spec

        present = [n for n, owner in _INTERFACES.items() if find_spec(owner)]
        added = __import__("hug._names", fromlist=["PUBLIC"]).PUBLIC if _dev else ()
        return sorted({*_CORE, *present, *added})
    elif _dev and not name.startswith("_"):
        return _from_dev(name)
    elif name in _DEV.split():
        text = _missing("_hug_dev", name)
        if name == "mcp":  # The one name that needs the SDK of MCP as well.
            text = text.replace("[dev]", "[mcp-sdk]")
        raise ImportError(text, name="_hug_dev")
    else:
        raise AttributeError(f"module 'hug' has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    found = {*globals(), *_load("__all__")}
    return sorted(
        found | __import__("hug._names", fromlist=["listed"]).listed()
        if _dev
        else found
    )


# A type checker that sees this would accept any misspelled name.
if not TYPE_CHECKING:
    __getattr__ = _load

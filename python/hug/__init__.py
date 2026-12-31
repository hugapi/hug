"""Hug 3 • native interfaces for ordinary Python functions.

Try help(hug.form) for actions, help(hug.table) for paged views and
help(hug.store) for local dataclass collections. Use hug docs --manual
at the terminal for the offline guide.
"""

from typing import TYPE_CHECKING

__all__ = [
    "CLI",
    "UNSET",
    "Abort",
    "Argument",
    "BackgroundTasks",
    "BinaryInput",
    "BinaryOutput",
    "Busy",
    "CliRunner",
    "Command",
    "CommandError",
    "Duration",
    "EffectError",
    "Email",
    "Exit",
    "File",
    "FileResponse",
    "Flag",
    "Group",
    "InputError",
    "Length",
    "MissingParameter",
    "NonEmpty",
    "Option",
    "Page",
    "ParameterConflict",
    "Post",
    "PydanticDatetime",
    "Range",
    "Reference",
    "Response",
    "ServerSentEvent",
    "TestClient",
    "TextAppend",
    "TextArea",
    "TextExclusive",
    "TextInput",
    "TextOutput",
    "Unique",
    "UnknownOption",
    "UploadFile",
    "UsageError",
    "add_middleware",
    "argument",
    "assets",
    "auth",
    "authentication",
    "bind",
    "bounds",
    "call",
    "cli",
    "collection",
    "column",
    "commands",
    "component",
    "config_dir",
    "confirm",
    "console",
    "context_factory",
    "count",
    "debug",
    "debug_with_context",
    "default_input_format",
    "default_output_format",
    "delete",
    "delete_context",
    "directive",
    "directives",
    "echo",
    "effect",
    "effect_policy",
    "effect_worker",
    "effects",
    "ensure",
    "example",
    "exception",
    "extend_api",
    "form",
    "get",
    "handle",
    "head",
    "heading",
    "html",
    "image",
    "inject",
    "launch",
    "lifespan",
    "link",
    "local",
    "markdown",
    "mcp",
    "middleware_class",
    "mount",
    "not_before",
    "not_found",
    "openapi",
    "openapi_for_python_client",
    "option",
    "options",
    "page",
    "parse",
    "patch",
    "post",
    "preview",
    "preview_image",
    "preview_table",
    "progress",
    "progressbar",
    "prompt",
    "prompts",
    "provider",
    "put",
    "pwa",
    "redirect",
    "refresh",
    "reqresp_middleware",
    "request_middleware",
    "require",
    "required_if",
    "requires_positive",
    "response_middleware",
    "route",
    "row",
    "run",
    "run_args",
    "run_if_main",
    "run_public_choices",
    "run_rich",
    "show_argument_default",
    "show_in_errors",
    "sink",
    "site",
    "startup",
    "static",
    "stream",
    "style",
    "table",
    "text",
    "tui",
    "type",
    "types",
    "ui",
    "web",
]

# Keep optional adapters off the ordinary worker import path.
_LAZY = {
    "launch": ("_viewer", "launch"),
    **{
        name: ("_command_files", name)
        for name in (
            "TextOutput",
            "TextInput",
            "TextAppend",
            "TextExclusive",
            "BinaryOutput",
            "BinaryInput",
        )
    },
    "Command": ("_command", "Command"),
    "Flag": ("_command", "Flag"),
    "Option": ("_argument", "Option"),
    "argument": ("_argument", "argument"),
    "show_argument_default": ("_argument", "show_argument_default"),
    "show_in_errors": ("_argument", "show_in_errors"),
    "bounds": ("_argument", "bounds"),
    "count": ("_argument", "count"),
    "option": ("_argument", "option"),
    "prompts": ("_argument", "prompts"),
    "parse": ("_argument", "parse"),
    "Argument": ("_argument", "Argument"),
    "PydanticDatetime": ("_argument", "PydanticDatetime"),
    **{
        name: ("_components", name)
        for name in (
            "Email",
            "File",
            "NonEmpty",
            "Page",
            "TextArea",
            "column",
            "form",
            "heading",
            "image",
            "link",
            "refresh",
            "row",
            "table",
            "text",
        )
    },
    **{name: ("_composition", name) for name in ("bind", "inject")},
    **{
        name: ("_effects", name)
        for name in (
            "EffectError",
            "effect",
            "effect_policy",
            "effect_worker",
            "effects",
            "handle",
            "preview",
        )
    },
    **{name: ("_errors", name) for name in ("Busy", "InputError")},
    **{name: ("_examples", name) for name in ("example",)},
    **{
        name: ("_invariants", name)
        for name in (
            "Duration",
            "Length",
            "Range",
            "not_before",
            "require",
            "required_if",
            "requires_positive",
        )
    },
    **{name: ("_lifespan", name) for name in ("lifespan", "startup")},
    **{
        name: ("_local", name)
        for name in ("call", "context_factory", "delete_context", "local")
    },
    **{name: ("_postconditions", name) for name in ("ensure",)},
    **{name: ("_references", name) for name in ("Reference",)},
    **{
        name: ("_registry", name)
        for name in (
            "UNSET",
            "CLI",
            "Group",
            "assets",
            "cli",
            "commands",
            "delete",
            "get",
            "head",
            "mcp",
            "mount",
            "options",
            "page",
            "patch",
            "post",
            "put",
            "pwa",
            "route",
            "site",
            "stream",
            "ui",
            "web",
        )
    },
    **{
        name: ("_response", name)
        for name in ("BackgroundTasks", "FileResponse", "Response", "redirect")
    },
    **{name: ("_unique", name) for name in ("Unique",)},
    "add_middleware": ("_compat", "add_middleware"),
    "default_input_format": ("_compat", "default_input_format"),
    "default_output_format": ("_compat", "default_output_format"),
    "exception": ("_compat", "exception"),
    "extend_api": ("_compat", "extend_api"),
    "middleware_class": ("_compat", "middleware_class"),
    "not_found": ("_compat", "not_found"),
    "reqresp_middleware": ("_compat", "reqresp_middleware"),
    "request_middleware": ("_compat", "request_middleware"),
    "response_middleware": ("_compat", "response_middleware"),
    "sink": ("_compat", "sink"),
    "static": ("_compat", "static"),
    "Post": ("_content", "Post"),
    "collection": ("_content", "collection"),
    "markdown": ("_content", "markdown"),
    "preview_image": ("_image_proof", "preview_image"),
    "html": ("_pages", "HTML"),
    "ServerSentEvent": ("_streams", "ServerSentEvent"),
    "preview_table": ("_table_proof", "preview_table"),
    "directive": ("directives", "directive"),
    "progress": ("extensions", "progress"),
    "UploadFile": ("input_format", "UploadFile"),
    "component": ("surface", "component"),
    "type": ("types", "create"),
}

if TYPE_CHECKING:
    from . import authentication, directives, types
    from . import authentication as auth
    from . import console as console
    from . import docs as docs
    from . import library as library
    from . import schedule as schedule
    from . import store as store
    from ._argument import Argument as Argument
    from ._argument import Option as Option
    from ._argument import PydanticDatetime as PydanticDatetime
    from ._argument import argument as argument
    from ._argument import bounds as bounds
    from ._argument import count as count
    from ._argument import option as option
    from ._argument import parse as parse
    from ._argument import prompts as prompts
    from ._argument import show_argument_default as show_argument_default
    from ._argument import show_in_errors as show_in_errors
    from ._client import TestClient as TestClient
    from ._command import Command as Command
    from ._command import Flag as Flag
    from ._command_files import (
        BinaryInput,
        BinaryOutput,
        TextAppend,
        TextExclusive,
        TextInput,
        TextOutput,
    )
    from ._commands import CliRunner as CliRunner
    from ._commands import ParameterConflict as ParameterConflict
    from ._commands import UnknownOption as UnknownOption
    from ._commands import UsageError as UsageError
    from ._commands import debug as debug
    from ._commands import debug_with_context as debug_with_context
    from ._commands import run as run
    from ._commands import run_args as run_args
    from ._commands import run_public_choices as run_public_choices
    from ._commands import run_rich as run_rich
    from ._compat import (
        add_middleware,
        default_input_format,
        default_output_format,
        exception,
        extend_api,
        middleware_class,
        not_found,
        reqresp_middleware,
        request_middleware,
        response_middleware,
        sink,
        static,
    )
    from ._components import (
        Email,
        File,
        NonEmpty,
        Page,
        TextArea,
        column,
        form,
        heading,
        image,
        link,
        refresh,
        row,
        table,
        text,
    )
    from ._composition import bind, inject
    from ._content import Post, collection, markdown
    from ._effects import (
        EffectError,
        effect,
        effect_policy,
        effect_worker,
        effects,
        handle,
        preview,
    )
    from ._errors import Busy, InputError
    from ._examples import example
    from ._image_proof import preview_image
    from ._invariants import (
        Duration,
        Length,
        Range,
        not_before,
        require,
        required_if,
        requires_positive,
    )
    from ._lifespan import lifespan, startup
    from ._local import call, context_factory, delete_context, local
    from ._openapi import openapi as openapi
    from ._openapi import openapi_for_python_client as openapi_for_python_client
    from ._openapi import version_diff as version_diff
    from ._pages import HTML as html
    from ._postconditions import ensure
    from ._providers import provider as provider
    from ._references import Reference
    from ._registry import (
        CLI,
        UNSET,
        Group,
        assets,
        cli,
        commands,
        delete,
        get,
        head,
        mcp,
        mount,
        options,
        page,
        patch,
        post,
        put,
        pwa,
        route,
        site,
        stream,
        ui,
        web,
    )
    from ._registry import tui as tui
    from ._response import BackgroundTasks, FileResponse, Response, redirect
    from ._streams import ServerSentEvent
    from ._table_proof import preview_table
    from ._unique import Unique
    from ._viewer import launch as launch
    from .console import Abort as Abort
    from .console import CommandError as CommandError
    from .console import Exit as Exit
    from .console import MissingParameter as MissingParameter
    from .console import config_dir as config_dir
    from .console import confirm as confirm
    from .console import echo as echo
    from .console import progressbar as progressbar
    from .console import prompt as prompt
    from .console import style as style
    from .directives import directive
    from .extensions import progress as progress
    from .input_format import UploadFile
    from .surface import component
    from .types import create as type
else:

    def __getattr__(name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in ("auth", "authentication", "types", "directives"):
            from importlib import import_module

            module = import_module(
                ".authentication" if name == "auth" else "." + name, __name__
            )
            globals()[name] = module
            return module
        if name in (
            "Abort",
            "CommandError",
            "Exit",
            "MissingParameter",
            "console",
            "config_dir",
            "confirm",
            "echo",
            "progressbar",
            "prompt",
            "style",
        ):
            from importlib import import_module

            module = import_module(".console", __name__)
            return module if name == "console" else getattr(module, name)
        if name in _LAZY:
            from importlib import import_module

            module, attribute = _LAZY[name]
            loaded = import_module("." + module, __name__)
            value = getattr(loaded, attribute)
            globals()[name] = value
            return value
        if name == "provider":
            from ._providers import provider

            return provider
        if name in (
            "CliRunner",
            "ParameterConflict",
            "UnknownOption",
            "UsageError",
            "debug",
            "debug_with_context",
            "run",
            "run_args",
            "run_public_choices",
            "run_rich",
        ):
            from . import _commands

            return getattr(_commands, name)
        if name == "TestClient":
            from ._client import TestClient

            return TestClient
        if name == "version_diff":
            from ._openapi import version_diff

            return version_diff
        if name == "openapi_for_python_client":
            from ._openapi import openapi_for_python_client

            return openapi_for_python_client
        if name == "openapi":
            from ._openapi import openapi

            return openapi
        if name in (
            "extensions",
            "surface",
            "test",
            "use",
            "output_format",
            "input_format",
            "middleware",
            "docs",
            "library",
            "schedule",
            "store",
            "tui",
        ):
            from importlib import import_module

            return import_module("." + name, __name__)
        from .extensions import alias

        return alias(name)


def run_if_main(module_name: str, command, /) -> None:
    """End a script with hug.run_if_main(__name__, command).

    On import, do nothing. When executed as __main__, run the function
    or group and exit with its CLI status, just like hug.run(command).
    """
    import builtins

    if builtins.type(module_name) is not str:
        raise TypeError("Pass __name__ as the first argument.")
    if module_name == "__main__":
        from ._commands import run

        run(command)


def __dir__() -> list[str]:
    from .extensions import aliases

    return sorted(
        set(globals())
        | set(__all__)
        | {
            "extensions",
            "input_format",
            "docs",
            "library",
            "schedule",
            "store",
            "surface",
            "tui",
        }
        | set(aliases())
    )

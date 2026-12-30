"""Hug 3 • native interfaces for ordinary Python functions.

Try help(hug.form) for actions, help(hug.table) for paged views and
help(hug.store) for local dataclass collections. Use hug docs --manual
at the terminal for the offline guide.
"""

from typing import TYPE_CHECKING

from . import authentication, directives, types
from . import authentication as auth
from ._compat import (
    API,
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
from ._compat import object_routes as object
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
from ._pages import HTML as html
from ._postconditions import ensure
from ._references import Reference
from ._registry import (
    UNSET,
    Group,
    assets,
    cli,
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
from ._response import BackgroundTasks, FileResponse, Response, redirect, redirect_to
from ._streams import ServerSentEvent
from ._table_proof import preview_table
from ._unique import Unique
from .directives import directive
from .extensions import progress as progress
from .input_format import UploadFile
from .surface import component
from .types import create as type

redirect.to = redirect_to
redirect.permanent = lambda location: redirect_to(location, 301)
redirect.found = lambda location: redirect_to(location, 302)
redirect.see_other = lambda location: redirect_to(location, 303)
redirect.temporary = lambda location: redirect_to(location, 307)

__all__ = [
    "API",
    "UNSET",
    "Argument",
    "BackgroundTasks",
    "Busy",
    "CliRunner",
    "Duration",
    "EffectError",
    "Email",
    "File",
    "FileResponse",
    "Group",
    "InputError",
    "Length",
    "NonEmpty",
    "Option",
    "Page",
    "Post",
    "Range",
    "Reference",
    "Response",
    "ServerSentEvent",
    "TestClient",
    "TextArea",
    "Unique",
    "UploadFile",
    "assets",
    "auth",
    "authentication",
    "bind",
    "call",
    "cli",
    "collection",
    "column",
    "component",
    "context_factory",
    "default_input_format",
    "default_output_format",
    "delete",
    "delete_context",
    "directive",
    "directives",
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
    "lifespan",
    "link",
    "local",
    "markdown",
    "mcp",
    "middleware_class",
    "mount",
    "not_before",
    "not_found",
    "object",
    "openapi",
    "openapi_for_python_client",
    "options",
    "page",
    "patch",
    "post",
    "preview",
    "preview_image",
    "preview_table",
    "progress",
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
    "sink",
    "site",
    "startup",
    "static",
    "stream",
    "table",
    "text",
    "tui",
    "type",
    "types",
    "ui",
    "web",
]

if TYPE_CHECKING:
    from . import docs as docs
    from . import library as library
    from . import schedule as schedule
    from . import store as store
    from ._client import TestClient as TestClient
    from ._commands import Argument as Argument
    from ._commands import CliRunner as CliRunner
    from ._commands import Option as Option
    from ._openapi import openapi as openapi
    from ._openapi import openapi_for_python_client as openapi_for_python_client
    from ._openapi import version_diff as version_diff
    from ._providers import provider as provider
    from ._registry import tui as tui
else:

    def __getattr__(name: str):
        if name == "falcon":
            try:
                import falcon
            except ModuleNotFoundError as exc:
                if exc.name != "falcon":
                    raise
                raise AttributeError(
                    "Install Falcon for hug.falcon or use integer status= codes."
                ) from None
            return falcon
        if name == "provider":
            from ._providers import provider

            return provider
        if name in ("Argument", "CliRunner", "Option"):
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


def __dir__() -> list[str]:
    from .extensions import aliases

    return sorted(
        set(globals())
        | {"docs", "library", "schedule", "store", "tui"}
        | set(aliases())
    )

"""Types for the public decorator API. Decorators preserve the callable signature."""

from typing import Any, Callable, TypeVar
from falcon import *  # type: ignore[import-untyped]
from . import (
    api as api,
    authentication as authentication,
    defaults as defaults,
    directives as directives,
)
from . import (
    exceptions as exceptions,
    format as format,
    input_format as input_format,
    middleware as middleware,
)
from . import output_format as output_format, redirect as redirect, route as route, store as store
from . import test as test, transform as transform, types as types, use as use, validate as validate
from .api import API as API
from .decorators import (
    context_factory as context_factory,
    default_input_format as default_input_format,
    default_output_format as default_output_format,
    delete_context as delete_context,
    directive as directive,
    extend_api as extend_api,
    middleware_class as middleware_class,
    reqresp_middleware as reqresp_middleware,
    request_middleware as request_middleware,
    response_middleware as response_middleware,
    startup as startup,
    wraps as wraps,
)
from .route import object as object, http as http, call as call
from .types import create as type

__version__: str
_F = TypeVar("_F", bound=Callable[..., Any])

def get(urls: Any = ..., **kwargs: Any) -> Callable[[_F], _F]: ...

post = get
put = get
patch = get
delete = get
get_post = get
head = get
options = get
connect = get
trace = get
sink = get
static = get

def cli(*args: Any, **kwargs: Any) -> Callable[[_F], _F]: ...

local = cli
exception = cli
not_found = cli

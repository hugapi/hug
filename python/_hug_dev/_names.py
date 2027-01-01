"""The public names hug-dev adds to hug, and the module that owns each one.

The core asks here for a name it does not own. hug/__init__.py only lists these
names, to say what to install when this package is missing.
"""

from importlib import import_module

PUBLIC = [
    "CLI",
    "MCP",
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
    "Group",
    "InputError",
    "Length",
    "MCPClient",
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

# Nothing here loads before its first use.
OWNERS = {
    "MCP": ("_mcp_app", "MCP"),
    "MCPClient": ("_mcp_app", "MCPClient"),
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
    "Option": ("_argument", "Option"),
    "argument": ("_argument", "argument"),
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
    **{name: ("_example_runs", name) for name in ("example",)},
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
        name: ("_local_calls", name)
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
            "web",
        )
    },
    "ui": ("_ui", "ui"),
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
    **{
        name: ("console", name)
        for name in (
            "Abort",
            "CommandError",
            "Exit",
            "MissingParameter",
            "config_dir",
            "confirm",
            "echo",
            "progressbar",
            "prompt",
            "style",
        )
    },
    **{
        name: ("_commands", name)
        for name in (
            "CliRunner",
            "ParameterConflict",
            "UnknownOption",
            "UsageError",
            "debug",
            "run",
        )
    },
    **{
        name: ("_openapi", name)
        for name in ("openapi", "openapi_for_python_client", "version_diff")
    },
    "TestClient": ("_client", "TestClient"),
    "provider": ("_providers", "provider"),
}

# Public modules that are also reachable as attributes of hug.
MODULES = {
    "auth": "authentication",
    **{
        name: name
        for name in (
            "authentication",
            "console",
            "directives",
            "docs",
            "extensions",
            "input_format",
            "library",
            "middleware",
            "output_format",
            "schedule",
            "store",
            "surface",
            "test",
            "tui",
            "types",
            "use",
        )
    },
}


def load(name):
    if name in OWNERS:
        module, attribute = OWNERS[name]
        return getattr(import_module("hug." + module), attribute)
    if name in MODULES:
        return import_module("hug." + MODULES[name])
    from .extensions import alias

    return alias(name)


def listed():
    from .extensions import aliases

    return {*PUBLIC, *OWNERS, *MODULES, *aliases()}

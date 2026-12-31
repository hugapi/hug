"""Opt-in text tools for hosts without native prompt or resource support."""

import asyncio
import json

GROUPS = {
    "resources": ("list_resources", "read_resource"),
    "prompts": ("list_prompts", "get_prompt"),
}


def names(kinds):
    if not kinds or set(kinds) - GROUPS.keys() or len(kinds) != len(set(kinds)):
        raise ValueError("Select resources or prompts once each")
    return [name for kind in kinds for name in GROUPS[kind]]


def adapters(app, kinds):
    async def call(operation, *args):
        portal, _, routes, _ = app._current.get()
        return await asyncio.wrap_future(
            portal.start_task_soon(routes[operation], *args)
        )

    async def list_resources() -> str:
        """List the published resource URIs and templates."""
        return await call("list_resources")

    async def read_resource(uri: str) -> str:
        """Read one published resource by URI."""
        return await call("read_resource", uri)

    async def list_prompts() -> str:
        """List the published prompts and their arguments."""
        return await call("list_prompts")

    async def get_prompt(name: str, arguments: dict[str, str] | None = None) -> str:
        """Render a published prompt with optional text arguments."""
        return await call("get_prompt", name, arguments)

    functions = {
        fn.__name__: fn
        for fn in (list_resources, read_resource, list_prompts, get_prompt)
    }
    return {name: functions[name] for name in names(kinds)}


def routes(resources, templates, prompts, read, render):
    from mcp.shared.exceptions import McpError
    from pydantic import AnyUrl

    from ._mcp_app import MCP

    async def list_resources():
        return json.dumps(
            [
                *[
                    {
                        "uri": str(r.uri),
                        "name": r.name,
                        "description": r.description,
                        "mime_type": r.mimeType or "text/plain",
                    }
                    for r in resources()
                ],
                *[
                    {
                        "uri_template": r.uriTemplate,
                        "name": r.name,
                        "description": r.description,
                    }
                    for r in templates()
                ],
            ]
        )

    async def read_resource(uri):
        if read is None:
            raise MCP.Error("Unknown resource")
        try:
            parts = (await read(AnyUrl(uri))).contents
        except MCP.Error:
            raise
        except ValueError:
            raise MCP.Error("Unknown resource or invalid arguments") from None

        def content(part):
            # The SDK has already encoded binary contents as base64.
            return part.text if hasattr(part, "text") else part.blob

        if len(parts) == 1:
            return content(parts[0])
        return json.dumps(
            [{"content": content(part), "mime_type": part.mimeType} for part in parts]
        )

    async def list_prompts():
        return json.dumps(
            [
                {
                    "name": p.name,
                    "description": p.description,
                    "arguments": [
                        {
                            "name": a.name,
                            "required": a.required,
                            "description": a.description,
                        }
                        for a in p.arguments or ()
                    ],
                }
                for p in prompts()
            ]
        )

    async def get_prompt(name, arguments):
        if render is None or not any(p.name == name for p in prompts()):
            raise MCP.Error("Unknown prompt")
        try:
            reply = await render(name, arguments)
        except McpError as error:
            raise MCP.Error(error.error.message) from None
        return json.dumps(
            {
                "messages": [
                    {
                        "role": m.role,
                        "content": m.content.text
                        if m.content.type == "text"
                        else m.content.model_dump(
                            mode="json", by_alias=True, exclude_none=True
                        ),
                    }
                    for m in reply.messages
                ]
            }
        )

    return {
        fn.__name__: fn
        for fn in (list_resources, read_resource, list_prompts, get_prompt)
    }

"""Reply types for explicit MCP applications. Requires hug[mcp-sdk].

Protocol types such as Icon and TextContent come from mcp.types.
"""

from mcp.types import Completion, GetPromptResult, PromptMessage, TextContent

from ._mcp_resources import ResourceContent, ResourceResult

__all__ = [
    "Message",
    "PromptResult",
    "ResourceContent",
    "ResourceResult",
]


class Message(PromptMessage):
    """An SDK prompt message with a text or JSON shorthand."""

    def __init__(self, content, role="user"):
        import json

        if isinstance(content, (dict, list)):
            from typing import Any

            from ._projection import compile_result

            content = json.dumps(
                compile_result(Any)(content), ensure_ascii=False, allow_nan=False
            )
        if isinstance(content, str):
            content = TextContent(type="text", text=content)
        super().__init__(role=role, content=content)


class PromptResult(GetPromptResult):
    """A prompt response that can be passed straight to an SDK client."""

    def __init__(self, messages, *, description=None, meta=None):
        if isinstance(messages, str):
            messages = [messages]
        if not isinstance(messages, list):
            raise TypeError("Prompt messages must be str or list")
        super().__init__(
            messages=[
                m if isinstance(m, PromptMessage) else Message(m) for m in messages
            ],
            description=description,
            _meta=meta,
        )


def _reply(value):
    if isinstance(value, GetPromptResult):
        return value
    if isinstance(value, PromptMessage):
        value = [value]
    return PromptResult(value)


def _project_prompt(fn):
    import inspect
    from functools import wraps

    def wire(value):
        return _reply(value).model_dump(mode="json", exclude_none=True)

    if inspect.iscoroutinefunction(fn):

        @wraps(fn)
        async def render(*args, **kwargs):
            return wire(await fn(*args, **kwargs))
    else:

        @wraps(fn)
        def render(*args, **kwargs):
            return wire(fn(*args, **kwargs))

    return render


def _completion(value):
    """Bound a public list of suggestions to one MCP response."""
    if value is None:
        return Completion(values=[])
    if isinstance(value, Completion):
        items = value.values
    else:
        items = value
    if not isinstance(items, (list, tuple)) or not all(
        isinstance(item, str) for item in items
    ):
        raise TypeError("A completion handler must return a list of strings")
    if len(items) > 100:
        total = value.total if isinstance(value, Completion) else None
        return Completion(
            values=list(items[:100]), total=max(total or 0, len(items)), hasMore=True
        )
    return value if isinstance(value, Completion) else Completion(values=list(items))

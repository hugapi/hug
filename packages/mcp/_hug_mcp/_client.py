"""Call the tools of an application in a test, without another process."""

import datetime
import json
from dataclasses import make_dataclass
from types import SimpleNamespace
from typing import Any, Self

from ._server import MCP, Session, _more


class _Record(dict[str, Any]):
    """Plain data whose names can be read as attributes too."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class MCPClient:
    """Use as a context manager: async with hug.MCPClient(app) as client."""

    def __init__(self, target: MCP, **more: Any) -> None:
        for setting in more:
            raise _more(f"Client({setting}=)")
        if not isinstance(target, MCP):
            raise _more("Client for another server")
        self._target = target
        self._session: Session | None = None
        self._sent = 0
        self._schemas: dict[str, Any] | None = None
        self.initialize_result: Any = None

    async def __aenter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("Client already started.")
        self._session = Session(self._target)
        self.initialize_result = self._ask(
            "initialize",
            protocolVersion="2025-11-25",
            capabilities={},
            clientInfo={"name": "hug", "version": "1"},
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._session = None

    def _ask(self, method, **given):
        """Everything goes through JSON, as it does with a real client."""
        if self._session is None:
            raise RuntimeError("Connect the MCP client first")
        self._sent += 1
        message = {"jsonrpc": "2.0", "id": self._sent, "method": method}
        sent = json.loads(json.dumps(message | {"params": given}, allow_nan=False))
        reply = json.loads(json.dumps(self._session.answer(sent), allow_nan=False))
        if "error" in reply:
            raise MCP.Error(reply["error"]["message"])
        return _named(reply["result"])

    async def ping(self) -> None:
        self._ask("ping")

    async def list_tools(self) -> list[Any]:
        tools = self._ask("tools/list")["tools"]
        self._schemas = {tool["name"]: tool.get("outputSchema") for tool in tools}
        for tool in tools:
            for name in ("description", "outputSchema", "annotations"):
                tool.setdefault(name, None)
        return list(tools)

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        raise_on_error: bool = True,
    ) -> Any:
        """Return data, structured_content and content, or raise MCP.Error."""
        if self._schemas is None:
            await self.list_tools()
        reply = self._ask("tools/call", name=name, arguments=arguments)
        meta, text = reply.get("_meta"), [part["text"] for part in reply["content"]]
        if reply["isError"] and raise_on_error:
            early = (meta or {}).get("hug/error") == "invalid_arguments"
            raise (MCP.InvalidArguments if early else MCP.Error)(text[0])
        value = reply.get("structuredContent")
        schema = (self._schemas or {}).get(name) or {}
        if reply["isError"]:
            schema = {}
        if schema.get("x-fastmcp-wrap-result") and value:
            value, schema = value["result"], schema["properties"]["result"]
        return SimpleNamespace(
            data=_typed(value, schema),
            structured_content=reply.get("structuredContent"),
            content=reply["content"],
            is_error=reply["isError"],
            meta=meta,
            raw=reply,
        )


def _named(value):
    if isinstance(value, dict):
        return _Record((key, _named(item)) for key, item in value.items())
    return [_named(item) for item in value] if isinstance(value, list) else value


def _typed(value, schema):
    """Give dates and records back as Python values, by what the tool declares."""
    if "anyOf" in schema:
        kept = [part for part in schema["anyOf"] if part != {"type": "null"}]
        schema = kept[0] if len(kept) == 1 and value is not None else {}
    if isinstance(value, dict):
        inside = schema.get("properties", {})
        other = schema.get("additionalProperties") or {}
        found = {k: _typed(v, inside.get(k, other)) for k, v in value.items()}
        if inside and all(name.isidentifier() for name in inside):
            return make_dataclass("MCPRecord", list(inside), frozen=True)(**found)
        return _Record(found)
    if isinstance(value, list):
        if "prefixItems" in schema:
            pairs = zip(value, schema["prefixItems"], strict=True)
            return tuple(_typed(item, part) for item, part in pairs)
        return [_typed(item, schema.get("items") or {}) for item in value]
    kinds = {
        "date": datetime.date,
        "time": datetime.time,
        "date-time": datetime.datetime,
    }
    kind = kinds.get(schema.get("format", ""))
    return kind.fromisoformat(value) if kind and type(value) is str else value

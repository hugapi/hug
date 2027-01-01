"""Offer functions as MCP tools. Applications reach this through `import hug`."""

import hug

hug._match("3.0.0a3")

from ._client import MCPClient
from ._server import MCP

__all__ = ["MCP", "MCPClient"]

"""Run with hug[mcp] as a stdio server."""

from invoice import invoice

import hug

app = hug.MCP("shop")
app.tool()(invoice)

if __name__ == "__main__":
    app.run()

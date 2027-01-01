"""Run with hug[mcp] as a stdio server."""
import hug
from invoice import invoice

app=hug.MCP("shop")
app.tool()(invoice)

if __name__=="__main__":
    app.run()

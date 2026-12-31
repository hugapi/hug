"""Run the same small MCP programs with FastMCP and Hug and compare their output.

python research/fastmcp/compare.py FASTMCP_PYTHON HUG_PYTHON

Each argument is an interpreter with that library installed. Every program is
complete. Line counts exclude blank lines.
"""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

PAIRS = {
    "tool": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
mcp = FastMCP("Demo")
@mcp.tool
def add(a: int, b: int = 2) -> int:
    '''Add.'''
    return a + b
async def main():
    async with Client(mcp) as client:
        print((await client.call_tool("add", {"a": 1})).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool
def add(a: int, b: int = 2) -> int:
    '''Add.'''
    return a + b
async def main():
    async with MCPClient(app) as client:
        print((await client.call_tool("add", {"a": 1})).data)
asyncio.run(main())
""",
    ),
    "resource template": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
mcp = FastMCP("Demo")
@mcp.resource("user://{id}/profile", mime_type="application/json")
def profile(id: str) -> dict:
    return {"id": id}
async def main():
    async with Client(mcp) as client:
        print((await client.read_resource("user://7/profile"))[0].text.replace(" ", "").replace("\n", ""))
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.resource("user://{id}/profile", mime_type="application/json")
def profile(id: str) -> dict:
    return {"id": id}
async def main():
    async with MCPClient(app) as client:
        print((await client.read_resource("user://7/profile"))[0].text.replace(" ", "").replace("\n", ""))
asyncio.run(main())
""",
    ),
    "prompt messages": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
from fastmcp.prompts import Message
mcp = FastMCP("Demo")
@mcp.prompt
def debug(error: str) -> list[Message]:
    return [Message(error), Message("Tell me more", role="assistant")]
async def main():
    async with Client(mcp) as client:
        print([(m.role, m.content.text) for m in (await client.get_prompt("debug", {"error": "E1"})).messages])
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
from hug.mcp_protocol import Message
app = MCP("Demo")
@app.prompt
def debug(error: str) -> list[Message]:
    return [Message(error), Message("Tell me more", role="assistant")]
async def main():
    async with MCPClient(app) as client:
        print([(m.role, m.content.text) for m in (await client.get_prompt("debug", {"error": "E1"})).messages])
asyncio.run(main())
""",
    ),
    "progress+log": (
        r"""
import asyncio
from fastmcp import Client, Context, FastMCP
mcp = FastMCP("Demo")
@mcp.tool
async def work(ctx: Context) -> str:
    await ctx.info("Starting")
    await ctx.report_progress(1, 2, "half")
    return "done"
async def progress(value, total, message):
    print(value, total, message)
async def log(message):
    print(message.level, message.data["msg"])
async def main():
    async with Client(mcp, progress_handler=progress, log_handler=log) as client:
        print((await client.call_tool("work")).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool
async def work() -> str:
    await app.info("Starting")
    await app.progress(1, "half", total=2)
    return "done"
async def progress(value, total, message):
    print(value, total, message)
async def log(message):
    print(message.level, message.data["msg"])
async def main():
    async with MCPClient(app, progress_callback=progress, logging_callback=log) as client:
        print((await client.call_tool("work")).data)
asyncio.run(main())
""",
    ),
    "elicitation": (
        r"""
import asyncio
from fastmcp import Client, Context, FastMCP
mcp = FastMCP("Demo")
@mcp.tool
async def book(ctx: Context) -> str:
    reply = await ctx.elicit("Day?", ["Fri", "Sat"])
    return reply.data if reply.action == "accept" else "none"
async def answer(message, response_type, params, context):
    return {"value": "Fri"}
async def main():
    async with Client(mcp, elicitation_handler=answer, mode="legacy") as client:
        print((await client.call_tool("book")).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
from mcp.types import ElicitResult
app = MCP("Demo")
@app.tool
async def book() -> str:
    reply = await app.elicit("Day?", ["Fri", "Sat"])
    return reply.data if reply.action == "accept" else "none"
async def answer(context, params):
    return ElicitResult(action="accept", content={"value": "Fri"})
async def main():
    async with MCPClient(app, elicitation_callback=answer) as client:
        print((await client.call_tool("book")).data)
asyncio.run(main())
""",
    ),
    "lifespan": (
        r"""
import asyncio
from fastmcp import Client, Context, FastMCP
from fastmcp.server.lifespan import lifespan
@lifespan
async def db(server):
    yield {"db": "ready"}
mcp = FastMCP("Demo", lifespan=db)
@mcp.tool
def status(ctx: Context) -> str:
    return ctx.lifespan_context["db"]
async def main():
    async with Client(mcp) as client:
        print((await client.call_tool("status")).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
async def db(app):
    yield {"db": "ready"}
app = MCP("Demo", lifespan=db)
@app.tool
def status() -> str:
    return app.state["db"]
async def main():
    async with MCPClient(app) as client:
        print((await client.call_tool("status")).data)
asyncio.run(main())
""",
    ),
    "mount": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
mcp = FastMCP("Main")
child = FastMCP("Child")
@child.tool
def ping() -> str:
    return "pong"
mcp.mount(child, namespace="kid")
async def main():
    async with Client(mcp) as client:
        print([t.name for t in await client.list_tools()])
        print((await client.call_tool("kid_ping")).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Main")
child = MCP("Child")
@child.tool
def ping() -> str:
    return "pong"
app.mount(child, "kid")
async def main():
    async with MCPClient(app) as client:
        print([t.name for t in await client.list_tools()])
        print((await client.call_tool("kid_ping")).data)
asyncio.run(main())
""",
    ),
    "public error": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
mcp = FastMCP("Demo")
@mcp.tool
def buy() -> str:
    raise ToolError("Sold out")
async def main():
    async with Client(mcp) as client:
        reply = await client.call_tool("buy", raise_on_error=False)
        print(reply.is_error, reply.content[0].text)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool
def buy() -> str:
    raise MCP.Error("Sold out")
async def main():
    async with MCPClient(app) as client:
        reply = await client.call_tool("buy", raise_on_error=False)
        print(reply.is_error, reply.content[0].text)
asyncio.run(main())
""",
    ),
    "image+result": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image
mcp = FastMCP("Demo")
@mcp.tool
def pic() -> Image:
    return Image(data=b"abc", format="png")
@mcp.tool
def order() -> ToolResult:
    return ToolResult("Ordered", structured_content={"n": 2})
async def main():
    async with Client(mcp) as client:
        block = (await client.call_tool("pic")).content[0]
        print(block.type, block.data)
        reply = await client.call_tool("order")
        print(reply.content[0].text, reply.structured_content)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool
def pic() -> MCP.Image:
    return MCP.Image(b"abc", "png")
@app.tool
def order() -> MCP.Result:
    return MCP.Result("Ordered", {"n": 2})
async def main():
    async with MCPClient(app) as client:
        block = (await client.call_tool("pic")).content[0]
        print(block.type, block.data)
        reply = await client.call_tool("order")
        print(reply.content[0].text, reply.structured_content)
asyncio.run(main())
""",
    ),
    "tag filter": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
mcp = FastMCP("Demo")
@mcp.tool(tags={"public"})
def one() -> int:
    return 1
@mcp.tool(tags={"admin"})
def two() -> int:
    return 2
mcp.enable(tags={"public"}, only=True)
async def main():
    async with Client(mcp) as client:
        print([t.name for t in await client.list_tools()])
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool(tags={"public"})
def one() -> int:
    return 1
@app.tool(tags={"admin"})
def two() -> int:
    return 2
app.enable(tags={"public"}, only=True)
async def main():
    async with MCPClient(app) as client:
        print([t.name for t in await client.list_tools()])
asyncio.run(main())
""",
    ),
    "openapi": (
        r"""
import asyncio
import httpx
from fastmcp import Client, FastMCP
spec = {"openapi": "3.1.0", "info": {"title": "S", "version": "1"}, "paths": {"/stock/{sku}": {"get": {"operationId": "stock", "parameters": [{"name": "sku", "in": "path", "required": True, "schema": {"type": "string"}}], "responses": {"200": {"description": "ok"}}}}}}
http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"path": r.url.path})))
mcp = FastMCP.from_openapi(spec, http)
async def main():
    async with Client(mcp) as client:
        print((await client.call_tool("stock", {"sku": "pen"})).structured_content)
asyncio.run(main())
""",
        r"""
import asyncio
import httpx
from hug import MCP, MCPClient
spec = {"openapi": "3.1.0", "info": {"title": "S", "version": "1"}, "paths": {"/stock/{sku}": {"get": {"operationId": "stock", "parameters": [{"name": "sku", "in": "path", "required": True, "schema": {"type": "string"}}], "responses": {"200": {"description": "ok"}}}}}}
http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"path": r.url.path})))
app = MCP.from_openapi(spec, http, "stock")
async def main():
    async with MCPClient(app) as client:
        print((await client.call_tool("stock", {"sku": "pen"})).structured_content)
asyncio.run(main())
""",
    ),
    "client roots and ping": (
        r"""
import asyncio
from fastmcp import Client, FastMCP
mcp = FastMCP("Demo")
@mcp.tool
def x() -> str:
    return "ok"
async def main():
    async with Client(mcp, roots=["file:///tmp"], mode="legacy") as client:
        print(await client.ping() is not None)
        print((await client.call_tool("x")).data)
asyncio.run(main())
""",
        r"""
import asyncio
from hug import MCP, MCPClient
app = MCP("Demo")
@app.tool
def x() -> str:
    return "ok"
async def main():
    async with MCPClient(app, roots=["file:///tmp"]) as client:
        print(await client.ping() is not None)
        print((await client.call_tool("x")).data)
asyncio.run(main())
""",
    ),
}


def run(job):
    python, source = job
    done = subprocess.run(
        [python, "-I", "-c", source],
        capture_output=True,
        check=False,
        text=True,
        timeout=90,
    )
    return done.returncode, done.stdout, done.stderr


def main(fastmcp, hug):
    jobs = [job for a, b in PAIRS.values() for job in ((fastmcp, a), (hug, b))]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, jobs))
    failed = 0
    for i, (name, sources) in enumerate(PAIRS.items()):
        left, right = results[2 * i : 2 * i + 2]
        same = left[0] == right[0] == 0 and left[1] == right[1] != ""
        failed += not same
        sizes = [sum(bool(x.strip()) for x in s.splitlines()) for s in sources]
        print(
            f"{name:24} {'same' if same else 'DIFFERENT':10} {sizes[0]:3} {sizes[1]:3}"
        )
        if not same:
            print(left, right, sep="\n")
    return failed


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))

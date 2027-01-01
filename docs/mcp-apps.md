# Build an MCP application

`hug mcp tools.py` serves the functions already in a file. Use `hug.MCP` when
tools, resources and prompts belong in one named server. Your functions stay
ordinary Python. Only what you register is published.

Install `hug[mcp-sdk]`. Every Python block below runs on its own.

## Start with three functions

Save this as `books.py`.

```python
from hug import MCP

app = MCP("Books", instructions="Check stock before ordering.")


@app.tool
def copies(title: str, count: int = 1) -> dict[str, int]:
    """Count copies of a book."""
    return {title: count}


@app.resource("book://title/{name}")
def title(name: str) -> str:
    return name.title()


@app.prompt
def recommend(topic: str = "history") -> str:
    return f"Recommend a book about {topic}."


assert copies("Dune") == {"Dune": 1}

if __name__ == "__main__":
    app.run()
```

```sh
hug mcp books.py --preview   # list what would be served, without importing it
python books.py              # serve over stdio
```

`hug mcp books.py` also serves it and checks the imported catalog against the
preview. That check needs one module-level application with literal names and
URIs. Use `python books.py` for a catalog built at runtime, including one that
calls `mount`, `enable` or `disable`.

Type hints and docstrings become the public schema, including argument help from
Google, NumPy and Sphinx docstrings. Give a tool another public name with
`@app.tool("find")`. `title=`, `tags=`, `annotations=` and `icons=` describe it
to clients.

## Test it in memory

`MCPClient` connects to an application without a process or a socket.

```python
import asyncio
from dataclasses import dataclass

from hug import MCP, MCPClient

app = MCP()


@dataclass
class Book:
    title: str
    pages: int


@app.tool
def find(title: str) -> Book:
    if title != "Dune":
        raise MCP.Error("No such book")
    return Book(title, 612)


async def check():
    async with MCPClient(app) as client:
        assert (await client.call_tool("find", {"title": "Dune"})).data.pages == 612
        reply = await client.call_tool("find", {"title": "?"}, raise_on_error=False)
        assert reply.is_error
        assert reply.content[0].text == "No such book"


asyncio.run(check())
```

`.data` is the decoded Python value. `.structured_content` and `.content` hold
the wire values. For a single request, `await app.call_tool(...)`,
`await app.read_resource(uri)` and `await app.render_prompt(...)` each open and
close their own session.

Only `MCP.Error` messages reach the caller. Any other exception produces a
generic failure. A failed or timed-out call may already have changed something,
so check before you retry it.

## Return files, images and several blocks

Return `bytes` from a resource for binary data. Return `MCP.Image(data, "png")`
or `MCP.Image.read("chart.png")` from a tool. Use `MCP.Result` when the text a
person reads differs from the structured data, and the types in
`hug.mcp_protocol` for conversations and multi-part resources.

```python
import asyncio

from hug import MCP
from hug.mcp_protocol import Message, ResourceContent, ResourceResult

app = MCP()


@app.tool
def order(count: int) -> MCP.Result:
    return MCP.Result(f"Ordered {count} copies", {"count": count})


@app.resource("report://{name}")
def report(name: str) -> ResourceResult:
    return ResourceResult(
        [
            ResourceContent(name),
            ResourceContent(b"\x00\x01", mime_type="application/octet-stream"),
        ]
    )


@app.prompt
def review(code: str) -> list[Message]:
    return [Message(f"Review {code}"), Message("What worries you?", role="assistant")]


async def check():
    assert (await app.call_tool("order", {"count": 2})).data == {"count": 2}
    assert len((await app.read_resource("report://may")).contents) == 2
    assert len((await app.render_prompt("review", {"code": "x = 1"})).messages) == 2


asyncio.run(check())
```

Resource templates accept `{id}` for one segment, `{path*}` for several and
`{?limit}` for optional query fields. The decoded text is untrusted. Validate it
before using it in a path or a query.

`MCP.Result([...])` accepts any content blocks from `mcp.types`, such as audio
or an embedded file. When one tool needs another function's value, call the
Python function. `app.read_resource` always opens a new session.

## Talk to the caller during a tool

Use the application itself. There is no context parameter to add.

```python
import asyncio

from mcp.types import ElicitResult

from hug import MCP, MCPClient

app = MCP()


@app.tool
async def book_table() -> str:
    await app.info("Checking tables")
    await app.progress(1, "Found one", total=2)
    answer = await app.elicit("Which evening?", ["Friday", "Saturday"])
    if answer.action != "accept":
        return "Nothing booked"
    return f"Booked for {answer.data}"


async def choose(context, params):
    return ElicitResult(action="accept", content={"value": "Friday"})


async def check():
    async with MCPClient(app, elicitation_callback=choose) as client:
        assert (await client.call_tool("book_table")).data == "Booked for Friday"


asyncio.run(check())
```

Messages, log text and questions go to the client, so keep private values out.
Never ask for a password this way. `hug.progress` still works and sends only the
fraction. The second argument to `elicit` can be a type, a list of choices, a
flat dataclass or a Pydantic model.

For any other protocol feature, `await app.with_context(callback)` passes your
callback the SDK's own request context, including its session. Ask the client's
model a question with `context.session.create_message(...)` or read its folders
with `context.session.list_roots()`.

## Share a database or client

An async generator owns resources for as long as the server runs. Tools read the
yielded value from `app.state`.

```python
import asyncio

from hug import MCP

events = []


async def resources(app):
    events.append("open")
    try:
        yield {"greeting": "Hello"}
    finally:
        events.append("closed")


app = MCP(lifespan=resources)


@app.tool
def greet(name: str) -> str:
    return f"{app.state['greeting']}, {name}"


assert asyncio.run(app.call_tool("greet", {"name": "Ada"})).data == "Hello, Ada"
assert events == ["open", "closed"]
```

## Serve over HTTP

`app.run(transport="http", bearer=os.environ["MCP_TOKEN"])` starts a local
Uvicorn server at `/mcp`. Install `uvicorn` first. `app.http_app(...)` returns
the ASGI application for another host. Both need a credential check. Use
`bearer=` for one shared token or `authorize=` to verify each request yourself.

A `ContextVar` set by `authorize` is visible to the tool it admits. This is how
a tool learns who is calling.

```python
from contextvars import ContextVar

from hug import MCP

caller = ContextVar("caller")
USERS = {"Bearer demo-token": "Ada"}  # Replace with your token verifier.
app = MCP("Notes")


def authorize(header):
    user = USERS.get(header)
    caller.set(user)
    return user is not None


@app.tool
def whoami() -> str:
    return caller.get()


asgi = app.http_app(host="notes.example.org", authorize=authorize)
```

The lifespan runs once per host process. Each request is otherwise independent
and limited to 64 KiB. Progress and log messages are dropped over HTTP. Questions
to the caller, `show` and `hide` need stdio or an in-memory session.

To mount it in Starlette or FastAPI, build it with `prefix="/ai"`, use
`Mount("/ai", app=asgi)` and pass the parent `lifespan=asgi.lifespan`.

Hug has no OAuth provider. Verify tokens in `authorize` or in
front of the server. The [HTTP rules](mcp.md#opt-into-streamable-http-on-asgi)
for hosts, origins and request size apply here too.

## Connect to a server

`MCPClient` takes one of four targets.

| Target | Connection |
| --- | --- |
| `MCPClient(app)` | In memory |
| `MCPClient(Path("books.py"))` | Runs a trusted script with this Python |
| `MCPClient(StdioServerParameters(command="npx", args=[...]))` | Runs any trusted command, using the type from `mcp` |
| `MCPClient("https://example.org/mcp", bearer=token)` | Streamable HTTP |

For other headers, OAuth or TLS settings, pass `http=` an `httpx.AsyncClient`
you configured. You also close it. `timeout=`, `progress_callback=`, `roots=`
and `sampling_handler=` cover the common client duties, and any SDK session
callback works by name. `client.session` is the initialized SDK session.

## Combine servers and choose what is public

```python
import asyncio

from hug import MCP

books = MCP("Books")
shop = MCP("Shop")


@books.tool(tags={"public"})
def find(title: str) -> str:
    return title


@books.tool(tags={"staff"})
def restock(title: str) -> str:
    return title


shop.mount(books, "books")
shop.enable(tags={"public"}, only=True)

assert [tool.name for tool in asyncio.run(shop.list_tools())] == ["books_find"]
```

`mount` copies the child's registrations at that moment, so register first.
Name collisions fail. `enable` and `disable` choose what later connections see.
They are menus, not permissions. Check authority in the function.

For a long catalog, start small and let the model ask for more.

```python
import asyncio

from hug import MCP, MCPClient

app = MCP()


@app.tool(hidden=True, tags={"reports"})
def yearly_report(year: int) -> str:
    return f"Report for {year}"


@app.tool
async def open_reports() -> str:
    """Make the reporting tools available."""
    await app.show(tags={"reports"})
    return "Reporting tools are ready"


async def check():
    async with MCPClient(app) as client:
        assert [t.name for t in await client.list_tools()] == ["open_reports"]
        await client.call_tool("open_reports")
        assert len(await client.list_tools()) == 2


asyncio.run(check())
```

This changes one connection. `app.hide` and `app.reset` reverse it.

Two more tools for awkward clients and upgrades:

- `app.as_tools("resources", "prompts")` offers those groups as tools to clients
  that only support tools.
- Register the same name with `version="1"` and `version="2"` to keep both.
  Clients get the newest. `app.versions("<2")` selects an older catalog to serve
  or test.

## Expose part of an existing API

Name each public OpenAPI operation. Nothing else in the document is published.

```python
import asyncio

import httpx

from hug import MCP

spec = {
    "openapi": "3.1.0",
    "info": {"title": "Stock", "version": "1"},
    "paths": {
        "/stock/{sku}": {
            "get": {
                "operationId": "stock",
                "parameters": [
                    {
                        "name": "sku",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {"200": {"description": "Stock level"}},
            }
        }
    },
}


async def check():
    upstream = httpx.MockTransport(lambda r: httpx.Response(200, json={"left": 3}))
    async with httpx.AsyncClient(
        base_url="https://stock.example.org", transport=upstream
    ) as http:
        app = MCP.from_openapi(spec, http, "stock")
        assert (await app.call_tool("stock", {"sku": "pen"})).data == {"left": 3}


asyncio.run(check())
```

Use `"GET /stock/{sku}"` for an operation without an ID. The HTTP client holds
the base URL and credentials. Header parameters never become tool inputs. Set a
required one on the client. Redirects are not followed, and an error response
body is withheld. A reply that breaks the documented schema is an error. Pass
`validate_output=False` when the document is wrong. Write an ordinary tool when a call needs its own permission
check or a reshaped answer.

## Coming from FastMCP

| FastMCP | Hug |
| --- | --- |
| `FastMCP("name")` | `MCP("name")` |
| `@mcp.tool`, `@mcp.resource(uri)`, `@mcp.prompt` | The same decorators |
| `ctx: Context`, `await ctx.info(...)` | `await app.info(...)` |
| `await ctx.report_progress(1, 2)` | `await app.progress(1, total=2)` |
| `await ctx.elicit("City?", str)` | `await app.elicit("City?", str)` |
| `ctx.lifespan_context["db"]` | `app.state["db"]` |
| `raise ToolError("...")` | `raise MCP.Error("...")` |
| `ToolResult(...)`, `Image(...)` | `MCP.Result(...)`, `MCP.Image(...)` |
| `Client(mcp)` | `MCPClient(app)` |
| `mcp.mount(child, namespace="x")` | `app.mount(child, "x")` |
| `FastMCP.from_openapi(spec, client)` | `MCP.from_openapi(spec, client, "operation_id")` |
| `mcp.run(transport="http")` | `app.run(transport="http", bearer=token)` |

Hug differs on purpose in a few places. Unexpected exception text stays private.
HTTP always checks a credential. OpenAPI operations are chosen one at a time.

Hug does not include OAuth or JWT providers, proxying of remote servers, a
middleware layer, background MCP tasks, server-side stateful HTTP sessions,
one client for several servers, Prefab UI or MCP tracing. Calls to one server run
one at a time, including over HTTP. It uses version 1 of the MCP SDK and the
protocol that SDK supports.

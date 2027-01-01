# Use a Python function from an MCP client

This guide exposes functions from a file with the `hug mcp` command. To group
tools, resources and prompts in one server, or to connect to one from Python,
see [Build an MCP application](mcp-apps.md).

See the [Linux alpha scope and shipping walkthrough](alpha.md) for the staged build and platform limits.

Install the local candidate wheel with its optional MCP SDK in a fresh
Python 3.12 environment. Stage the matching SDK dependencies alongside the wheel.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[mcp-sdk]==3.0.0a3"
```

Save this as `tools.py` in a new project.

```python
__all__ = ["calculate_shipping"]


def calculate_shipping(weight: float, international: bool = False) -> float:
    """Calculate shipping cost for a package."""
    if weight < 0:
        raise ValueError("Negative weight")
    return weight * (4.50 if international else 1.25)


def helper():
    raise AssertionError("This is an implementation detail")
```

Review the selection without importing the application. The preview lists
sources, mode and exclusions. Use `inspect` for the signature. Neither needs the SDK.

```sh
hug mcp . --preview
hug inspect tools.py:calculate_shipping
```

## Connect over local stdio

In a client that reads `mcpServers`, replace all three absolute paths below.
Use the same environment for the Hug executable and the project interpreter.
A client launches the server and communicates over its pipes. Starting it
in a terminal by hand waits for protocol messages.

```json
{
  "mcpServers": {
    "shipping": {
      "command": "/path/to/.venv/bin/hug",
      "args": ["mcp", "/path/to/project/tools.py:calculate_shipping"],
      "env": {"HUG_PYTHON": "/path/to/.venv/bin/python"}
    }
  }
}
```

List tools and call `calculate_shipping` with `{"weight":10}`. Expect
`structuredContent` equal to `{"result":12.5}`. Add `"international":true`
to get `{"result":45.0}`. There is also a JSON text result for older clients.
Close the client connection to stop the server.

From the project directory, these commands select the same function. The
directory command names it `tools_calculate_shipping` and includes other
eligible modules. The first four keep the name `calculate_shipping`.

```sh
hug mcp calculate_shipping
hug mcp tools.py:calculate_shipping
hug mcp tools.py --tool calculate_shipping
hug mcp tools.py
hug mcp .
```

A directory [recursively selects modules](project-discovery.md#upgrading-mcp-clients). Use `hug mcp tools.py` to keep the old scope and names. A plain file now infers eligible
public functions. New helpers can become callable on restart. Limit inference
with a literal `__all__` or replace it with `@hug.mcp()` registrations.
Use `--explicit` to require registrations and repeat `--tool NAME` to narrow
that set. See the [migration guide](six-interfaces.md).

## Check mixed inputs

Add `labels.py` with `def label(code): return code`. Preview the directory,
then list tools through the SDK. Call `labels_label` with `{"code":"007"}`.
The result retains the leading zeros. A number is invalid here. Supported
adjacent stubs and annotations take precedence over the text fallback.
Private, sensitive and reserved inputs need a separate review. A variadic
parameter needs a wrapper with named inputs. A bad tool stops the launch.
To isolate the shipping calculation, use `hug mcp . --tool tools_calculate_shipping`.
Preview reads source. It cannot prove imports, runtime registrations,
annotation resolution or SDK availability.

## What a client can see and do

- Serve only trusted source. Startup imports the selected file and evaluates
  runtime annotations. Discovery never runs handlers or example assertions.
  Review imports, docstrings, public defaults, example inputs and output fields.
  Application stdout goes to stderr and clients may log it.
- Choose ordinary top-level functions with public names. Private inputs
  with defaults remain internal. Inference excludes imports, registered handlers,
  providers, callbacks and lifespan hooks. Module lifespans surround the session. A protected HTTP route cannot be converted into a tool by dropping
  its authorization. Keep any authority and access checks in the application.
- Hug uses its live signature resolver, JSON binder and result projection.
  An adjacent `tools.pyi` can supply compatible missing annotations.
  Public `@hug.example` inputs except expected failures appear in the input
  schema. Use `hug test NAME` to run assertions. Output schemas describe
  supported declared types. An unknown result shape leaves `result` open.
- A tool annotated `-> datetime` may return a value without a time zone, as an
  HTTP route may. Hug sends it unchanged and adds no zone.
- Calls run serially. A tool can write to disk or contact other services.
  No read-only guarantee is inferred. A rejected argument returns a field
  correction. An application exception returns a tool error without the
  exception text. Check the outcome before retrying after a failure or a
  lost connection. Restart the server to load source changes.

## Verify with a separate client

In an empty directory with Node.js and npm, install the TypeScript SDK with
`npm install @modelcontextprotocol/sdk@1`. Save the following as `check.mjs`
and run `node check.mjs /path/to/.venv/bin/hug /path/to/project/tools.py`
from the activated environment.

```js
import assert from "node:assert/strict";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

const [command, file] = process.argv.slice(2);
const client = new Client({ name: "shipping-check", version: "1" });
try {
  await client.connect(new StdioClientTransport({ command, args: ["mcp", file] }));
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map(t => t.name), ["calculate_shipping"]);
  const [tool] = tools;
  assert.deepEqual(tool.inputSchema.required, ["weight"]);
  assert.equal(tool.inputSchema.properties.international.default, false);
  const call = args => client.callTool({ name: tool.name, arguments: args });
  assert.deepEqual((await call({ weight: 10 })).structuredContent, { result: 12.5 });
  assert.deepEqual((await call({ weight: 10, international: true })).structuredContent,
                   { result: 45 });
  assert.equal((await call({ weight: "ten" })).isError, true);
  assert.equal((await call({ weight: -1 })).isError, true);
  console.log("Shipping checks passed");
} finally {
  await client.close();
}
```

## Follow a tool call

Pass a progress callback to the MCP client to request progress on this call.
Synchronous and asynchronous tools can call `hug.progress(fraction, message)`
or iterate over `hug.progress(items)`. The stdio adapter reports increasing
fractions with a total of 1. It drops message text and sends at most one
update per percentage point. Without a progress token it sends nothing.
Treat the fraction itself as observable. Check access before reporting it.

```python
async def show(progress, total, message):
    print(f"{progress:.0%}")

result = await client.call_tool("refresh", {}, progress_callback=show)
```

A tool can explicitly relay authorized progress from a durable run.
Check the caller and job again on each event. Ignore heartbeats and omit
all arguments, log text, checkpoint contents and raw results. Use the
final tool result to determine success. Losing a listener does not grant
permission to repeat the operation or cancel a durable run.

## Cancel a tool call

An MCP cancellation notification asks the active tool to stop. Use
`hug.extensions.check_cancelled()` between units of work or call
`hug.progress`, which also checks for cancellation. The client can receive
a cancellation response while the handler is still cleaning up. The server
waits for the handler to return before starting another tool. A handler
that never checks can keep running. Cancellation cannot undo a write or
stop a separately submitted job. Use an authorized task control for that.

## Opt into Streamable HTTP on ASGI

For a local client that speaks MCP over HTTP, add `import hug` and put
`@hug.mcp()` directly above `calculate_shipping` in the original `tools.py`.
Review the selection with `hug mcp tools.py --explicit --tool calculate_shipping --preview`.
The [ASGI adapter](asgi.md) requires a separate opt-in for HTTP. The
ordinary `hug mcp` command continues to use stdio.

Install `asgi-lifespan` for this check alongside `hug[mcp-sdk]`. Save the
following as `check_http.py` beside `tools.py` and run `python check_http.py`.
It uses the SDK client in process and opens no socket. The one-time test
credential exists only in this process.

```python
import asyncio
import secrets

import httpx
from asgi_lifespan import LifespanManager
from hug.mcp_http import Application
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import tools

credential = "Bearer " + secrets.token_urlsafe()


def authorize(header):
    return header is not None and secrets.compare_digest(header, credential)


app = Application(
    tools, host="testserver", tools=["calculate_shipping"], authorize=authorize
)


async def check():
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            headers={"Authorization": credential},
        ) as http,
        streamable_http_client("http://testserver/mcp", http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as client,
    ):
        await client.initialize()
        assert [t.name for t in (await client.list_tools()).tools] == ["calculate_shipping"]
        reply = await client.call_tool("calculate_shipping", {"weight": 10})
        assert reply.structuredContent == {"result": 12.5}


asyncio.run(check())
```

Pass a trusted source module and a nonempty list or tuple of registered
MCP names. Adding a registration cannot expand this list. The wrapper
also serves that module's explicit HTTP routes with their own policies.
It runs the module lifespan once. Use a dedicated module for MCP alone.
Each tool uses the same binder, public result projection and error handling
as stdio. Tools run serially with each other and can overlap ordinary HTTP
handlers. Keep shared resources safe across threads and event loops.

The exact path defaults to `/mcp`. Set `path=` to change it. Hug checks the
configured ASGI host and origin before dispatch. Every MCP POST, including
initialization and listing, needs a fresh decision from `authorize`. It
receives the single Authorization header or `None`. A quick synchronous
function or an async function can return `True` to grant access to the
entire selected set. Duplicate credentials, `PermissionError` and other
return values give 403. Verifier failures give 500. Keep any finer-grained
access checks in the application. Tool arguments never establish identity.

This adapter uses stateless JSON responses and a 64 KiB request limit.
It has no persistent sessions, SSE stream, progress delivery or cross-request
cancellation. Drain requests before shutdown. A lost response can follow a
completed write. Check the outcome before repeating it. Public hosting,
TLS termination and identity services remain outside this local exercise.

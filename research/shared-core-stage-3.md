# Shared core: evidence from Stage 3

Stage 3 completes hug-http, hug-mcp and hug-tui on the core, and then hug[storage].
**hug-http and hug-mcp are done. The other two are not started.** All numbers are from Linux
x86-64 and CPython 3.12 unless it says otherwise.

## hug-http

`hug[http]` offers several routes with permission, OpenAPI, a test client and an
ASGI application. It uses the public names that exist already.

| Gate | Result |
| --- | --- |
| API-only install at most 500 KB | 55 KB: hug 38,115 bytes and hug-http 17,012 |
| No CLI, terminal, MCP or source analysis | A test lists the loaded modules. Only hug and `_hug_http` |
| No change to the public HTTP contract | 210 recorded requests and the whole OpenAPI document equal those of hug-dev, except as listed below |
| Same rules as every interface | 88 corpus cases, and 7,200 random calls compared with the core |
| Python versions | Package tests pass on 3.11, 3.12 and 3.14 |
| A real server | Three requests through uvicorn with httptools. No load test |

Hug's own work is 17.5 µs for a POST with three inputs and 13 µs for a GET. The
server comes on top. Importing hug, building a group with one route and starting a
test client takes 51 ms, where bare Python takes 10.

### How the contract is held

`packages/tests/http_contract.py` has the application and the requests. The answers
in `http_answers.json` were recorded from hug-dev, with status, headers and body.
`test_http.py` compares them with whatever is installed, so the same file guards
hug-dev and hug-http alone.

### Where hug-http alone differs

- `/docs` and `/redoc` answer 404. The page is part of hug-dev.
- An optional datetime in a body is described as text or null. hug-dev accepts
  null too, and its description leaves that out.
- A Literal of integers works. hug-dev refuses it, which the corpus lists as open.
- A default beyond 64 bits works. hug-dev refuses to start.
- Mistakes in a declaration name the route and the function, and use ValueError or
  TypeError.
- bytes results, TypedDict results, several paths for one route, async functions
  and everything else of hug-dev are refused with what to install or use.

### Found on the way

- A route and a command can share a function. Its `hug.Option` says nothing to
  HTTP, so hug-http ignores it and refuses only what it does not know.
- A float result that was the integer 3 became an error after the function ran,
  over HTTP, MCP and in the runner of hug-dev. The maintainer decided that it is
  fine, as for inputs. Every interface now gives 3.0, and so does `hug.local`. True
  and a number too large for a float are still refused. Pydantic, msgspec and
  FastAPI give 3.0 too.

## hug-mcp

`hug[mcp]` offers several tools with `hug.MCP`, a client for tests and a server on
standard input and output. It speaks JSON-RPC itself and needs no SDK.

| Gate | Result |
| --- | --- |
| Several tools on the core | Yes, with the rules, messages and public results of the core |
| Same answers as hug-dev with the SDK | 52 tool descriptions and 154 recorded calls are equal |
| A real client | The client of the official SDK lists and calls tools, and checks results against the schemas |
| Same rules as every interface | 88 corpus cases and 7,200 random calls |
| Size | 50 KB with the core |

The name `hug[mcp]` used to install hug-dev and the SDK. That is `hug[mcp-sdk]` now.
With hug-dev but no SDK, `hug.MCP` is the one of hug-mcp when that is installed.

### Where hug-mcp alone differs

- With `strict_input_validation` it says which argument is wrong. The SDK's check
  gives one general message.
- It needs a type on each input, and a tool name of letters, digits, `.`, `-`, `_`.
- It says when a tool result is a plain date. hug-dev fails for one without a type.
- A float result that is not finite fails like any other, without its own message.
- Resources, prompts, HTTP, sessions, timeouts and async functions are refused with
  what to install.

The code that names each wrong input, and the JSON Schema, moved from hug-http to
the core, because both interfaces need them.

## Still open

- MCP has no permission of its own, with or without hug-dev. A check on the function
  holds. This is a question for the maintainer.

- Records as input, and `hug.auth` without hug-dev.
- A type checker sees the methods of hug-dev. With hug-http alone they are Any.
- hug-dev keeps its own copy of the ASGI rules and of the public form of results.
- The older hug-core, hug-http, hug-mcp and hug-tui builds are still there.

## Not tested

Windows, macOS, ARM, Python 3.13, the changed CI workflows, and hug-http under load
or behind a proxy. Nobody has reviewed this stage.

# Level Zero — Python Scripts as Applications

This local trial implements the Level Zero draft (HOPE revision `ad6c18d`).
It proposes a step before the first function in HOPE 331, Progressive Complexity.
Use a matched local wheel pair with the MCP extra as in the
[installation guide](../README.md#one-file-six-interfaces).

## One take, one file

Start in an empty directory. Keep the source visible throughout the demo.

```sh
printf '%s\n' 'print("Hello, world!")' > hello.py
cat hello.py
python hello.py
hug run hello.py
hug inspect hello.py
hug docs hello.py
hug serve hello.py --port 8765
```

Open the printed address in a browser. Swagger UI shows the filename and
any module docstring. Expand **POST /hello**, choose **Try it out** and
**Execute**. Opening the page alone never runs the script.

The endpoint uses the same normalized file stem as the MCP tool. In a
second terminal, compare the refused read with one deliberate POST.

```sh
curl -i http://127.0.0.1:8765/hello
curl -i -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8765/hello
```

Stop the server. Launch each client in turn, choose **Run** twice, then
close it. In the terminal press Tab, Enter, then q to leave.

```sh
hug web hello.py
hug ui hello.py
hug tui hello.py
hug mcp hello.py --preview
```

Use the Python SDK to start `hug mcp hello.py` and call the listed tool.

```sh
python - <<'PY'
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def demo():
    server = StdioServerParameters(command="hug", args=["mcp", "hello.py"])
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        print((await client.list_tools()).tools)
        print((await client.call_tool("hello", {})).content[0].text, end="")

asyncio.run(demo())
PY
```

## What gets run

Only a directly named .py file can become a script. A standalone call,
raise or assertion supplies evidence, including inside a main guard or
loop. Imports, a docstring and assignments alone are insufficient for
automatic selection. Use --script for a call assigned to a variable.
Script inference stops at functions (including private and async), classes,
lambdas, Hug imports, registrations, exports, wildcard imports and common
dynamic constructs such as exec. Static review cannot determine every
effect of Python. Review the entire file and its imports.

Use `hug run --script report.py` or `hug run report.py --script` to run
a whole script containing plain helpers. The same switch works for preview,
docs, inspect and the other interfaces. It cannot override registration
policy, decorators, project exclusions or `--explicit`. A script adds no
bare command, package member or directory operation. As with directory
discovery, the working directory starts the rule scope for paths below it.
Changing into a subdirectory starts a new scope. Repeat exclusions in that
directory when they must apply there too. Use `hug docs hello.py`
to print Markdown for a guide. Project docs keep their existing function
index. The operation name uses the file stem, substitutes underscores for
punctuation and non-ASCII text, trims underscores, falls back to script,
prefixes numeric names and Python keywords with script_ and takes 64 characters.

Each action starts a fresh process with the selected Python interpreter
and normal script imports, working directory and environment. Standard
input sees EOF. Use Python directly for prompts. Hug buffers up to 1 MiB
per stream for up to 30 seconds. The CLI writes both streams separately
and preserves the exit status. Other interfaces return successful UTF-8
stdout as one text value. An exception or nonzero exit fails the action
without sharing the traceback or partial output. Review changes and restart
a running host after editing the source.

**Trust the file before launch.** This is process isolation for trusted code.
The child can access the same files, environment and network. Everything
printed to stdout can be shared. Closing a client cannot undo an effect.
Closing a Flutter web tab does not cancel an accepted run. It may continue
until completion or the 30-second limit. On POSIX a separate supervisor (tested on Linux and Apple silicon)
detaches the script from the terminal and stops its group if the host exits.
Background jobs in the same group stop when the script finishes. Processes
that detach themselves are outside that group. Windows limits cleanup to
the direct child on normal host unwinding. Hug does not replay a call. Only use `hug serve hello.py --read-only` if
repeated GET requests are safe. It replaces POST with GET and disables
automatic HEAD. Use a function and explicit policy for protected data.

## Extract a result when you need one

Replace the print with a function.

```python
def hello():
    return "Hello, world!"
```

Use `hug run hello.py:hello`. Adding even one function switches automatic
selection to [file discovery](six-interfaces.md). Importing an ordinary
function module still runs its top-level statements. Remove the old print
or put it under `if __name__ == "__main__":` to avoid a second greeting.

Try `def hello(name): return f"Hello, {name}!"` and run
`hug run hello.py:hello Ada`. For a validated count, use the typed version.
Add the decorators and wrappers only when the interfaces need to differ.

```python
import hug

def hello(name: str, times: int = 1) -> str:
    return "\n".join([f"Hello, {name}!"] * times)

@hug.cli()
def greet(name: str) -> str:
    return hello(name)

@hug.get("/hello")
def greeting(name: str) -> dict:
    return {"message": hello(name)}
```

The command returns plain text and the HTTP wrapper gives the value a key.

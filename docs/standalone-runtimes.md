# Shipping one interface

A command that already knows its function can depend on **hug-cli** alone.
Pip adds **hug-core**. A terminal program can do the same with **hug-tui**.
Together they share one core. All names here are local proposals. Use the
trusted wheelhouse below. Check existing project ownership on every intended
index before choosing public names. No reservation or publication is implied.

A second hug-cli, in `packages/cli`, builds on the [shared core](shared-core.md)
and is meant to replace the one described here. Both stay until the other
interfaces have moved. Their distributions share a name, so install one.

## Pick a distribution

| Install | Import | Supported in this build | Use full Hug for |
| --- | --- | --- | --- |
| hug-core | hug_core | Shared InputError, Busy, scalar contracts, corrections and version check | Static descriptions or native worker |
| hug-cli | hug_cli | Command, Argument, Option, one-level Group, completion candidates and explicit results | Nested groups, native completion scripts, prompts, providers, callbacks with policy, files and worker execution |
| hug-tui | hug_tui | Component pages, session, windows, View, row/column/grid, buttons, checkboxes, clock, custom painters and typed scalar forms | Project launch, authentication, data pages, tables and the library explorer |
| hug-http | hug_http | One explicit JSON operation per WSGI mount, schema and required caller authorization | Native listener, routing, OpenAPI, browser forms, streaming and middleware |
| hug-mcp | hug_mcp | One named local tool, MCP 2025-06-18 initialization, ping, list and call on stdio | SDK extensibility, discovery, progress, remote transport and multiple tools |
| hug | hug | Self-contained platform wheel with the native executable and extension | Add the existing extras for Studio, Flutter, SDK and other integrations |

Install Python 3.11 or later. The standalone wheels own disjoint import
directories and no global script names. They never claim the native `hug`
executable. The full wheel still has zero mandatory external Python
dependencies. Its `all` and `everything` extras retain their existing meaning.
Adding an extra cannot reduce the files in that wheel.

### Ship a command

The project in `packaging/runtimes/counter` builds a real console
script. Its `counter.py` module
also exports the calculation for other interfaces.

```toml
[project]
name = "counter"
version = "1.0"
requires-python = ">=3.11"
dependencies = ["hug-cli==3.0.0a3"]

[project.scripts]
counter = "counter:main"
```

For a group, use an explicit entry point such as `orders:main`.

```python
from typing import Annotated
from hug_cli import Argument, Group, InputError, Option

orders = Group()

@orders.command("quote", result="print")
def quote(item: Annotated[str, Argument()], units: Annotated[int, Option("-n")] = 1):
    """Calculate a public quote."""
    if units < 1:
        raise InputError("units", "Choose a positive quantity.")
    return f"{item} costs {units * 3}"

main = orders.main
```

`quote("tea", 2)` stays an ordinary call. `main(["quote", "tea", "-n2"])`
prints the quote. `orders.complete(["quote", "-"])` returns candidate
spellings without invoking the handler. Use `result="silent"` to discard a
return value. The default status policy requires None or an integer from 0
to 255. For a single command use `Command(function).main` directly, or
`.invoke(argv)` when an application owns the result. Parsing errors exit 2.
A group maps safe field corrections to status 2. Single-command application
exceptions propagate to the caller. Keep private values out of diagnostics.

Standalone parsing supports bool, int, str, Path, homogeneous string and
integer literals, lists of strings or paths and explicit TypedDict keyword
schemas. Advanced options rejected by Command require full Hug's Group.
Slash flags such as `/v` work when declared. The `hug.option`,
`hug.argument`, `hug.run` and `hug.commands` conveniences belong to full Hug.
Errors that name them mean the declaration needs the full runtime. The adapted isort consumer exercises the smaller parser. A Cruft
wrapper can call create/check explicitly. A full registered Cruft command
tree requires the full runtime.

### Ship a terminal

See the project and page in `packaging/runtimes/display`. Use
`from hug_tui import ui, run` and `run(page)` in the launcher. A page decorator records its state
factory locally. Pass the desired page explicitly. It does not publish a
web route. Port the [keypad and clock](terminal-composition.md) by changing
imports and keeping full-only registrations outside the business module.
The PTY tests adapt disposable copies this way.

For a combined command and form, install both distributions and keep the
two launchers separate from the shared function.

```python
from hug_cli import Command
from hug_tui import form
from counter import count

def launch():
    return form(count)

main = Command(launch).main
```

Tab moves between fields and buttons. Enter edits or submits. Escape
cancels. The curses host needs interactive stdin and stdout, a usable TERM
and Python curses. A redirected launcher raises RuntimeError before changing
terminal modes. Catch that at the application boundary to offer a text
command. For headless use, construct `View(ui.session(page))`, call
`frame(width, height)` and `key(name)`, then close it in a finally block.
Use `form(function)` in its own loop. A `hug.form`
embedded in a page needs full Hug, whose terminal host renders the same
component tree. Only the host owns the TTY. No graphical client or server starts. Linux
PTYs were exercised. Windows curses, macOS and remote terminals remain
unqualified. Optional `hug-tui[rich]` and `hug-tui[textual]` enable
`hug_tui.terminal_interop.rich_frame` and `textual_view`. A custom
`hug_tui.surface.extensions.Extension` needs an explicit trusted widget
binding. Otherwise its public fallback is shown.

### Expose an operation

```python
def double(value: int) -> int:
    return value * 2
```

For a WSGI host, pass an authorization function owned by the application.
For example, if trusted upstream middleware sets REMOTE_USER, bind
`app = hug_http.application(double, authorize=lambda env:
env.get("REMOTE_USER") == "operator")`. Never trust an unverified
client-supplied identity. GET /schema describes the input and output.
POST / with Content-Type application/json and `{"value":21}` returns
`{"result":42}`. The adapter requires a content length up to 1 MiB.
Expect 403 for denial, 400 for malformed JSON, 422 for invalid arguments,
503 for Busy and 500 for an unknown outcome. Do not retry automatically.

For a local, explicitly trusted subprocess, run
`hug_mcp.serve(double, authorize=may_use_tool)`. Supply a zero-argument
application check returning exactly True. The host rechecks it on every
list and call. A denied list is empty and denied calls return isError.
The process owns stdin and stdout for its lifetime. Launch it separately
from interactive code. Newline-delimited frames have a 1 MiB input cap.

The form and JSON adapters share one synchronous binder for named str,
int and bool parameters and an explicit scalar return annotation.
Use plain functions from a module without framework hooks. Unsupported
metadata, sensitive parameter names, unknown fields and bool-as-int are
rejected. Make authority and public output explicit. A full registration
must run in its original host. Matching builds track HTTP routes, `hug.mcp` and `hug.MCP` tools
across modules and reject their use as scalar bindings. A visible control never authorizes a call. Protect domain operations independently of presentation.

The optional `fast` extra for HTTP and MCP installs orjson 3.10 through
3.x. Pass `fast=True` to enable Rust output encoding. A missing encoder
falls back to Python. An incompatible version or failed precision check
rejects startup. Decoding and binding always stay in Python. Oversized
native integers fall back to portable encoding of the same result.
Python's own conversion limit still applies. No handler replay occurs.
The full native HTTP path rejects out-of-range integers and returns 400
for invalid types. The standalone JSON adapter preserves Python integers
and uses 422. These are distinct wire contracts.

## Build and upgrade

Use fresh output directories. Build dependencies live in the build
environment. No Rust toolchain is needed for the five standalone builds.

```sh
python -m pip install -U pip build hatchling editables
python tools/build_runtimes.py target/runtimes
python tools/check_runtimes.py target/runtimes
python -m venv target/app
target/app/bin/python -m pip install --no-index --find-links target/runtimes hug-cli==3.0.0a3
python -m build --no-isolation --wheel packaging/runtimes/counter -o target/apps
target/app/bin/python -m pip install --no-index --find-links target/runtimes target/apps/counter-*.whl
target/app/bin/counter --value 21
```

Pass `core cli` after the output directory to build only those two, or
one package name to rebuild it independently. Each staged source project
is editable and contains its own MIT license. The default build creates
an sdist then builds its wheel from that archive. To edit canonical code,
change the runtime facade or the original module under python/_hug_dev,
then restage. Never maintain a second parser or renderer in the build
output. CI compares every staged module with the wheel and repeats the
build. The full build still follows `packaging/README.md`.

Bump the root project version and both example pins together. Rebuild all
five. Each adapter requires that exact core version and checks it at
import. Upgrade the selected adapters together. Restart long-running
processes after replacement. Co-install full Hug at the matching source
revision for interoperability. Command revalidates sibling declaration
fields, and View consumes session messages across package boundaries.
Small adapters share core exceptions and translate known full exceptions.
Do not rely on full and standalone classes having object identity or
mix raw component nodes from different factories. Use a session from
the originating factory. Full applications should raise full Hug errors.

See `research/standalone-runtimes.md` and the proposed HOPE 321 amendment
in `docs/standalone-runtimes.patch`. The existing native packaging decision
and the terminal proposal in `docs/terminal-interop.patch`
continue to govern full applications.

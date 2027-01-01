# Move an API and a command to Hug

See [output formats](output-formats.md) for scoped type converters, public schemas and migration from Hug 2.

See [HTTP inputs](http-inputs.md) for name-based request binding and validation.

Start with one operation. Keep its Python function callable, choose which
interfaces may expose it, then test the public result on each. A single
function still works with `hug run file.py function` without importing Hug.

## Start with a function

Save this as `reports.py`. Run `hug run reports.py total 3 --price 4` to
print `12`. Python callers can still use `total(3)` and get the integer 6.

```python
def total(count: int, price: int = 2) -> int:
    """Calculate a line total."""
    return count * price
```

When another team owns that module, select just the operation you want in
`app.py`. Only the CLI gets the shorter spelling and a different price.

```python
import hug
from reports import total

app = hug.Group()
app.cli(options={"price": hug.Option("-p", default=4)})(total)
main = app.main
```

Point a console script at `app:main`. Both `reports total 3` and
`reports total 3 -p4` now print `12` if you name the script `reports`.
For a module entry point instead, put `hug.cli()(total)` in a separate
file that imports Hug and the function, then run it with `hug run`.
Explicitly selecting an imported command grants no HTTP or UI exposure.
The inventory project below adds independent groups and an HTTP contract.

## Write a standalone script

Save this as `hello.py`. Run `python hello.py Ada` or
`python hello.py --help`. No subcommand is needed.

```python
import hug


def greet(name: str, loud: bool = False):
    message = f"Hello {name}"
    print(message.upper() if loud else message)


if __name__ == "__main__":
    hug.run(greet)
```

The guard keeps imports quiet. Calling `greet("Ada")` in Python still
prints once and returns `None`. The script keeps ordinary prints on
stdout and renders a non-None return value too. Choose one for your
answer. A declared JSON command keeps progress on stderr. Help and
invalid input skip the handler. `hug.run` raises `SystemExit` with
the command status, including on success.

Test the same function without starting a subprocess.

```python
from hello import greet
from hug import CliRunner


def test_greet():
    result = CliRunner(greet).invoke(["Ada", "--loud"])
    assert result.exit_code == 0
    assert result.stdout == "HELLO ADA\n"
```

For [named commands](named-commands.md), pass the whole group to
`hug.run(app)` or `CliRunner(app)`. The group retains its command
names, setup and stdout policy even with only one command. Keep
`app.main` for an installed console entry point or when you want an
integer status instead of exiting.

## Add a second command

Use `hug.CLI()` when a script has named commands. Save this as
`users.py` and try `python users.py create Ada` or
`python users.py remove --help`.

```python
import hug

app = hug.CLI()


@app.cli
def create(name: str):
    print(f"Creating {name}")


@app.cli("remove")
def delete(name: str):
    print(f"Removing {name}")


if __name__ == "__main__":
    app()
```

A bare `@app.cli` uses the function's name. You can also register several
plain functions together with `app.cli(create, delete)` if both Python
names fit. Calling the app exits with the command status. Use
`app.main(argv)` to get the status as an integer, or `hug.run(app, argv=...)`
to pass explicit arguments. A CLI keeps ordinary prints on stdout and
redirects prints to stderr for JSON commands. The existing `hug.Group()`
sends prints to stderr by default.

## Group commands and report errors clearly

Organize related commands in a named `hug.CLI("users")` subgroup and raise
`hug.CommandError` for user-facing failures. Unexpected exceptions and raw
`sys.exit("...")` strings stay private by default.

```python
import hug

app = hug.CLI()
users = hug.CLI("users")


@users.cli
def invite(email: str, seats: int = 1):
    if seats < 1:
        raise hug.CommandError("Choose at least one seat.")
    print(f"Invited {email} ({seats})")


app.include(users)

if __name__ == "__main__":
    app()
```

Run `python team.py users invite ada@example.com --seats 0` to see
`Error: Choose at least one seat.` on stderr with exit code 1. Calling
`invite("ada@example.com", 0)` in Python raises the same `CommandError`.

## Five minutes with inventory

Use a fresh environment with the matching Hug 3 wheel installed. From the
source tree, install the fictional shop and try its command.

```sh
python -m pip install ./examples/inventory
inventory users list --help
inventory users ls -s active
inventory items set 7 5
cd examples/inventory
hug run app.py users list -s active
hug inspect --runtime app.py --openapi > inventory.json
hug dev app.py
```

Both ways of listing active users print `["Ada"]`. The set command uses the
same function as PUT. Its local provider identifies the editor in the
fictional stockroom. It prints only the SKU and stock. Each command starts
a new process, so `inventory items show 7` in a new shell invocation reports
an unknown item on stderr and exits 1. HTTP requests share their worker's
stockroom while it runs.

Open the printed loopback address for Swagger UI. For this walkthrough,
append `/docs` to use the Hug explorer. Select GET, enter SKU 7 and send without credentials.
Expect 403. For PUT, enter SKU 7, authorization `Bearer demo` and JSON
`{"stock":5}`. Send once. Look for 201, Location `/items/7` and only
`sku` and `stock` in the response. Repeating the write returns 200.
Try negative stock for 400. With the same demo authorization, GET still
shows 5. DELETE returns 204 and GET now returns the typed 404 problem.

The token and stockroom are fictional. Each worker starts empty.
Stop the server with Ctrl+C. See [API exploration](application-openapi.md)
for generated Python and TypeScript clients and a read-only reference.

## Compose explicitly

If you used [FastAPI routers](https://fastapi.tiangolo.com/tutorial/bigger-applications/)
or [Typer subcommands](https://typer.tiangolo.com/tutorial/subcommands/add-typer/),
start with one group per resource. This example uses the installed package.

```python
import hug
from inventory import users
from inventory.items import items

shop = hug.Group(title="Stock")
shop.include(items, cli=False)
shop.include(users, http=False)

internal = hug.Group(docs=False)
internal.include(items, prefix="/v2", cli=False)

hug.mount(shop)
```

Only the shop is mounted in this module. The second app has separate
registrations under `/v2/items` and no docs. Both still call the same
functions and share their module globals. Use scoped providers for
independent state. Review application-created URLs when changing a prefix.
The example's Location header is relative to the original root.

Declare operations before or after inclusion, and before `hug.mount`, which
closes the group and every group inside it. A conflict shows at the line that
causes it. Group tags accumulate and
child HTTP providers win by name. Group providers apply only to HTTP.
If a command takes a private parameter that matches a group provider,
declare its own `@group.cli(..., provide={"_actor": local_identity})`.
Registration rejects an implicit fallback, even with a Python default.
CLI defaults belong on `@hug.cli` or `@group.cli`. Register a command with `@hug.cli()`
or `@group.cli(...)` to use `hug.Option`. Direct selection of an unregistered
function with `hug run app.py:func` uses its ordinary Python parameters.
Use `@group.lifespan` on a zero-argument generator to acquire HTTP resources
before yielding once and release them in a finally block. Including the
same group twice runs the hook once per session. Module `@hug.lifespan`
belongs to that module. Pass the module to the test client for those hooks.
Mounting HTTP and CLI does not opt anything into MCP, AI or forms.

## Port the wire contract

| Existing convention | Hug choice |
| --- | --- |
| HTTP method decorators | Use `@app.put("/items/{sku}")` or `@app.route("PUT", "/items/{sku}")`. Declare HEAD and OPTIONS explicitly or opt into automatic HEAD on GET with `auto_head=True`. An unavailable verb returns 405 with Allow. |
| Query, header and cookie annotations | Use `inputs={"version": ("header", "X-Version"), "lang": ("cookie", "Locale"), "dry": ("query", "dry-run")}`. The Python annotations still control conversion. |
| Body fields | POST, PUT and PATCH gather named fields from query, JSON and forms. A single record takes the whole object. For a JSON-only record or list use `inputs={"order": ("body", "")}` with [Pydantic](pydantic.md). Use the path for required identifiers. Other methods take remaining values in the query. Duplicate scalar sources and invalid fields fail with 400. |
| [Response model](https://fastapi.tiangolo.com/tutorial/response-model/) | Annotate a public record or pass `response_model=PublicItem` on the route. Private fields stay out of results and docs. Use `include` for narrower selection. Check the public representation in tests. |
| Response status and headers | Declare `status=201`, `response_headers={"Location": "New item URL"}` and return `hug.Response(item, headers={"Location": url})`. Declare alternatives with `responses={404: Problem}`. See [HTTP responses](http-responses.md). |
| Dependencies | Bind `provide={"_actor": identify}` to a private keyword-only argument. A provider can raise PermissionError. Use `requires=` for a group or operation check. A bare `security=` mapping only documents access. See [provider lifetimes](providers.md). |
| Console applications | Point a project script at the group's bound `main`. Group names form the command path. See [named commands](named-commands.md) for aliases, input precedence, prompts, callbacks, exit codes and completion. |

When omission leaves a value unchanged and null clears it, use a distinct
default. This also works in a direct Python call.

```python
import hug

app = hug.Group()

@app.patch("/items/{sku}")
def label(sku: int, label: str | None = hug.UNSET) -> str:
    if label is hug.UNSET:
        return "keep"
    return "clear" if label is None else label
```

When clearing a field would be invalid, omit `None` from its type.
For instance, an item can have zero units in stock but must have a count.

```python
@app.patch("/stock/{sku}")
def stock(sku: int, count: int = hug.UNSET) -> str:
    return "keep" if count is hug.UNSET else f"set {count}"

client = hug.use.Local(app)
assert client.stock(42) == "keep"
assert client.stock(42, count=0) == "set 0"
assert client.patch("/stock/42", count=None).status_code == 400
```

Send a JSON object, even when omitting every optional field. In this
example `{}` leaves the count unchanged. The OpenAPI schema lists count
as an optional integer with no JSON default. Use `hug.UNSET` only for a
named PATCH body input. Path, query, header and cookie fields cannot use it.

For typed alternatives, annotate the successful return together with the
other response envelope, for example `Item | hug.Response[Problem]` with
`responses={404: Problem}`. The status selects a declared body contract.
The default request body limit is 64 KiB. The router rejects an encoded
spelling of a fixed path if decoding it would change the selected route.

For a text response, declare `media_type="text/plain"` and return a string.
The header descriptions document values supplied by the handler.
Serve the browser application from the same origin. A separate frontend
origin cannot assume that adding an OPTIONS handler enables CORS.
Try the [mounted inventory importer](asgi.md#mount-inventory-under-an-existing-app) to check preflight, authorization and a file upload together.
Review [ASGI interoperability](asgi.md) before moving middleware, background
work or WebSockets. The bridge is intended for bounded local applications.
Native HTTP supports [NDJSON, server-sent events and binary streams](streams.md). For
a group with [native loopback WebSockets](asgi.md#serve-the-same-text-callbacks-on-native-loopback),
pass explicit text callbacks or [full-duplex sessions](asgi.md#send-updates-independently-of-incoming-messages)
to `hug.websockets.serve`.
A [background callback](http-responses.md) is best effort. It can start
before socket delivery. Use durable storage when losing the task would
lose a business transaction.

## Choose portable fields

Annotate command and HTTP parameters with `uuid.UUID` and
`decimal.Decimal`. Hug parses text into native values and publishes the
`uuid` and `decimal` formats. Use [native defaults](managed.md) in Python.
Keep decimal values finite and choose an explicit scale for money.
An optional Pydantic input model can parse these fields. Convert them to
supported public fields before returning a result. A model serializer alone
does not extend Hug's output projection.

The conversion benchmark reads a file from the command line. The
[bounded file picker](file-input.md) belongs to standalone forms. On an
HTTP route, use [`hug.UploadFile`](http-uploads.md) for multipart files,
or `body: bytes` to receive an entire webhook payload. The same request
works through `hug serve`, ASGI and `hug.TestClient`.
A file response sends a file in the other direction.

## Plan for overload

Each native worker admits 16 ordinary callbacks and 16 streams. Each
pool allows eight more calls to wait up to 5 ms. Under sustained load a
503 can arrive before a handler runs.
Check [deadlines](deadlines.md) before retrying a write. When comparing
with another server, count rejections as well as latency and throughput.
Use [local profiles](profile.md) for counts and [optional OpenTelemetry
traces](telemetry.md) to see queue wait, provider, handler and cleanup time.

## Test the installed shop

Save as `test_shop.py` and run with pytest. The HTTP client uses the native
router. The runner uses the console dispatcher. Neither requires a live
listener. This test explicitly deletes the item it creates.

```python
import hug
from inventory import app
from inventory.items import identify

def test_shop():
    with hug.TestClient(app, overrides={identify: lambda request: "Lin"}) as client:
        reply = client.put("/items/99", json={"stock": 3})
        assert reply.status_code == 201
        assert reply.headers["Location"] == "/items/99"
        assert reply.json() == {"sku": 99, "stock": 3}
        assert client.delete("/items/99").content == b""
    with hug.TestClient(app) as other:
        assert other.get("/items/99").status_code == 403
    runner = hug.CliRunner(app)
    with runner.isolated_filesystem():
        result = runner.invoke(["users", "list", "-s", "active"])
        assert result.exit_code == 0, result.stderr
        assert result.stdout == '["Ada"]\n'
```

Return the command result for stdout. Diagnostic prints go to stderr.
A named command returning None is silent unless JSON is explicitly requested.

The context manager shuts down resources even when assertions fail.
Use `params`, `headers`, `cookies` and either `json` or `content` on
requests. Query parameters encode booleans as lowercase text and omit None.
Test streaming, disconnects and real network headers separately
over loopback. Runner stream and directory changes are process-wide.
Like [Typer's testing workflow](https://typer.tiangolo.com/tutorial/testing/),
also check a clean installation to catch entry-point packaging mistakes.

## Set a default result policy for a CLI

A group can give several ordinary Python functions the same exit behavior.
For example, save these functions in `checks.py`.

```python
def ready() -> bool:
    return True

def changed() -> bool:
    return False

def count() -> int:
    return 3
```

Register them from `app.py`. The root group sets the default for the CLI.

```python
import hug
from checks import changed, count, ready

app = hug.Group(cli_result="status")
app.cli(ready, changed)
app.cli(result="data")(count)
app.cli("query", output="json")(changed)
main = app.main
```

Here `changed` exits 1 without printing its return value. The same function
registered as `query` prints `false` and exits 0. The `count` command prints
`3` and exits 0. Direct calls and HTTP responses are unaffected.

For a file of plain functions, publish the ones you want as commands.
The variable name is yours to choose.

```python
import hug


def greet(name: str = "World"):
    print("Hello", name)


application = hug.CLI.publish(greet)
```

Save this as `hello.py` and run `hug run hello.py greet --name Camila`.
The greeting goes to stdout. A returned value renders there too. Calling `greet("Camila")` still prints it once.
Pass several names in one call, such as `hug.CLI.publish(greet, bye)`.
This mounts a finished text CLI and returns it for testing or a console
entry point. It does not run the commands. Use top-level functions from
this file. For setup, shared checks or existing registrations, build
a group and mount it explicitly so its policies stay in force.

Use `app.cli(ready)` for one function or pass several in declaration order.
A failure leaves the whole batch unregistered. Both `app.cli(function)` and
`app.cli(...)(function)` now retain a function's existing `@hug.cli`
declaration. Earlier experimental builds could discard its provider,
name and defaults. Use `app.include(function)` to require a declaration.
Multiple matching declarations are ambiguous. Use separate functions.
For a decorated function, put `@hug.cli(...)` above the wrapper so the
registration identifies the callable you actually pass. A wrapper around a plain
function works normally. If Hug finds a CLI declaration marker without a
matching declaration, registration fails. This also protects a function
bound by another module. Include the declaring group or declare the CLI
in the function's own module. To run a plain batch through `hug run`,
call `hug.mount(app)` after `app.cli(first, second)`. A module-level
`@hug.cli` already publishes its command there. Mounting a second copy
under the same name is a conflict.
Pass plain functions to the batch API. Adapt a bound method in a function
that names its inputs and calls the method explicitly.

**Migration note.** Group `requires=` now guards commands as well as HTTP.
Put HTTP-only guards on the HTTP operations or a separate HTTP group.
Requirements from the group and the command both apply. A CLI requirement
receives no HTTP request. Use a CLI provider for command identity.
Additional providers may supply other parameters. Replacing a declared
provider is rejected. Group `provide=` remains HTTP-only.
A fresh registration of a plain function does not inherit another group's
checks, callbacks, output formatter or result policy. Include the group
to retain those settings. In particular, if a formatter hides private
fields, keep it on every independent registration or return a public
value from the function. Required provider names follow the function
through wrappers, but each registration must supply its own providers.

The following rules apply to both registration styles.

- An external registration's `result=` or `output=` takes precedence over
  the function's `@hug.cli` setting. Setting both together is an error.
- The nearest enclosing group with a `cli_result` setting supplies the default.
  An included child keeps its own setting. An unset child inherits separately
  for each parent. The fallback is `"data"`.
- `"data"` renders the value. `"silent"` suppresses the returned value.
  `"status"` requires a boolean and suppresses it, mapping true to 0 and
  false to 1. Integer counts and other truthy values do not qualify.

Run `hug inspect app.py --commands --json` to see each effective `result`.
The `result_source` field identifies the group variable, an explicit
`command` or `output` setting, or the framework `default`.

## Reuse a CLI default

```python
from typing import Annotated
import hug

Quiet = Annotated[bool, hug.Option("-q", default=False)]

@hug.cli()
def check(quiet: Quiet = True) -> bool:
    """Return the selected setting."""
    return quiet
```

Here `check()` returns true. The command receives false unless the user
passes `--quiet`. Defaults apply per parameter in this order, highest first.

1. External registration `defaults=`
2. Function decorator `defaults=`
3. `Option(default=...)` with a scalar or explicit `None`
4. Python parameter default

Inspection reports `default_source` as `command`, `option` or `python`.
The first two registration layers both appear as `command`. Text and path
defaults stay hidden. For a resolved group, an incompatible
literal return such as `-> int` produces `HUG-CLI-001` in disk checks.
Standalone declarations, aliases and complex return annotations may need
live verification. Trusted planning checks
resolved return hints before callbacks, providers or the handler run.
Registration rejects known non-boolean types, including lists and optional
booleans, before adding any command in a batch. For unannotated commands,
Hug checks the actual value after execution.

## Declare commands beside their functions

For code you own, put the CLI policy on the function and reuse ordinary
`Annotated` aliases for shared inputs. Save this as `operations.py`.

```python
from pathlib import Path
from typing import Annotated
import hug

Project = Annotated[Path, hug.Option("-p", path="directory", exists=True)]

@hug.cli(result="status", defaults={"quiet": False})
def check(project: Project = Path("."), quiet: bool = True) -> bool:
    """Check for a project manifest."""
    found = (project / "pyproject.toml").is_file()
    if not quiet:
        hug.console.echo("found" if found else "missing", err=True)
    return found

@hug.cli()
def location(project: Project = Path(".")) -> str:
    """Print the absolute project directory."""
    return str(project.resolve())
```

Save the console entry point as `app.py`.

```python
import hug
from operations import check, location

app = hug.Group()
app.include(check, location)
main = app.main
```

Use `app:main` as a console script. A call to `check()` keeps its quiet
Python default. The command prints its diagnostic to stderr and maps
the returned boolean to an exit code. Only the selected functions' CLI
registrations are copied. Including an undecorated function or a duplicate
command fails the entire inclusion. Use separate calls for child groups.

Run `hug inspect app.py --commands --json` from the project directory for
a source-only report. It reads a single root, local child groups, explicit
function names, explicit local imports, scalar inputs and literal `Annotated`
metadata. It follows named re-exports through local `__init__.py` files
for up to 16 modules per name. Cycles, wildcard bindings, rebinding
and ambiguous module/package pairs are rejected. It reports CLI defaults
and hides text and path values. Disk-based `hug check` can resolve these
includes from the current project directory, including absolute imports
such as `from shop.ops import total`. Competing sibling and project imports
remain unresolved. A report reads at most 128 local
files of 1 MiB each and selects at most 512 commands. An incomplete
contract (for example multiple independent apps, a runtime option map or
a third-party import) can yield an unresolved group advisory. It does
not establish that a decorator was discarded. Inspect the trusted live
help for those commands. Isolated editor checks stay conservative. The report describes visible declarations, not the effects of
Python execution. Dynamic registration, reused child graphs, provider factories
and custom decorators that change signatures require live checks.
For third-party functions, keep registration-specific options on the group.

## Adapt an existing Python function to the terminal

An installed command can reuse a library function's signature. Keep CLI
defaults and flag spellings on the registration. Direct Python callers
still see the original defaults.

```python
from pathlib import Path
import hug

def check(project: Path = Path("."), strict: bool = True, quiet: bool = True) -> bool:
    """Check for a project manifest."""
    found = (project / "pyproject.toml").is_file()
    if not quiet:
        hug.console.echo("found" if found else "missing", err=True)
    return found or not strict

app = hug.Group(cli_help="Project maintenance")
app.cli(
    defaults={"quiet": False},
    options={
        "project": hug.Option("-p", aliases=["--project-dir"], path="directory", exists=True),
        "strict": hug.Option(negative="--not-strict"),
        "quiet": hug.Option("-q"),
    },
    result="status",
)(check)
main = app.main
```

`result="status"` turns a boolean into exit code 0 for true or 1 for
false. Neither value is printed. Use `result="silent"` to discard a
projected result such as a generated path. Choose one result policy or
an output formatter. For an explicit exit, raise `hug.Exit(7)`.
Raise `hug.CommandError("Choose a project")` for a public message on
stderr and status 1. Other exceptions keep their normal privacy rules.

Use either `options=` on a group command or `Annotated` on a parameter.
Both accept the same `hug.Option` and `hug.Argument` objects. Aliases
accept attached values, including `--project-dir=src`. A custom negative
spelling appears in help and completions. The generated `--no-strict`
also works. Conflicting aliases are usage errors.

- `path="file"` and `path="directory"` check the kind of an existing
  path. Add `exists=True` to require it. Missing output directories are
  allowed by default. Applications still handle errors when opening files.
- `format="json"` accepts one JSON object for a `dict` or
  `dict[str, Any]` parameter, optionally nullable. Invalid input returns
  status 2 before callbacks run. Validate application-specific keys in
  your own code.

### Streams and prompts

For a command that already writes its own data, set
`hug.Group(cli_stdout="inherit")`. This preserves Python stdout even when
a command returns false. Pair it with a result policy to avoid appending a
second representation. The default continues to redirect prints to stderr.
The root group controls this choice for included commands.

```python
from hug import console

action = console.prompt("Action", choices=("apply", "skip"), default="skip")
if action == "apply" and console.confirm("Proceed?"):
    console.echo("Applying", fg="green", err=True)
```

Prompts use stdin and default to stderr. Pass `err=False` to `prompt`
to use the current stdout. EOF and global `--no-input` abort a requested
prompt. Colors are omitted on pipes and when `NO_COLOR` is set.

Use `hug.CliRunner(app, capture_fds=True)` to include output from Git
and other subprocesses that inherit file descriptors 1 and 2. This
temporarily redirects process-wide descriptors to files. Run these tests
serially within a process and wait for children to finish. Input simulation
still applies to Python stdin. Use a subprocess test for the installed
entry point and a real terminal for interactive paging.

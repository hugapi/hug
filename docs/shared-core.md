# The shared core

`hug` says what a Python function means. An interface such as `hug-cli` offers
the function to someone. An application installs the core and the interfaces it
ships, and nothing else. `hug-dev` is the full toolkit: HTTP, MCP, terminal and
web interfaces, storage and the `hug` command. It builds on the same two
packages and adds to them, so `hug.Group` or `hug.InputError` is one class
whatever is installed. This describes Stages 1 and 2 of `SHARED_CORE_GOAL.md`.
Nothing is published.

## Write a function once

```python
from typing import Annotated
import hug

@hug.example(item="tea", units=2).returns(6)
@hug.require(lambda units: units != 13, field="units", message="Not thirteen.")
@hug.ensure(lambda result: result < 1000)
def quote(item: str, *, units: Annotated[int, hug.Range(ge=1)] = 1) -> int:
    """Price an order."""
    return len(item) * units
```

`quote("tea", units=13)` is still an ordinary call without checks.
`hug.local(quote)("tea", units=13)` raises `hug.InputError` before the function
runs. A broken promise about the result raises `hug.GuaranteeError`, and the
result is withheld. Values keep their type: `"2"` is not an integer unless you
ask for that with `hug.local(quote, text=True)`. A whole number is fine for a
`float`, and so is infinity: `float("inf")` in Python, or the word `inf` on a
command line and in a URL. JSON has no infinity. NaN is never accepted, and
neither is a number too large for a float. A `float` result must be finite, and a whole number
becomes one: 3 is given as 3.0.
A default must keep to the limits and choices of its own input.

The core accepts bool, int, float, str, Path, date, time, datetime, Literal, an
optional value, a list of these, `**options: Unpack[TypedDict]` and a dataclass, see
[take a record](#take-a-record). It refuses
anything else when it reads the function, and so it refuses async functions and
constraints of other libraries that it cannot check. It never ignores them.
A result may have any other type, such as a record. Then only `hug.ensure` checks
it. Hug calls the function itself and would skip a decorator that wraps it, so it
refuses one above or below `hug.local`. Hug's own, such as `hug.require`, are fine.

## Files, streams and private values

The core owns the declarations. Adapters decide how to carry the bytes, acquire
a resource or send the next item. Planning does none of that work.

```python
from collections.abc import Iterator
from typing import Annotated
import hug


@hug.provider()
def current_member():
    return "Ada"


def attach(data: Annotated[bytes, hug.File(max_bytes=4096)], *, _member):
    return _member, len(data)


plan = hug.prepare(attach, provide={"_member": current_member})
assert plan.call({"data": b"abc"}) == ("Ada", 3)


def events() -> Iterator[hug.ServerSentEvent[str]]:
    yield hug.ServerSentEvent("ready")


assert hug.describe(events)["result"]["event"]
```

A private parameter never appears among the public inputs. The host selects its
supplier. The core accepts a synchronous, zero-argument function for one invocation.
It runs after input checks and confirmation. Request or application lifetimes,
dependency graphs and cleanup require the full [provider host](providers.md).

A file is bounded bytes. The accept hint guides a picker. Check the contents in
your function. A Python call supplies bytes directly. A text or JSON input cannot
name a local file to open. Use hug-dev for browser upload controls.

An iterator declares what each item means. `hug.describe` reads the item schema
of a generator or async generator without starting it. `hug.prepare` refuses to
call a stream as a single result. Use hug-dev for HTTP streaming and cleanup.

## Return readable content

A function without a declared result type can return `hug.heading("Orders")`,
`hug.text("Two")`, `hug.image("/map.png", alt="Map")` or `hug.link("Orders", "/orders")`.
A command with `result="print"`, a tool and a terminal form show the text, the
image description or the label and fixed path. A link to a function shows only
its label. No callback runs to produce the text.

A command that prints records uses their declared public fields and omits
underscore-prefixed fields and dictionary keys. A direct Python invocation
still returns the original object. For commands that require confirmation,
pass `--yes` as a separate word even when other options can be abbreviated.

With hug-dev, a column or row shows its children in reading order. A table shows
its declared column names without calling the reader. HTTP sends a top-level component as
`text/plain; charset=utf-8` when no format or response schema is declared. An
ordinary string or a nested value still follows the JSON contract. OpenAPI lists
both possible media types for an undeclared result.

## Take a record

```python
@dataclass
class Parcel:
    weight: Annotated[int, hug.Range(ge=1)]
    address: Address
    express: bool = True


def quote(parcel: Parcel) -> int: ...
```

Each public field is an input of its own, with its type, rule and default. A command
takes `--parcel.weight 2`, HTTP and MCP take `{"parcel": {"weight": 2, ...}}`, and a form
shows each field. Over HTTP a record alone is the whole body. Mistakes name the field,
such as `parcel.weight`. `hug.require` and the ready-made rules can stand above
`@dataclass`. Hug builds the record when every check has passed, so its own code never
sees a wrong value. From Python, `hug.local(quote)` takes a `Parcel` and checks it as it
is.

The record itself has no default and cannot be optional, but a nested one may use
`default_factory=Address`. Private fields stay out and need a default. A `datetime` in a
record is local, without an offset. A list of records needs `hug[dev]`. A command that takes a
record cannot be saved with `python -m hug save`. See [records](records.md) for the rest.

## Say what a call does

```python
@hug.action("delete", confirm="Delete this order for good.")
def remove(number: int) -> None: ...
```

Use `"read"`, `"change"` or `"delete"`. Hug never guesses it, so a function that says
nothing stays unstated. With `confirm` a person has to agree before the function runs,
and each interface asks in its own way:

| Interface | What it does |
| --- | --- |
| Command | Asks at the terminal. A script adds `--yes`, or nothing runs |
| HTTP | Refuses `change` and `delete` on GET. Answers 428 until the request has `Hug-Confirm: yes` |
| MCP | Tells the client that a tool only reads, or may destroy. The tool gets a `confirm` input, to set after asking the person |
| Terminal form | Asks after Submit |
| Python, `hug.local`, `hug.call` | Runs. A program acts on its own account |

Permission comes first, so a caller without it learns nothing. Over HTTP and MCP Hug
cannot see whether a person was asked. It makes sure that nobody forgets to say so.
Pages, forms in a page and streams of hug-dev refuse a function with `confirm`, and a
table refuses one that changes something.

## Say how far it is

```python
def load(files: list[str]) -> int:
    for file in hug.progress(files, "Loading"):
        read(file)
    return len(files)
```

`hug.progress` counts the items, or takes a fraction such as `hug.progress(0.5, "Half")`.
Each interface shows it in its own way, and without one it does nothing:

| Interface | What it does |
| --- | --- |
| Command | One line on the terminal, gone at the end. Nothing when errors go to a file |
| MCP | Sends the fraction to a client that asked for it |
| Terminal form | Shows it below the form |
| Task | Keeps the fraction with the job |
| HTTP | Nothing. An answer is one piece |

The words stay on your machine. Only the fraction leaves it. Where a caller can
cancel, `hug.progress` is also the place where the function stops.

## Offer it as a command

```python
main = hug.Command(quote, result="print").main
```

Point an entry point at `orders:main`. A required input such as `item` can be
given by position or as `--item`. Each rule appears in `--help`, and breaking one
exits with status 2.

Reading a live function takes about 25 ms. Save the command to avoid that:

```sh
python -m hug save orders:main launch_orders.py
python -m hug save orders:main launch_orders.py --check
```

Then point the entry point at `launch_orders:main`. Keep that module beside your
package and not inside it, because importing anything in a package imports the
package first. Help, the version and mistakes then never import the application.

Before it runs anything, a saved command imports the live one and compares. If
the function, its rules, the settings or the group changed, it warns and runs
live instead. Keep `hug.Command` and `hug.Group` in a module of their own, with
light imports, so that this stays fast.

Help and the accepted words stay old until you save again. Run the `--check` line
where you run tests. It fails when the file is out of date.

`hug save` replaces a file only if it wrote it.

## Put functions in groups

```python
import hug
from orders import purge, quote
from people import is_operator

admin = hug.Group("admin", description="Look after orders.", requires=is_operator)
admin.cli(purge)

app = hug.Group(version="1.0")
app.cli(quote)
app.include(admin)
main = app.main
```

`orders quote tea` and `orders admin purge` now work, and so does `--help` at each
level. `cli` is also a decorator. It takes the settings of `hug.Command`. A
command in a group prints what its function returns. `result="status"` makes a
whole number the exit status, which is what `hug.Command` does by default.

A group's name counts where it is included, so `admin.main` starts at `purge`.
`include(group, name="staff")` uses another name. You can include a group first
and fill it later. `hug.mount` closes it, since the module has its commands then.

`requires` guards every function in the group and in the groups inside it, on
every interface. A check takes no arguments and returns True to allow the call.
With hug-dev it may also name `request`, `response`, `context` or `module`.
Anything else refuses it, including an error or a forgotten `return`. Outer
checks run first, after the words are read and before any rule or the function.
With hug-dev a command runs each `callback=` before the checks, since it is setup
that they may need. Keep effects that need permission out of it.
Help asks nobody. `group.cli(requires=...)` and, with hug-dev,
`group.get(requires=...)` add a check for that one entry.

**A check belongs to the group, not to the function.** What a group asks holds for
what that group offers. Offer the same function somewhere else and only the checks
given there apply: in another group, as an MCP tool, in a form, with `hug.Command`
or with `hug.call`. The same is true of `callback=`. Hug never offers a function
by itself: `hug run app.py purge` refuses when a guarded group in that file has it.

To ask on every interface, put the check on the function. With hug-dev,
`@hug.managed(requires=...)` does, and so do `@hug.cli` and `@hug.get` outside a
group. An interface that cannot ask such a check refuses the function.

A group
that runs on its own, as with `admin.main`, asks its own checks and not those of
the groups around it. Offer only the outermost group.

A group belongs to the core, and each interface brings its own methods. Without
hug-cli, `group.cli` says what to install. Each interface reads only its own
entries, so what one records never concerns another. A group checks names and
settings at once, and the rest when it starts, is saved or completes a word.

hug-dev uses the same class. It adds `get`, `post`, `route`, `stream`, `openapi`
and `lifespan`, and settings such as `prefix=`. An application that needs only
hug-cli starts the same way with hug-dev installed. One that uses what only
hug-dev has, such as `callback=`, gets the runner of hug-dev.

## Offer functions over HTTP

`hug[http]` is enough for an API. It is pure Python and runs on any ASGI server.

```python
import hug
from hug.asgi import Application

api = hug.Group(version="1.0", prefix="/api", requires=is_operator)


@api.get("/orders/{number}", tags=["orders"])
def order(number: int, full: bool = False) -> Order: ...


app = Application(api, host="shop.example", scheme="https", concurrency=4)
```

Run it with `uvicorn orders:app`. For a WSGI server such as gunicorn, import
`Application` from `hug.wsgi` and leave out `concurrency`. `GET /openapi.json` describes every route, and
so does `api.openapi()`. Path parameters stand in the path. GET and DELETE read
the other inputs from the query. POST, PUT and PATCH take a JSON object or a form,
and the query too. A caller gets every mistake at once:

```json
{"errors": [{"source": "query", "field": "full", "code": "invalid_boolean",
             "message": "full must be true or false."}]}
```

A check in `requires=` may name `request`, to read `request.get_header("X-Key")`.
It runs before the inputs are checked, and only True allows the call. A record
shows its public fields, so `_cost` stays private. An error inside a function
becomes an empty 500, and the details go to the log. An input with a name such as
`password` is refused, because a URL or a log would keep it.

Test without a server:

```python
with hug.TestClient(api) as client:
    assert client.get("/api/orders/7").status_code == 403
```

These answer exactly as they do with `hug[dev]`. Whatever needs hug-dev says so,
such as `provide=`, `response_model=`, streams, uploads, async functions, lists
of records as input, `hug.auth`, the HTML page at `/docs` and the native server.

## Offer functions as tools to AI clients

`hug[mcp]` is enough for a local server of tools. It is pure Python and does not
install the SDK of MCP.

```python
import hug

app = hug.MCP("shop", instructions="Look things up before you answer.")


@app.tool(annotations={"readOnlyHint": True})
def find(words: str, limit: int = 10) -> list[Item]:
    """Find items by name."""
    ...


if __name__ == "__main__":
    app.run()
```

Give an AI client the command `python shop.py`. What the application prints goes
to stderr and never into the conversation. Models often send `"2"` for a number,
so numbers and switches are read from text. `strict_input_validation=True` refuses
that. An input with a name such as `token` is refused, because a model would read
it.

Whoever can start the server can use its tools. To decide that yourself, add a check.
It follows the rules of a group: a function without arguments, and only True allows.

```python
app = hug.MCP("shop", requires=is_operator)


@app.tool(requires=may_delete)
def remove(number: int) -> None: ...
```

Hug asks each time. A tool that is refused is not listed, and calling it says
"Permission denied." before its inputs are read. With `hug[mcp-sdk]` the same holds for
resources, prompts and mounted applications.

A refusal says whether the function ran:

```python
async with hug.MCPClient(app) as client:
    assert (await client.call_tool("find", {"words": "tea"})).data == [...]
    with pytest.raises(hug.MCP.InvalidArguments):  # It did not run.
        await client.call_tool("find", {"limit": "many"})
```

These answer as they do with `hug[mcp-sdk]`, which adds resources, prompts, HTTP,
progress and async functions. Without it each of them says what to install.

## Show functions in a terminal

`hug[tui]` shows a function as a form, or a page that you compose. It is pure Python
and needs curses, which Windows does not have.

```python
import hug

hug.tui.form(quote)
```

Tab moves, Enter edits or submits and `q` leaves. Each input shows its default and
what it asks for. Nothing runs before you submit, and a mistake says what to correct.
A password stays hidden. What the function prints is not shown.

```python
from hug import ui


@ui.page("/", state=list)
def page(items):
    return ui.column(
        ui.display(f"Added {len(items)}" if items else "Empty"),
        ui.button("Add", items.append, 1, key="add"),
    )


hug.tui.run(page)
```

Without a terminal both raise RuntimeError before they change anything. Test a page
with `hug.tui.View(ui.session(page))` and its `frame(width, height)` and `key(name)`.
[Terminal composition](terminal-composition.md) covers the rest. Forms inside a page,
`@hug.tui()` and web elements need `hug[dev]`.

## Keep records

`hug[storage]` keeps dataclasses in SQLite under the same rules, and brings no
interface.

```python
@dataclass
class Order:
    item: Annotated[str, hug.Length(max=40)]
    units: Annotated[int, hug.Range(ge=1)] = 1


orders = hug.store.sqlite("orders.sqlite3").collection("orders", Order)
number = orders.add(Order("tea", 3))
```

A record that breaks a rule is not saved, whoever calls. `orders.recent()` returns a
`hug.Page`, which HTTP gives as `items` and `next_cursor`. See [records](records.md).

## Do work later

`hug-tasks` keeps work in a private SQLite file until a worker runs it, with the rules
of the function. It needs nothing but the core:

```python
from hug_tasks import Queue, task


@task(repeatable=True, retries=2)
def load(files: list[str]) -> int: ...


job = Queue(".hug-tasks/jobs.sqlite3").submit(load, ["a.csv"])
```

`python -m hug_tasks worker app.py` runs what is queued, and `python -m hug_tasks tasks`
lists it. With hug-dev these are `hug worker` and `hug tasks`. `job.result()` waits for
the result. See `extensions/tasks/README.md` for timers, graphs, retries
and what happens when a worker dies.

Async functions, project plans, named services and `@hug.task` in place of the import
need `hug[dev]` as well.

## Say what you ship

List the interface in your dependencies, and nothing you do not use:

| You use | Dependency |
| --- | --- |
| Rules, examples, `hug.local` | `hug` |
| `hug.Command`, `group.cli`, `group.main` | `hug[cli]` |
| `group.get` and the like, `group.openapi`, `hug.TestClient`, `hug.asgi`, `hug.wsgi` | `hug[http]` |
| `hug.tui.form`, `hug.tui.run` and pages with `hug.ui` | `hug[tui]` |
| `hug.store`, `hug.Reference`, `hug.Unique` | `hug[storage]` |
| `hug_tasks` | `hug[tasks]` |
| Anything else, such as `hug.get` or `hug.table` | `hug[dev]` |
| Tools with `hug.MCP`, and `hug.MCPClient` in tests | `hug[mcp]` |
| `hug.mcp`, and resources, prompts, HTTP or sessions of MCP | `hug[mcp-sdk]` |

Your own environment has everything, so a missing entry shows only at a user.
`hug check app.py` finds it. It compares the names a file uses with its script
metadata or the nearest `pyproject.toml`, and never imports the file:

```text
app.py:3:8-3:19  HUG-NEED-001 unresolved
  hug.Command needs hug[cli], which pyproject.toml does not list.
  Add "hug[cli]" to the dependencies.
```

It counts optional dependencies and dependency groups as listed. Use inside
`try: ... except ImportError` is a choice, and so it says nothing. Without a
`[project]` table there is nothing to compare. A finding is unresolved and not
an error, because another dependency may bring the interface. `--strict` makes
it fail. The example in `examples/packing` ships with `hug[cli]` alone.

## Come from Hug 2.7

```sh
python -m pip install --upgrade "hug[dev]"
```

Ask for `hug[dev]`. Plain `pip install --upgrade hug` installs the core alone.
The `hug` command is then gone, and `hug.get` says what to install. To return,
run `pip uninstall hug-dev hug-cli` before you install 2.7. They would otherwise
stay behind and share the `hug` command with it.

With `--no-deps`, as some lock files use it, pip can remove 2.7 after it installed
`hug-dev`, and the `hug` command with it. Uninstall 2.7 first in that case.

What changes for a 2.7 application:

- `@hug.local()` is now `@hug.managed()`. Plain `hug.local` raises on a wrong
  input and converts nothing.
- A `requires=` check must return `True`. One that returned nothing let the call
  through in 2.7.
- `hug` no longer passes on the names of falcon, such as `hug.HTTP_400`. Use
  falcon, or the plain number.

[Managed calls](managed.md) lists what else carries over.

## Write another interface

```python
prepared = hug.prepare(quote)
prepared.description                     # plain data that JSON can hold
prepared.call({"item": "tea"}, "json")   # or "text", or "python"
prepared.confirm                         # ask a person this, then confirmed=True
```

`description` has the inputs with their types, defaults, limits and choices, the
rules, the examples and the result. A ready-made rule is explained in full. A
custom one shows its message and says that it is checked only when the function
is called. The default of an input with a sensitive name is left out. `markers`
holds whatever `Annotated` said that the core does not understand, which is how
an interface gets its own options. Refuse a marker that you do not know. Those on
the result are under `return`. `hug.Command` raises ImportError, not
AttributeError, when hug-cli is missing, so look for a name in `hug.__all__` and
not with `hasattr`. The complete example in
`examples/outside_interface` uses public names only.

Run the call inside `hug.running.execution(report, cancelled)` to hear of its progress
and to say when nobody wants the result any more.

To work with groups, record a function with `group.add("mine", name, function,
settings)` and read `group.entries("mine")`. Each `hug.Entry` has its function,
settings, path, tags and every check around it. Call `entry.permit()` before you read the
inputs. It raises PermissionError.

## What belongs in the core

Something enters when at least two interfaces need it, and when it says what is
meant and not how it looks. Everything below was designed for Stage 1. Only what
a command needs has moved.

| Meaning | Needed by | State |
| --- | --- | --- |
| Inputs, types, defaults, limits, choices | All | In the core |
| Rules, guarantees and examples | All | In the core |
| InputError, Busy, withheld results | All | In the core |
| Sensitive names | All | In the core |
| Groups: names, groups inside groups, description, version, tags | CLI, HTTP, MCP | In the core |
| Permission for a group or one entry, without knowing the caller | CLI, HTTP, MCP, terminal | In the core. Only True allows |
| Public form of a result: records without private fields, dates, enums | CLI, HTTP, MCP, terminal | In the core |
| Records as input | CLI, HTTP, MCP, terminal | In the core |
| Files and stream items | HTTP, forms, Python and description tools | Core declarations. Transport and resource cleanup belong to the host |
| Lists of records as input | HTTP, MCP, terminal, storage | Requires hug-dev |
| Pages of results: `hug.Page` | HTTP, MCP, storage | In the core |
| Headings, text, tables, images, links | CLI, HTTP, MCP, terminal | Headings, text, images and links are in the core. Interactive tables and layout stay in hug-dev |
| Whether a call reads, changes or deletes, and needs confirmation: `hug.action` | CLI, HTTP, MCP, terminal | In the core, which refuses a call that nobody confirmed |
| Permission that needs the request or the signed-in person | HTTP, MCP, terminal | hug-http gives `request`. hug-cli refuses a check that takes arguments |
| Values the host supplies, such as the signed-in person | HTTP, MCP, terminal | Core invocation suppliers. Left out of public inputs |
| Progress: `hug.progress` | CLI, MCP, terminal, tasks | In the core |
| Flags, sections, exit status | CLI only | Stays in hug-cli |
| Routes, status codes, login, styling, storage | One interface | Stays out |

Textarea, for example, is a form control. Its meaning is long text, so the core
would say that and a form would choose the control.

## Two implementations of the rules

Programs that run a function use this Python code. Tools that read source without
importing it, and the native server, use Rust. `tests/corpus` and
`tests/test_core_rules.py` hold them to the same answers. Add cases there before
adding a rule.

# Shared core: evidence from Stage 3

Stage 3 completes hug-http, hug-mcp and hug-tui on the core, and then hug[storage].
All four are built. Each installs and runs without the others. All numbers are from Linux
x86-64 and CPython 3.12 unless it says otherwise.

## hug-http

`hug[http]` offers several routes with permission, OpenAPI, a test client and an
ASGI application. It uses the public names that exist already.

| Gate | Result |
| --- | --- |
| API-only install at most 500 KB | 71,092 bytes including hug (50,364) and hug-http (20,728) |
| No CLI, terminal, MCP or source analysis | A test lists the loaded modules. Only hug and `_hug_http` |
| HTTP contract after the approved text fallback | 340 recorded requests and the whole OpenAPI document equal those of hug-dev, except as listed below |
| Same rules as every interface | 88 corpus cases, and 7,200 random calls compared with the core |
| Python versions | Package tests pass on 3.11, 3.12 and 3.14 |
| A real server | A few requests each through uvicorn and gunicorn. No load test |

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
- A Literal of integers works as an input. hug-dev refuses it, which the corpus lists as open.
- A default beyond 64 bits works. hug-dev refuses to start.
- Mistakes in a declaration name the route and the function, and use ValueError or
  TypeError.
- A `type` alias works as a result type. hug-dev refuses it.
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
| Same answers as hug-dev with the SDK | 68 tool descriptions and 207 recorded calls are equal |
| A real client | The client of the official SDK lists and calls tools, and checks results against the schemas |
| Same rules as every interface | 88 corpus cases and 7,200 random calls |
| Size | 63 KB with the core |

The name `hug[mcp]` used to install hug-dev and the SDK. That is `hug[mcp-sdk]` now.
With hug-dev but no SDK, `hug.MCP` is the one of hug-mcp when that is installed.

### Where hug-mcp alone differs

- With `strict_input_validation` it says which argument is wrong. The SDK's check
  gives one general message.
- It needs a type on each input, and a tool name of letters, digits, `.`, `-`, `_`.
- A float result that is not finite fails like any other, without its own message.
- Resources, prompts, HTTP, sessions, timeouts and async functions are refused with
  what to install.

The code that names each wrong input, and the JSON Schema, moved from hug-http to
the core, because both interfaces need them.

## hug-tui

The terminal host, its pages and its sessions moved out of hug-dev, which depends on
hug-tui now. `hug.tui.form(function)` is new. It is a form on the rules, messages and
public results of the core.

| Gate | Result |
| --- | --- |
| Terminal support on the core | A form with a rule, a mistake, a correction and a result, in a pseudo-terminal. The terminal is as before when it ends |
| No other interface | `hug[tui]` installs hug and hug-tui, 91 KB |
| Existing terminal tests | All pass with hug-dev |

`hug.tui.run` also takes a page. Forms inside a page still need hug-dev, because its
native binder reads them.

## hug-storage

`hug.store` moved as it was, with `hug.Reference` and `hug.Unique`. hug-dev depends on
it. The limits of a field are checked by the core in Python, or by the native binder
where hug-dev is installed.

| Gate | Result |
| --- | --- |
| Existing store tests pass | Yes with hug-dev. With hug and hug-storage alone 10 of the 11 files pass, and the other one runs `hug` itself |
| Existing data files open | A file from before the move opens, gives the same records and takes a change |
| An application with only hug[storage] installs no interface | Yes, 76 KB with the core |
| A CLI or API install does not include it | Yes |
| Record rules hold for saved data and on every interface | The same checks run before a write |

The core gained what storage and the interfaces share: `hug.Page`, text enums and
reading a record without running its code. HTTP and MCP read results that way too.

## What a call does, and who agreed

`hug.action(kind, confirm=)` says whether a function reads, changes or deletes, and what
a person has to agree to. The core raises `hug.NotConfirmed` unless an interface passes
on that someone agreed, so an interface that forgets cannot run the function. In hug-dev
the guard that every interface goes through does the same. `packages/tests/test_action.py`
holds the command line, HTTP, MCP and the terminal form to it, with and without hug-dev.

`hug.MCP(requires=)` and `app.tool(requires=)` are optional checks with the rules of a
group. In hug-dev one place decides what a client can list and use, so they cover
resources, templates, prompts, completions and mounted applications too.

## The core

50,364 bytes of at most 100,000. The earlier measurement of `import hug` was 0.6 ms on top of bare Python.

The Stage 1 benchmark on the declaration wheels at `6cc57df9`, 30 samples per case on CPython 3.12,
gave median isort startup of 16.9 ms for help, 15.7 ms for version, 15.4 ms for an
unknown option and 15.1 ms for a bad value. The gate is 18 ms median. Sorting stdin
took 98.2 ms and checking a file took 98.2 ms.

## One owner for each file

hug-dev depends on hug-cli, hug-storage and hug-tui. `hug[dev]` adds hug-http and
hug-mcp, whose names hug-dev has in a fuller form. A test checks that no two of these
folders have a module of the same name, except `hug.asgi` and `hug.wsgi`, where that is meant. The
older hug-core, hug-http, hug-mcp and hug-tui builds are removed. So is their fast=
setting for orjson. `hug.wsgi` keeps what their HTTP build had.

## The first review

An independent model read hug-http, hug-mcp, hug-tui and hug-storage and did not sign
them off. All its findings were real, and each has a test or a recorded answer now.

- A header that stood twice counted once, as the last one, so a proxy and a check could
  each act on another value. A call with a check or a confirmation is refused when any
  header stands twice. Two `Authorization` or `Content-Type` headers are always refused.
- `hug.wsgi` under a prefix could take the prefix off twice, and had no answer for the
  root of the mount. The path and the target as it was sent must now agree.
- hug-mcp gave a function half of a surrogate pair as text. That is a wrong argument.
- A redirect to the other slash left out the prefix.
- Over MCP, the reason of `hug.Busy` and an `InvalidArguments` from inside a function
  reached the client. The second also said that nothing had run.
- A local time with an offset was published as it was, and a date, a path, a set or
  an Enum of numbers without a declared type. These are withheld, as in hug-dev.
- The schema was wrong for `Literal[True]`, a plain `set` and a `type` alias.
- hug-storage accepted a whole number beyond any float. hug-http named a number of
  5,000 digits a wrong object, and accepted dotted names inside one. `hug.wsgi` did
  not check the method and the characters of headers.
- A form could not empty a text that has a default, and hid a default such as `(a)`.
- `hug check` did not see what a server uses of the SDK beyond the settings of
  `hug.MCP`, nor `tui()` and `ui()` imported by name.

## Progress and work later

`hug.progress` moved to the core, in the public module `hug.running`. hug-cli shows one
line on a terminal, hug-tui shows it in the form and hug-mcp sends the fraction to a
client that asked. The words stay on the host, as in hug-dev. hug-http has no place for
it and ignores it. Another interface uses `hug.running` in the same way.

hug-tasks follows hug-storage now. `hug[tasks]` installs hug and hug-tasks, without an
interface. `python -m hug_tasks` runs and lists the work. Async functions, plans, named
services and `@hug.task` still need `hug[dev]`, where all earlier tests pass. A task
with `confirm=` is queued from the command line only with `--yes`.

A difference: the worker of hug-dev accepts `True` for a whole number in a queued call.
The worker on the core refuses it.

## Records as input

A dataclass is an input of every small package now. Its public fields are inputs such as
`parcel.weight`, as in hug-dev, and it is built after all checks. The answers of hug-dev
to the new record requests and 38 more tool calls were recorded first, and hug-http and hug-mcp
give the same ones, with the same schemas. The comparison found a dotted name over MCP
that could replace a nested value, before it was committed. It also found two older
differences of hug-http, which repeated a private name in an error and called a value in
two places undeclared.

The HTTP recorder used a shortened request body as a key. That let later cases
overwrite 21 answers. Repeated labels now include the request number, so all 340
responses participate in the comparison. A Python caller supplying both a record and
a field of that record gets an input error.

Not in the core: a list of records, an optional record, and saving such a command.

## Found before the second review

The second review ended early and left no report, but its scripts ran. They showed five
faults in what the first review had not seen. Each has a test.

- In hug-dev, `--note --yes x` without a value for `--note` counted as agreement and
  gave `x` to `--note`. So did a `--yes` among the words for another program. `--yes`
  is an option like any other now, before those words only.
- In hug-dev, agreement to one command or tool also answered for another function with
  `confirm=` that it called through an interface. One call takes the agreement.
- `@hug.ui(provide=)` ran a function with `confirm=` without asking. It is refused at
  the start, as it was without `provide=`.
- hug-mcp published every text of `MCP.Error`, also of a subclass or with several
  lines. It publishes one line that was written for the client, as hug-dev does.
- `hug.wsgi` accepted header names with a space, a colon or a letter outside ASCII.

## Returning content

Headings, text, links and images now have one owner in the core. CLI, MCP and
terminal forms can display them as text. The shared corpus checks the actual words
for a column, a table and a display node across CLI, HTTP and MCP. A table describes
its columns without reading any rows. A function link gives its label without
its arguments. An image gives its alternative text. A layout keeps reading order
and substitutes a marker for interactive controls.

The approved HTTP default is `text/plain; charset=utf-8` for a top-level component
with no explicit format or declared response schema. Both OpenAPI descriptions add
a string under `text/plain` alongside JSON for dynamic responses. This changed ten
OpenAPI entries in the recorded application and none of its 340 recorded replies.
`packages/tests/test_content.py` checks the new responses directly, including
empty text, Unicode, denial, call count, nested values and explicit overrides.

On Linux x86-64 the wheel, example, Rust and lint checks passed. Of 469 Python
test files, only the three-second Ctrl+C check in test_level_zero timed out in
the parallel run. All 14 tests in that file passed in isolation. The new record
and content suites also ran from outside the checkout on the small wheels on
3.11, 3.12 and 3.14, and with hug-dev on 3.12. The requested review retry ran
out of provider quota before returning findings.

## Shared declarations

The core owns `File`, `provider` and `ServerSentEvent`. Python calls check bounded
bytes, and the full form host uses the same file declaration. Core plans take
zero-argument invocation suppliers for private parameters. The full host still
owns request and application scopes, dependency graphs and cleanup. Stream
descriptions read the item type from sync or async generator annotations. The
HTTP host uses the same item reader and retains the wire format and cleanup.
A synchronous call cannot consume a generator accidentally. The small interfaces
do not acquire request resources, read arbitrary files or start HTTP streams.

The core now groups local calls with binding and pages with the other result
types. CLI enum defaults moved to the worker that consumes them. The declarations
fit in the original 50,000-byte limit. With the core installed alone, all 39 core tests
passed and the checked local call took 2.71 µs. Both type checkers passed the
typed example. The task wheel and source archive passed the extension boundary
check and the task-only environment contained just hug and hug-tasks.
The 469 test files passed after rerunning portability with the updated Git file
list and the Ctrl+C timeout in isolation. All 17 task test files passed with
their environment-specific skips. Rust tests, Clippy, formatting, wheel checks,
the example checker and the three installed Python package suites passed.

## Review of the final declarations

The reviewer rechecked the earlier fixes and found four more blockers on
`b627c6d63`. Each now has an installed regression test.

- The task command checks wrapped functions and parent tasks before enqueueing.
  Only the full `--yes` flag counts. The tests check both decorator orders and
  that refusals leave the queue empty.
- Stream descriptions check input defaults, JSON item types, event data and
  unsupported guarantees without reading a stream. Invocation providers refuse
  variadic arguments and replaced signatures.
- A top-level content fallback gives `hug.ensure` its public text. A Python
  caller still receives the original object after the check passes.
- Tasks with only the core accept ISO timestamps with offsets and use
  `Prepared.flatten` for nested JSON records. Dotted aliases, missing objects,
  extra fields and file markers are refused. The full adapter now constructs
  nested records instead of putting the entire dictionary in the first field.

The full form host requires a single File marker. The core keeps that same
restriction, including for inline help strings.

## Task and output recheck

The review of `6cc57df9` found four further differences. The worker now
uses the same core binding for `hug.local` tasks with or without hug-dev.
Dates, times, paths and other command words stay strings in the queue until
the worker reads them. The full host checks policy before this call.
A record must arrive as an object. Both installations reject file inputs
at submission and when invoking a saved job.

Standalone HTTP, MCP and terminal forms project the result once before
checking guarantees. Tests cover private dictionary keys, private record
fields, a typed heading with a failing guarantee and the default text response.
A direct Python call still returns the Python value.

## Records inside task arguments

The review of `4cce71ed` confirmed the wrapped task, file and public output
fixes. It found that hug-dev still passed values inside containers to a
record constructor without checking the fields. The JSON adapter now refuses
records inside unions, lists, tuples and mappings at submission and before
running saved jobs. A separately named record can still have nested record
fields. Installed tests exercise both task environments and verify that
refusals leave the queue empty and the handler untouched.

The review of `9b151aa7` found that local conversion expanded Python 3.12
type aliases after the adapter had checked the input declaration. The adapter
now checks alias targets inside containers too. Tests cover submission and
saved-job invocation for aliases of records, record lists and bounded file
inputs. A scalar integer alias still converts successfully. The review of
`a308412b` found that a specialized record such as `Parcel[str]` stores
its class in the type origin. The adapter now checks that origin as well as
the arguments, including inside aliases and lists.

A fresh Astra reviewer signed off on the alias and generic record fixes at
`43e96a04`. Four focused tests passed in each of three installed Python 3.12
environments. Separate probes confirmed that invalid inputs reached neither
the record constructor nor the handler. Valid ordinary records and scalar
aliases still worked.

On the same revision, all 469 Python test files and all 17 task test files
passed with their environment-specific skips on Linux x86-64. The installed
task parity tests passed with and without hug-dev on Python 3.11, 3.12 and
3.14. The alias test requires 3.12 or later. Wheel and extension boundary
checks passed.

## End-to-end review of `71feb48f`

The review found six blockers and three related concerns. The revised tests
cover permission iterators, terminal refusal, wrapped response types,
stored Email and NonEmpty fields, stale task consent, duplicate MCP keys,
shortened CLI consent flags, changed HTTP actions, command output and
wrong-type record defaults.

Permission iterators are captured once. A form returns its first correction
without retrying. The standalone MCP reader rejects duplicate object keys
at every depth. Command confirmation requires a separate `--yes`. The worker
compares the action and confirmation text recorded for each node before
claiming a job. A prepared HTTP route refuses a changed action.

HTTP, MCP and forms resolve the result type on the underlying function.
Printed command records use the public representation. Record defaults
are validated as Python values. Storage applies Email and NonEmpty on
inserts and updates, including fields of nested records.

The recheck of `7899b0b2` found two more cases. Standalone CLI and HTTP
decorators now retain permission checks across repeated use. Command printing
withholds unsupported mapping objects, respects declared TypedDict fields
and keeps arbitrary-size integers without imposing the HTTP wire limit.

The compressed core budget is now 100,000 bytes. The runtime workflow checks
the wheel after building it. The 500 KB HTTP-only budget is unchanged.

The review of `192363f2` found that printed TypedDict results could lose
field rules and required keys. Text projection now resolves postponed
Required and NotRequired annotations and retains Annotated checks, including
in nested dictionaries. Typed images use their alternative text.

## End-to-end sign-off

A fresh Astra reviewer signed off on Stage 3 at `30be647b`. On Linux x86-64
with CPython 3.12 the reviewer ran 178 tests per host, with 8 standalone
and 19 full-host skips, and 17 task parity tests per host, with 2 full-host
skips. Separate probes verified nested postponed required fields, bounds,
undeclared fields and typed CLI image output.

The implementation run passed 469 Python test files, 17 task test files
and the core-only task parity suite. The standalone package suites passed
on Python 3.11, 3.12 and 3.14. The local wheel check and extension boundary
checks passed. The CI size check was tested locally at and above the limit.

## Still open

- Explicitly typed images in MCP and terminal forms still expose path and
  alternative text. The plain-text fallback covers undeclared results.

- Case-insensitive `hug.Unique` records the Unicode version of Python. After an
  upgrade of Python, such as 3.12 to 3.14, the collection does not open and asks for
  a migration. This is older than the stage.
- Interactive tables still require hug-dev.
- The runner of hug-dev asks for a confirmation before hug.require is checked. hug-cli
  asks after it.
- The explorer, the desktop app and Flutter refuse a function with confirm=, because
  they do not ask yet.
- Lists of records as input, and `hug.auth` without hug-dev.
- A type checker sees the methods of hug-dev. With hug-http alone they are Any.
- hug-dev keeps its own copy of the ASGI rules and of the public form of results.

## Not tested

Windows, macOS, ARM, Python 3.13, the changed CI workflows, and hug-http under load
or behind a proxy. A screen reader or another terminal than xterm.

# Test a function across interfaces

From `examples/shipping`, first review what Hug will run.

```sh
hug test calculate_shipping --interfaces --plan
```

The installed Hug interpreter checks the fixture without importing the app.
The JSON lists each case by number, its adapters and whether it expects a
return value or an error. It omits inputs and expected values. For example,
a case with `["python", "cli", "http"]` makes three separate checks.
`doctest` means Hug will look for runnable examples. `docs` requests a
documentation check. `presentation` indicates saved form settings.

Review the source and any resources it uses before running the suite.
Each check gets a fresh process and temporary directory. Writes to an
external database or service can survive every check. Use disposable
resources. The plan grants no access, checks no optional runtime
dependencies and does not freeze the files. Recheck edits before running.

The shipping fixture opts into [seven adapters](#check-one-example-across-seven-interfaces)
for each of Domestic, International and Empty. The fourth case checks
invalid input through CLI and HTTP. Including the documentation check,
expect 24 passes. The TUI, Flutter and Flutter web checks exercise
sessions without rendering a screen.

Use Python with curses, `hug[app,mcp]` and permission to listen on
loopback. Missing dependencies block the suite before any case runs.
For a smaller run, set each `adapters` list in a disposable copy to
`["python", "cli", "http"]` and review the plan again.

To execute the suite on trusted code, omit `--plan`.

```sh
hug test calculate_shipping --interfaces
```

## Replay public assertions without a fixture

In `examples/quotes`, try the three return assertions on `quote_shipping`.
Choose adapters explicitly. The first command only plans. The second
can call the function **six times**, once per assertion per adapter.

```sh
hug test quote_shipping --interfaces --examples cli,http --plan
hug test quote_shipping --interfaces --examples cli,http --json
```

Hug reads literal `@hug.example(...).returns(...)` declarations in source
order, followed by `returns` cases in `file.quote_shipping.examples.json`
in file order. The plan numbers those cases and identifies their origins.
The `excluded` count covers drafts, expected exceptions and cataloged
doctests. In this example the negative-weight case stays out. Invalid
catalogs and selections with no return assertions stop before import.
Hug leaves any `.hug.json` alone and never records a result. Use synthetic
public values, including in the expected answers.

To exercise [all seven adapters](#check-one-example-across-seven-interfaces),
replace `cli,http` with `all`. Review the plan again before authorizing
**21 calls**. This selects Python, CLI, TUI, Flutter, Flutter web, HTTP
and MCP. It requires the app and MCP extras and a local loopback listener.
The three session checks run without rendering a client. Choose `browser`
explicitly for rendered HTML. A missing adapter blocks the entire run.
A matching adjacent stub can supply simple missing input annotations.
For individual case selection and revision-bound replay, use a fixture.

### When a whole number should be a float

For `def quote(weight: float)`, the example `@hug.example(weight=10)`
passes an `int` to direct Python calls, including `hug test --example` and
the suite's Python check. Typed adapters such as the CLI bind a `float`.
A handler that checks `type(weight)` can therefore give different answers.
Write `@hug.example(weight=10.0)` (or `"weight": 10.0` in companion JSON)
if every adapter should receive a float. Review the plan again after editing.

`hug check --examples file.py` identifies the parameter in a return
assertion. Interface plans and reports use one-based case and parameter
numbers in `notes` to keep names and values private. These notes leave
strict checks and pass counts unchanged. Hug never rewrites the literal
or supplies an omitted default. A boolean such as `True` remains invalid
for a float input.

## Compare a direct call with a typed adapter

From `examples/fidelity`, start with one named Python assertion. Then
review the transport checks before authorizing them.

```sh
hug inspect arithmetic.py:calculate --examples
hug test arithmetic.py:calculate --example Tenths
hug test arithmetic.py:calculate --interfaces --examples all --plan
hug test arithmetic.py:calculate --interfaces --examples all --include-failures --plan
hug test arithmetic.py:calculate --interfaces --examples all --include-failures --json
```

The default suite requests 21 calls. Adding `--include-failures` requests
28, including seven attempts to divide by zero. One failed check does
not authorize a retry. Read `calls` as a budget. Missing dependencies stop
the suite and invalid inputs can stop before a handler runs. The plan
lists required runtimes, omissions and evidence per adapter. External
effects are unknown. The plan is import-free and grants no authority.
Use a reviewed fixture for revision-bound execution of a single adapter.

```python
@hug.example(a=10, b=0).raises(
    hug.InputError, field="b", message="Choose a nonzero divisor."
)
def divide(a: int, b: int) -> float:
    if not b:
        raise hug.InputError("b", "Choose a nonzero divisor.")
    return a / b
```

Only qualified `.raises(hug.InputError)` decorators enter this opt-in
selection. Without a field or message, any single safe correction on a
declared public field matches. Supply both to pin the exact public promise.
Use synthetic public text. Inspection publishes the declaration. Plans and
reports withhold the values. Python checks the actual exception. CLI checks
exit 2, an empty result and the correction diagnostic. HTTP checks status
400 and the error object. Sessions check the invalid result and matching
display text. MCP checks `isError` and the structured correction. MCP now
includes an `errors` object member on field corrections, retaining the
existing text. No successful result envelope changes.

Keep failure examples on plain operations with only example decorators.
Wrappers, authorization and preconditions need their own tests. Neither a
generic exception nor a companion string naming an exception establishes
a public correction. Select those Python expectations individually with
`--example`. Rendered HTML and the legacy `native` selection do not replay
these failures. The seven-adapter selection includes Flutter sessions.

### Exact numbers and dates

Use `from decimal import Decimal` and `Decimal("0.10")` for explicit
fixed-point example inputs, defaults and independent expected results.
Use `from datetime import date` and `date.fromisoformat("2024-02-29")`
for dates. The static reader recognizes these forms only with an
unambiguous earlier import. It never evaluates constructors. Direct
assertions restore only the explicitly typed values. Keep normal Python
defaults in the signature. Omitted inputs stay omitted.

Pass Decimal as text to CLI and forms and as a JSON string to HTTP and
MCP. A JSON number is rejected. A declared Decimal result travels as a
string, preserving significant zeros. For example, `"0.30"` differs from
`"0.3"` in this check. The application owns Decimal context, rounding and
range policy. Use Decimal comparisons and raise a field correction for a
domain limit. The portable `hug.Range` rule covers int and float. Ordinary
float arithmetic still gives `0.30000000000000004` for `0.1 + 0.2`.

See the matrix in `examples/fidelity/README.md` for independent
answers, limits and rendered-client checks.

## Run one reviewed check

In `examples/quotes`, run `hug test quote_shipping --interfaces --plan`.
Case 2 checks international shipping through Python, the CLI and HTTP.
To run only its HTTP check, copy the plan's `revision` into this command
in place of `REVISION`.

```sh
hug test quote_shipping --interfaces --case 2 --adapter http --review REVISION --json
```

The receipt reports the case, adapter and whether it passed. A failed
check exits 1. No other cases, doctests or documentation checks run.
An undeclared adapter or stale review exits 2 before importing the app.
Hug compares the function, path, source, adjacent stub and fixture bytes,
plus example and display files used by the plan. It runs the check from those same
in-memory copies. The revision does not cover installed dependencies,
the selected interpreter or external services. Review those separately.

Hug copies a regular adjacent `.pyi` file up to 1 MiB into each temporary
directory. External stub overrides are unsupported for these disposable
checks. Use a clean environment with the intended stub beside the script.
The Python adapter calls the function directly, so Python may accept a
result that the CLI, HTTP or MCP adapter rejects during return validation.

## Write a fixture

Back in `examples/shipping`, the function in `file.py` has a companion file named
`file.calculate_shipping.hug.json`. Hug looks beside the selected script
for `<file stem>.<function name>.hug.json`. The companion file supplies
each adapter's inputs and the answers you expect. The shipped cases use
named inputs for successful quotes. You can also specify individual wire
values, as in this smaller fixture.

```json
{
  "version": 1,
  "docs": "Calculate the cost of shipping a package.",
  "cases": [
    {
      "python": {"weight": 10.0},
      "cli": ["10"],
      "http": {"weight": 10},
      "expect": 12.5
    },
    {
      "cli": ["bad"],
      "http": {"weight": "bad"},
      "error": {"field": "weight", "code": "invalid_float"}
    }
  ]
}
```

The full shipping fixture also checks international delivery and zero
weight. Try changing the first expected amount in a disposable copy. The
report identifies each failed adapter by case number and prints a command
to reproduce the failure. It leaves input and result values out of the
report.

## Reuse a named example

In a fresh directory, save this as `file.py`.

```python
import hug


@hug.example(weight=10, international=True).named("International").returns(45)
def quote(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)
```

Save the following as `file.quote.hug.json`.

```json
{
  "version": 1,
  "cases": [
    {"example": "International", "adapters": ["python", "cli", "http"]},
    {
      "http": {"weight": "heavy"},
      "error": {"field": "weight", "code": "invalid_float"}
    }
  ]
}
```

Run `hug inspect quote --json --examples` to review the public inputs and
expected price without importing the file. Run `hug test quote --interfaces`
on trusted code to check the quote once per selected adapter. Change the
rate in Python and rerun. Each adapter still expects 45. Restore the rate,
then add `"native"` or `"browser"` to the list to exercise the same case
on a prepared machine.

Use an exact name or ID from inspection. Prefer a named decorator or a
stable ID from `file.quote.examples.json` so line edits keep working.
The example supplies both the inputs and its independent `returns` value.
Keep a separate explicit case for invalid input, error codes or a specific
wire representation. Input-only examples and expected exceptions cannot
supply a successful result.

Reuse requires a public, unregistered function with unambiguous scalar
inputs. Hug rejects stale or ambiguous examples before executing any case.
It supplies no credentials or live data. Forms can submit displayed defaults
for omitted inputs. Other adapters leave those arguments out.
Forms use decimal text for numbers and keep booleans as booleans.
For a nullable input such as `weight: int | None = 7`, a named example
with `weight=None` selects null, `weight=0` supplies zero and leaving out
`weight` uses 7. A companion example uses JSON `null`. These choices also
work with `--examples all`. Explicit `browser` and `native` input maps
still accept only text and booleans.

## Check one example across seven interfaces

Use the named quote above with Python curses support and the
`hug[app,mcp]` extras in the interpreter running Hug. Replace the contents
of `file.quote.hug.json` with this fixture.

```json
{
  "version": 1,
  "cases": [
    {
      "example": "International",
      "adapters": ["python", "cli", "tui", "flutter", "flutter_web", "http", "mcp"]
    }
  ]
}
```

```sh
hug test quote --interfaces --plan
hug test quote --interfaces
hug test quote --interfaces --json
```

The first command reviews the selection without loading the project.
The next two commands **each execute the function seven times** on success.
Use only the adapters you intend to run. Change the rate from 4.50 to 5.00
and rerun to see seven failures against the independent expectation of 45.
Restore 4.50 to recover seven passes.

| Adapter | What a pass verifies |
| --- | --- |
| `python` | A direct Python call returns the expected value. |
| `cli` | The installed command exits successfully and prints the expected answer. |
| `tui` | The terminal application's submit action encodes the draft and receives the result. |
| `flutter` | The installed desktop session processes JSON form messages, as with `native`. |
| `flutter_web` | The installed web host handles authenticated open and submit requests on a temporary loopback port. |
| `http` | The in-memory HTTP router returns the expected JSON response. |
| `mcp` | The SDK calls the selected tool over stdio and receives the expected structured result. |

Before importing the project, `flutter_web` probes the loopback transport
with an inert session. Allow a local listener on 127.0.0.1 for this probe
and for each web check. The plan opens no listener.

The three session checks compare the typed result and the returned display
text. They run without a terminal screen, Dart, a window or a browser.
They cannot verify layout, focus, keystrokes or accessibility. Use the
[headless browser check](#add-a-browser-keyboard-check) for rendered HTML.
Selecting both `native` and `flutter` runs the desktop session twice.
In a version 1 fixture, use the `adapters` list of a named inline case
or a referenced example to select sessions. Version 2
page fixtures keep their existing adapters.

The suite JSON includes a review revision, overall `status`, `counts` and
a `checks` list. Each row gives the case number (null for suite checks),
adapter, evidence type and status. Only `passed` means the specified
check succeeded. A `failed` check can include a runtime error or timeout.
A `skipped` row records an omitted check or absent doctest. A
`missing_dependency` or `unsupported` preflight result blocks the suite.
Other declared checks are then `not_executed`. Invalid fixtures can return
`not_executed` with no rows. Review plain output for diagnostics. Reports
omit example names, arguments, results and captured application output.

## Check a named example through MCP

Install the [MCP extra](mcp.md) in the interpreter that runs Hug. In the
quote example above, replace the first case with this one.

```json
{"example": "International", "adapters": ["python", "cli", "http", "mcp"]}
```

Run `hug test quote --interfaces --plan` to review the four checks without
loading the project or the SDK. Then run `hug test quote --interfaces`.
Change the international rate from 4.50 to 5.00 and repeat. All four
checks should fail against the original 45. Restore 4.50 and rerun.

Select `mcp` through an example with a return expectation.
The SDK client starts a fresh local Hug server over stdio, checks
that it lists just the selected tool and calls it once. Hug compares the
structured result with the example. Tool errors and mismatches fail the
check without printing arguments, results or application output. There
is no retry or connection to an existing server. The usual [tool selection
rules](mcp.md#what-a-client-can-see-and-do) apply.

Without the SDK, a suite requesting MCP exits 2 before importing the
project. You can still run a reviewed check for another adapter. To run
just MCP with the SDK installed, use the revision from the current plan.

```sh
hug test quote --interfaces --case 1 --adapter mcp --review REVISION --json
```

## Run one assertion on the trusted module

With the same `file.py`, you can run one example directly. No interface
fixture file is required.

```sh
hug inspect quote --examples
hug test quote --example International
```

The first command reads public cases without importing the module. The
second imports your project and calls the selected function once with its
Python arguments. Run it only on trusted code with disposable resources.
Imports and calls can have side effects. Hug suppresses application output,
but it does not isolate your filesystem, credentials or network.

To check an additional case without editing Python, save this companion
as `file.quote.examples.json`.

```json
{
  "version": 1,
  "cases": [
    {
      "id": "zero",
      "name": "Empty parcel",
      "inputs": {"weight": 0},
      "expectation": {"kind": "returns", "value": 0}
    }
  ]
}
```

Check the saved examples offline with `hug check --examples file.py`.
Add `--strict --json` for machine-readable diagnostics that also fail on
unresolved source findings. Hug checks matching companions for the file's
current public functions, including conflicts with Python examples. It
doesn't import the module, run examples or scan for orphan files. An error
points to the function and names its companion. Plain `hug check file.py`
checks the Python declarations alone. Run the companion check separately
from `--stdin` or `--runtime`.

Run `hug test quote --example zero` or `hug test quote --example "Empty parcel"`.
Both select the same assertion. A recognized literal doctest can also be
selected by its inspected ID. If the signature has a `/`, Hug passes the
supplied arguments before it by position and leaves omitted defaults to
Python. The command omits other examples and doctest setup.
Use `--interfaces` separately to exercise specific adapters.

Choose an unregistered public function and an exact, unambiguous name or
ID. Input-only examples need an independent expectation before testing.
An expected exception, such as `{"kind": "raises", "value": "ValueError"}`,
must name an exception class available in the module or Python builtins.
Subclasses match. A successful assertion reports `PASS` and exits with 0.
A mismatch reports `FAIL` and exits with 1. A refused selection or worker
setup error exits with 2.

If `quote(weight: float)` becomes `quote(mass: float)`, keep the case ID
and expectation. Change just the input key from `weight` to `mass` and run
`hug test quote --example zero` again. Tools can ask
`hug_source::example_edits::repairable` for stale and missing names when one
safe case needs a rename. Choose the correspondence explicitly. The order
of the two lists has no meaning. `rename_input` and `rename_inputs` validate
the complete mapping and return proposed file text for review without writing it.
A rename changes only the selected JSON keys. The values, spacing and
other cases stay byte-for-byte intact. Replacing a whole case can reformat
that case. Adding or removing a case also changes the adjacent separator.
The final document must still fit within 64 KiB, including whitespace.

## Include examples in offline documentation

With the same quote project, review the sample inputs, labels and
expectations before including them in your site.

```sh
hug docs . --examples --explain
hug inspect file.py:quote --examples
hug docs . --examples --build site
```

The first command lists each affected function and counts the cases by
source and expectation. It prints no labels, inputs or expected values.
Run each suggested `hug inspect` command from the project root to read
the actual cases. The build reads the files again, so repeat the review
if they change. A single-function Markdown guide from `hug docs quote`
and local `hug run quote --help` already include public examples.

Open `site/reference/file/quote/index.html`. The Examples section shows
the call `quote(weight=10, international=True)` and its **expected**
result of 45. Hug builds the site without importing the project or
running the example. Use `hug docs . --examples --no-open` to preview
edits at the local URL. If a companion goes stale the preview keeps
the last good page and a new export stops before writing the site.

The flag covers **all public references in the selected modules**.
Check every example before sharing the output. Use `[tool.hug.docs]`
in `pyproject.toml` to narrow the module list. The added example
sections stay out of the search index. Even without `--examples`,
ordinary docstrings and guides, including any doctest transcripts
you put there, remain part of the documentation and its search index.

## Share one request in OpenAPI

Using `file.py` from the quote example, review the inputs before starting
the local API.

```sh
hug inspect quote --examples
hug serve quote --example International
```

At the printed origin, open `/openapi.json`. Under `POST /quote`, the
request body's `application/json` example contains `weight` of 10 and
`international` set to true. Anyone who can read that schema can see
these inputs. Use synthetic public data. The schema omits the label,
expected price and all other examples. Loading the schema sends no POST
and never calls the function. Starting the server imports the project.

Choose a public unregistered function and one exact example name or ID.
The encoded request must fit in 8 KiB and pass the live JSON input checks.
An input-only case is sufficient. A case expecting an exception is
ineligible. Omitted arguments stay omitted. Stop with Ctrl+C and run
`hug serve quote` to serve the same API without a published example.

## What runs

`hug test TARGET` runs the selected function's doctests and example
assertions. Adding `--interfaces` requires a valid fixture before Hug imports
the target. A fixture that selects any example runs only its declared cases
and adapters. Fixtures with only explicit wire inputs keep the separate
doctest check. Neither mode of `--interfaces` automatically runs other
decorator assertions.

- An explicit `python` object supplies keyword arguments to the function.
  An empty object requests a call with no arguments. To replay a call
  that needs positional-only arguments, select a literal doctest by ID.
  Hug restores the positional arguments in declaration order.
- `cli` supplies individual argument strings to the installed `hug run`
  command. Hug checks the exit code and printed answer.
- `http` supplies a JSON object to the temporary POST route. The test runs
  the HTTP router inside the worker, checks the status, JSON content type
  and response, and never selects a running server or opens a listener.
- `native` sends a draft to the installed Flutter session bridge without a window.
- `browser` supplies controls for a browser form in a fresh headless session.
- Optional top-level `docs` matches one exact line of `hug docs` output.

Use a scalar `expect` value for cases shared across adapters. Numbers such as 45
and 45.0 compare equally. A boolean does not equal a number. For invalid
external input, use `error` with a field and code instead. A matching CLI
diagnostic must exit 2 and a matching HTTP correction must return 400.
Python calls bypass adapter validation, so leave `python` out of error cases.

Every case needs at least one adapter. Omitted adapters and absent doctests
are reported as skipped. A fixture that requires an unavailable adapter
fails configuration.

## Check a JSON record

For a case that selects only `http`, `expect` can also be a JSON object
or array. Save this as `file.py` in an empty directory.

```python
from dataclasses import dataclass


@dataclass
class Parcel:
    weight: int


@dataclass
class Rate:
    cents: int
    express: bool
    _note: str = "internal rate"


@dataclass
class Quote:
    rates: list[Rate]


def quote(parcel: Parcel) -> Quote:
    base = parcel.weight * 125
    return Quote([Rate(base, False), Rate(base + 500, True)])
```

Save these cases as `file.quote.hug.json` beside it.

```json
{
  "version": 1,
  "cases": [
    {
      "http": {"parcel": {"weight": 2}},
      "expect": {"rates": [
        {"express": false, "cents": 250},
        {"express": true, "cents": 750}
      ]}
    },
    {
      "http": {"parcel": {"weight": "heavy"}},
      "error": {"field": "parcel.weight", "code": "invalid_integer"}
    }
  ]
}
```

Run `hug test quote --interfaces`. Both HTTP cases should pass. Rename
`_note` to `note` and run again. The first check fails because the response
now includes another public field. Review that disclosure before changing
the expectation.

The HTTP request body must be an object. Its values can include nested
objects and arrays. The response must match every key at every level.
Object key order is irrelevant. Array order and length matter. Numbers
compare by value, and booleans stay distinct even inside arrays. Duplicate
keys and nonfinite numbers invalidate the fixture before any example runs.
Use dots for nested field paths in error checks.

## Test a field inside a record

Use the full path to identify a control, even if its visible label is
just **Zone**. For example, save this as `file.py`.

```python
from dataclasses import dataclass


@dataclass
class Address:
    zone: int
    _note: str = ""


@dataclass
class Parcel:
    origin: Address
    destination: Address


def calculate_shipping(parcel: Parcel):
    return 4 if parcel.origin.zone == parcel.destination.zone else 8
```

With both UI extras and a prepared browser, save this as
`file.calculate_shipping.hug.json` and run
`hug test calculate_shipping --interfaces`.

```json
{
  "version": 1,
  "cases": [
    {
      "cli": ["--parcel.origin.zone", "1", "--parcel.destination.zone", "2"],
      "http": {"parcel": {"origin": {"zone": 1}, "destination": {"zone": 2}}},
      "native": {"parcel.origin.zone": "1", "parcel.destination.zone": "2"},
      "browser": {"parcel.origin.zone": "1", "parcel.destination.zone": "2"},
      "expect": 8
    },
    {
      "native": {"parcel.origin.zone": "1", "parcel.destination.zone": ""},
      "browser": {"parcel.origin.zone": "1", "parcel.destination.zone": ""},
      "error": {"field": "parcel.destination.zone", "code": "required"}
    }
  ]
}
```

The HTTP body contains nested objects. The forms and flags use public
field paths. Neither form accepts `parcel.origin._note`. The correction
must lead to the destination, even though both addresses have a zone.
Omit an adapter when you don't want to run it.

## Test the native form contract

Install `hug[app]` for the Flutter session bridge. In a disposable
copy of the shipping example, append this case to the `cases` array.

```json
{
  "native": {"weight": "10", "international": true},
  "expect": 45
}
```

Run `hug test calculate_shipping --interfaces`. The native adapter opens
the form through the installed Flutter bridge, prepares its draft from the
returned controls and submits one JSON request. It checks both the typed
binding result and the result text returned to Flutter from that submission.
For a correction, use the exact field name and code. For example,
`"native": {"weight": "bad"}` goes with
`"error": {"field": "weight", "code": "invalid_float"}`.
The error code must match the binding and the bridge must return a message
for that field. This check runs without Dart, a display, a browser or a server.
Use separate Flutter tests for rendering, keyboard actions, focus, accessibility
and clipboard behavior.

Use public field names and text for ordinary inputs and choices. Use
JSON booleans for boolean fields, including a required boolean displayed
as a dropdown. A file picker or repeated input needs a separate test.
Only `native`, `flutter` and `flutter_web` need the installed Flutter bridge.
When requested, Hug checks
the bridge protocol and opens an inert component before importing any
disposable project copy.

## Check the same case across interfaces

Install both extras with `hug[app,browser]` and prepare the Playwright
browser. Replace the shipping fixture in a disposable copy with this file.

```json
{
  "version": 1,
  "docs": "Calculate the cost of shipping a package.",
  "cases": [
    {
      "python": {"weight": 10.0, "international": true},
      "cli": ["10", "--international"],
      "http": {"weight": 10, "international": true},
      "browser": {"weight": "10", "international": true},
      "native": {"weight": "10", "international": true},
      "expect": 45
    },
    {
      "browser": {"weight": ""},
      "native": {"weight": ""},
      "error": {"field": "weight", "code": "required"}
    }
  ]
}
```

The first case checks one independent answer in five processes. The
second checks that both forms require Weight. Each adapter runs only
when listed. The original shipping function has no doctests, so expect
an explicit doctest skip.

## Add a browser keyboard check

Install the [browser extra](installation.md) in the same environment
as the Hug wheel. Make sure Chromium is installed for Playwright.
Back in `examples/shipping`, append this case to the fixture's
`cases` array, with a comma after the preceding case.

```json
{
  "browser": {"weight": "10", "international": true},
  "expect": 45
}
```

Use text for inputs and choices, and JSON booleans for checkboxes. A
required boolean dropdown accepts `true` or `false` and their text forms
`"true"` or `"false"`. For a `Literal` choice, use the exact string,
including `""` for an empty choice. A boolean cannot select a text choice.
Omitted controls retain their rendered defaults. Hug checks accessible names, tabs
through the controls, submits with Enter and checks the result or focused
error summary.

For a required `float` or `int` control, try `"browser": {"weight": ""}`
with `"error": {"field": "weight", "code": "required"}`. Try
`"browser": {"weight": "1,25"}` with
`"error": {"field": "weight", "code": "invalid_float"}` to check that
the comma reaches validation. For nullable inputs choose
null explicitly. Clearing a defaulted number never restores its default.

Chromium is the default. To use another engine, install it locally and set
`HUG_BROWSER` to `firefox` or `webkit` in the environment running the test.
For example, in a POSIX shell run the following commands.

```sh
python -m playwright install firefox webkit
HUG_BROWSER=firefox hug test calculate_shipping --interfaces
HUG_BROWSER=webkit hug test calculate_shipping --interfaces
```

Hug starts and closes the selected browser before loading the project.
If the browser cannot launch, the command exits 2 before running examples.
The adapter disables JavaScript and service workers. Before creating the
page it intercepts every request. Only the fixture GET and POST go to
Hug's in-memory router, including its session cookie and CSRF check.
Unexpected requests are blocked and fail the case. Chromium and WebKit
also use Playwright's offline mode. Firefox rejects navigation before
interception in that mode, so it relies on interception alone. No fixture
needs a live server. Test asset loading and cookie policies separately.

| Exit code | Meaning |
| --- | --- |
| 0 | All requested checks passed |
| 1 | A check failed, including a failed doctest, process error or timeout |
| 2 | Missing or invalid fixture, unsupported selection or unavailable runtime |

## Use disposable resources

Use a trusted, self-contained script and fictional values. Each check
gets a fresh process and a temporary directory with a copy of the selected
script and any adjacent stub. For form and session checks, Hug also
copies the script’s [display settings](presentation.md) if present. All
these checks use the same snapshot. A setting that references an old field can fail the form check
before submission. Other adapters receive no display settings.

Relative files and ordinary module state start fresh. Sibling modules and
project data files are unavailable. Dependencies must
already be installed in the selected environment. A check times out after
ten seconds, or 35 seconds for a browser case.

This isolation is not a sandbox. Code can still use absolute paths,
installed libraries and network services. Keep real credentials, live
databases and consequential operations out of fixtures. CLI arguments may
be visible to other local processes.

## Compare a result once

For a trusted function and disposable inputs, the following checks each
call the selected function once. Start with the first command if you only
need a pass or fail.

```sh
hug test quote --example International --json
hug test quote --example International --json --show-result
```

The first report sets `observed.kind` to `withheld`. Only choose the
second command when the result can be shown in the terminal or captured
by the caller. For a rate of 5.00 and an independent expectation of 45,
the second command exits with status 1 and reports the mismatch.

```json
{"version":1,"passed":false,"observed":{"kind":"returns","value":50.0}}
```

The reported value may be a boolean, null, a finite float, a signed
64-bit integer or text exactly matching the previously reviewed
expectation. Common built-in exceptions appear as `raises` with a class
name. Other values, including unexpected strings and custom exceptions,
remain withheld. Numeric data can still be sensitive. Review what the
function can return before opting in. Hug does not update the example,
store the observation or include exception messages. A refused test exits
with status 2 without a JSON observation.

## Check what happens after a post

From `examples/board`, review the `board.py` and
its state fixture `board.home.hug.json`. The first
command only describes the checks. The second imports the trusted project
and actually submits a post in each disposable copy.

```sh
hug test board.py:home --interfaces --plan --json
hug test board.py:home --interfaces
```

The native adapter needs `hug[app]` and the browser adapter needs Playwright with
a browser installed. To run only the native check, use the revision from
the plan.

```sh
hug test board.py:home --interfaces --case 1 --adapter native --review REVISION --json
```

The version 2 file describes one interaction per case. Give `submit` the
form's placement key, then supply every control in `draft`. Use synthetic
printable strings, including for numeric input, and booleans for checkboxes.
Use an example address such as `ada@example.org`. Keep real contact details,
credentials and paths out of fixtures. The file limit is 64 KiB.

`expect` describes the screen after success. The board keeps the email,
clears and focuses the message, and shows one row with the submitted text.
List every field, the focused field, the table key, all public columns in
order and the exact rows in order. Each expected row needs at least one
cell. Omit the generated timestamp from the row to leave its value free
while still requiring the column.

Hug checks one public, parameterless `@hug.page("/")` with one ordinary
form and one unfiltered table refreshed by that form's success. Surrounding
headings, text, rows and columns are fine. Layout and control checks need
the running app. The plan validates the fixture shape without claiming that
the page matches it.

For version 2 cases with a native adapter, the plan labels reset and focus
as `intent_only` in `native_contract`. The native adapter checks the form
and table identities, public columns and success connection in the Flutter
session. It reads once, submits once
and reads again only on success. It never polls or retries a write. It
compares the second response with the expected rows, projects the draft
using the declared resets and checks the requested focus target. Only a
running Flutter client can verify actual focus and automatic refresh.

The script-free browser exercises the form submit, redirect and fresh page
through the local router. This does not exercise JavaScript updates or a
second browser. Use separate application tests for those interactions,
protected pages and destructive actions.

A version 1 scalar UI fixture cannot operate a file picker. Hug refuses
statically recognized file inputs before importing the project. Test file
selection separately with disposable files. Non-UI fixtures remain available.

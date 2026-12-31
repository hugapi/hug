# Hug 3

Start with an ordinary callable. Inspect what Hug discovers, then register each interface explicitly where you need a narrower public surface. See the [local alpha scope, shipping change and Hug 2 migration](docs/alpha.md). No public release is assumed.

![Hug](artwork/hug-3/banner.png)

**Write useful Python. Decide how to use it later.**

Start even earlier with [a one-line Python script](docs/level-zero.md) in the local Level Zero trial.

Shipping a command or a terminal app? See the [standalone runtime trial](docs/standalone-runtimes.md)
for the smallest local dependency, working console projects and supported interfaces.

## One file, six interfaces

This is a Linux development build. Use matching local wheels in a fresh
CPython 3.12 environment. The terminal needs only the core wheel and curses.
Flutter windows and browser apps need the app wheel. The MCP client example
also needs the optional SDK. The following offline install assumes the
wheelhouse contains those wheels and the SDK dependencies.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[app,mcp]==3.0.0a3"
mkdir shipping
cd shipping
```

Save this as `file.py`. You can [record a public test case](docs/save-example.md)
with `hug example calculate_shipping --ui` after trying it. Use `--tui` for
the keyboard editor or omit the flag for text prompts.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
```

Try these commands one at a time. Close each app or stop its server with
Ctrl+C before moving on. The same file still works as a normal Python module.

```sh
python -c "from file import calculate_shipping; print(calculate_shipping(10))"
hug inspect calculate_shipping
hug run calculate_shipping 10
hug run calculate_shipping 10 --international
hug tui calculate_shipping
hug ui calculate_shipping
hug web calculate_shipping
hug serve calculate_shipping
hug mcp calculate_shipping --preview
```

To take this function offline on Android, follow the [phone setup](docs/application-sharing.md#offline-android-app)
once, then run `hug build file.py --platform android`. The development APK
includes Python, the whole file and an inferred form.

Expect **12.5** for a domestic shipment and **45.0** for an international one.
In the form, enter **10**, select **International** and submit.
Try a nonnumeric weight, correct it and submit again. The [first steps](docs/1.-first-steps.md)
add a delivery speed and show how one edit changes the command and form.

Use `hug mcp calculate_shipping` as the command in a [local MCP client](docs/mcp.md).
It waits for protocol messages on standard input. The preview above lists the
selected tool without importing it. For ordinary HTML from the core wheel,
run `hug web --html calculate_shipping`. For an inert sample use
`hug web --preview calculate_shipping`.

Ask the client to compare domestic and international shipping for a
10 kg parcel. It should call `calculate_shipping` twice with `{"weight":10}`
and `{"weight":10,"international":true}`. Check the structured results
`{"result":12.5}` and `{"result":45.0}`. Omit the weight to see a correction,
then try again in the same session. No model or hosted service is required
for the [SDK walkthrough](docs/mcp.md).

**Check scope before launch.** File and directory targets can expose new
helpers on restart. Preview each interface, choose a single function or
use explicit registrations with `--explicit`. Review trusted imports separately.

See [installation](docs/installation.md) and the [first fifteen minutes](docs/first-minutes.md).
Commands, local JSON HTTP and terminal forms use the base wheel. The matching
Linux app wheel adds desktop and browser forms. MCP needs the SDK.
The development build is under qualification. Keep remote
execution, device deployment and third-party extensions in separate trials.

## Customize the calculator

Save this as `app.py`. Try `hug run app.py add 1 2` and expect `3`.

```python
def add(a: int, b: int) -> int:
    return a + b
```

### Give one function several names

Replace the file with this version. Normal Python calls such as `add(1, 2)` still work.

```python
import hug


@hug.get()
@hug.cli("sum")
@hug.ui("desktop_add")
@hug.web("browser_add")
@hug.tui("terminal_add")
@hug.mcp("total")
def add(a: int, b: int) -> int:
    return a + b
```

Try `hug run app.py sum 1 2` and GET `/add?a=1&b=2`. Omit the names to
use `add` everywhere. The first registration replaces inference for
that interface alone.

### Split the entry points

Replace the same file again. The CLI command and MCP tool can share a
public name with an HTTP handler and choose different results.

```python
import hug


@hug.get("/my_endpoint")
def my_endpoint():
    return "result"


@hug.cli("my_endpoint")
def my_cli_endpoint():
    return f"cli {my_endpoint()}"


@hug.mcp("my_endpoint")
def my_tool():
    return f"tool {my_endpoint()}"
```

GET `/my_endpoint` returns `"result"`, GET `/my_cli_endpoint` returns 404
and `hug run app.py my_endpoint` prints `cli result`. The MCP tool returns
`tool result`. The interactive clients have no eligible functions.

### Share a core

Add `def core(): return "result"` to that file. Change the body of
`my_endpoint` to `return core()` and call `core()` inside both f-strings.
The three registered interfaces keep their results. The desktop, browser
and terminal now offer only `core`. Use `_core` to keep it private.
Direct Python calls skip adapter checks. Keep domain rules in Python and
declare authority on every exposed entry point.

See [migration and selection](docs/six-interfaces.md) for groups, pages,
providers and the exact scope of inference.

## Explore existing Python

Building an API or installing a command? [Try the five-minute inventory walkthrough](docs/first-class.md) for typed HTTP routes, interactive documentation and a nested console command.

Start with the Python already on your computer. After [installing Hug 3](docs/installation.md),
choose a window, a terminal or a browser.

```sh
hug ui stdlib
hug tui stdlib
hug web stdlib
```

Search for **math**, select **sqrt**, enter **144** and choose **Run**.
You should see **12.0**. Try **-1** to see a domain error, then change
it to **81** and run again. Go back and try **statistics.mean** with
`[10, 20, 30]`. The result is **20**. In the terminal, type to filter the list.
Use **Enter** to open or edit and **Esc** to clear a filter or go back.
On a reviewed standard-library form, **r** runs the call immediately.
For installed packages, **Remember for this session** starts checked.
Press Space to approve only once before typing **yes**. See the
[terminal controls](docs/terminal-explorer.md) for shortcuts and approval scope.

Hug lists the modules for the selected interpreter. Browsing reads
declarations. Run imports Python and executes the selected operation.
Only reviewed operations have a Run action. Other entries explain their
limits, including modules unavailable on this platform. See the
[explorer walkthrough](docs/explore-python.md).

For a guided run, start with [the first five minutes](docs/first-minutes.md).
To build a picker, use [the explorer catalog](docs/library-api.md) from
Python or run `hug library statistics`.

## Keep the result

With Pillow installed, try `hug ui PIL.Image.new`. Enter `RGB` for mode
and `[640, 480]` for size. Expand **More options**, enter `blue` for color,
then choose **Open inputs in Objects**.
Review the call, keep the image and resize a copy. Select either result
to continue. **Export Python** gives you the calls in a file you can edit.

Follow [one image through the workspace](docs/objects.md), including
terminal controls, a table example and a fresh Python run. Check the
[proposal verification guide](docs/hope-verification.md) for the
evidence behind the implementation.

## Start with a library

In an empty directory, try `hug inspect statistics.mean` followed by
`hug run statistics.mean '[10,20,30]'`. For a third-party example, use
an environment where you have also installed `idna`. Check the file
and [type evidence](docs/type-intelligence.md) before trusting it.

```sh
hug inspect idna.encode
hug ui idna.encode
hug run idna.encode --trust-library example.org
hug adapt idna.encode --bytes ascii --preview
```

Imports and calls can run code with your account permissions. A local
call grants no permission to serve a library to other callers. See
[explicit selection](docs/commands.md#hug-serve) for HTTP and MCP.

To review conversions in a terminal, try `hug adapt idna.encode --guide`.
Choose **edit**, keep the input defaults, leave JSON names blank and choose
**Bytes as ASCII**. Review the Python and type **save** to create a local file.
Add `--design` to open the new file in Studio after saving.

[Save the wrapper](docs/adapt.md) as ordinary Python, edit its fields in
[Studio](docs/studio-compatibility.md), then [author an example](docs/example-authoring.md)
and [review changes](docs/change-review.md). The [three application walkthroughs](docs/real-applications.md)
cover a spreadsheet tool, a persistent workshop journal and a currency labeler.

## Grow the same application

Try [project discovery](docs/project-discovery.md), [your first HTTP API](docs/http-quickstart.md), [managed Python calls](docs/managed.md), [signature composition](docs/signature-composition.md) and [managed effects](docs/managed-effects.md).

- **Hug Core** reads source, binds inputs and runs commands, HTTP endpoints,
  HTML forms and MCP tools. Use `hug inspect calculate_shipping --types`
  to compare your source with [type stubs](docs/type-stubs.md).
- **Hug App** presents the same functions and pages in the terminal, on
  desktop and in a browser. Try a [persistent journal](docs/reference-apps.md)
  or [start with a blank folder](docs/offline-trial.md).
- **Hug Studio** is optional. With the [matching editor](docs/studio-trial.md)
  installed, use `hug design calculate_shipping` to change a label, review
  the proposed files and reopen the project.
- **[Extensions](docs/extensions.md)** add decorators, types and task workers.
  Explore [portable persistence](docs/portable-persistence.md)
  and [synchronization](docs/linked-journal.md) when you need them.

Follow [one signature change](docs/signature-evolution.md) from a greeting
to a choice of styles across interfaces.

Run `hug review` to see static evidence before changing your project. Use
`hug build calculate_shipping` and `hug install calculate_shipping.hug --inspect`
to [share a readable bundle](docs/application-sharing.md). It includes the
defining file. Check its entire contents before sharing or running it.

Live apps import trusted Python. Each submission may have effects. A
generated interface gives no assurance that an operation is safe or that
its caller has permission. Keep trial data fictional.

## Moving from Hug 2

Hug 3 is a new implementation. The published Hug 2 package does not include
these commands. Keep your old environment intact. Start with a copy of a
standalone function and test its behavior before moving application-specific
routes, validation, providers and access checks. See the
[command reference](docs/commands.md) and [troubleshooting](docs/troubleshooting.md).
Run `hug docs --manual` to browse the bundled guides locally. To save a
searchable copy without starting a server, run `hug docs --manual --build manual`
and open `manual/index.html`.

## Start with code you already have

In an empty directory, try `hug ui calendar` or `hug web calendar`.
Find `isleap`, review where the module came from and choose an integer
for `year`. Loading the module can run Python, so check the origin before
you approve the import. Submit 2024, then 2025. Expect True, then False.
Use `hug library calendar.isleap` to read its declaration without importing it.
Use `--source-only` for the original version 1 file catalog. See [using an existing library](docs/library-api.md).

## Keep an example with the function

Follow [the shipping regression walkthrough](docs/shipping-journey.md) to verify a deliberate change.
The [shipping examples](https://github.com/hugapi/hug/tree/codex/hug-3/examples/quotes)
record four cases, including a rejected negative weight. From that directory,
run `hug inspect quote_shipping --examples` to read them. Open
`hug ui quote_shipping` and load **International**. Check the inputs
before submitting. The expected price stays independent of the actual
result, so changing the rate can fail a test.

```sh
hug test quote_shipping --example International
hug test quote_shipping --interfaces --plan
```

The first command runs one trusted assertion. The second previews which
cases would run through each interface. Review the [fixture](docs/fixtures.md)
before running the suite without `--plan`.

## Try the calculator over HTTP

Return to the original directory and run `hug serve calculate_shipping`. Copy the printed loopback URL into a
second terminal, replacing the example port.

```sh
url=http://127.0.0.1:54321
curl "$url/openapi.json"
curl "$url/calculate-shipping" --json '{"weight":10,"international":true}'
```

Only the selected function gets a POST endpoint. Any process on this
machine can call it. Stop the server before editing.

Replace the function with [the express version](https://github.com/hugapi/hug/blob/codex/hug-3/examples/express/file.py).
Restart the server to see the new enum in OpenAPI. Try adding
`"speed":"express"` to the request. Expect `53.0`. The same edit adds a
dropdown in `hug ui` and a flag in `hug run calculate_shipping --help`.
That help command imports the module and runs its top-level code without
calling the function. Use `hug inspect calculate_shipping` to read the
signature without importing the file.

[Architecture](https://github.com/hugapi/hug/blob/codex/hug-3/ARCHITECTURE.md) · [Roadmap](https://github.com/hugapi/hug/blob/codex/hug-3/ROADMAP.md) ·
[Evidence and gaps](https://github.com/hugapi/hug/blob/codex/hug-3/IMPLEMENTATION_STATUS.md) · [Measurements](https://github.com/hugapi/hug/blob/codex/hug-3/BENCHMARKS.md)

## Check a file offline

For [human-first authoring](docs/authoring.md), try `hug agents instructions`
and `hug check . --readability`. Both work offline without a model.

```sh
hug list
hug inspect file.py --json
hug check file.py
hug check --strict --json file.py
```

These commands run without a Python interpreter. Check reports syntax
errors, duplicate definitions and export problems. It also recognizes
direct Hug route and form declarations in source, even though authored
apps are still in development. It cannot verify live permissions or imports.
Strict mode fails on unresolved findings as well as errors. After renaming
a parameter, add `--examples` to check saved example inputs too.

## Decide what a result exposes

```python
from dataclasses import dataclass


@dataclass
class Employee:
    name: str
    _payroll_id: int


def directory() -> list[Employee]:
    return [Employee("Ada", 42)]
```

Try `hug run directory`. Expect `[{"name":"Ada"}]`. Private names stay out
of generated results, including nested dictionary keys. Declaring a base
dataclass also keeps additional subclass fields out. Public names such
as `salary` on the declared class **are included**. Choose the return
shape carefully. Filtering fields does not decide who can see a record.

## Put a test in the docstring

Add these lines after a blank line inside the original shipping docstring.

```pycon
>>> calculate_shipping(10)
12.5
>>> calculate_shipping(10, international=True)
45.0
```

Run `hug test calculate_shipping` on trusted files. It imports the module
and executes only examples in the selected function's docstring. Exit codes
are 0 for passing examples, 1 for failures and 2 for no runnable examples.

## Share a script with requirements

Install the development checkout with `python -m pip install '.[scripts]'`
to enable checks against installed versions. Ordinary functions need
no extra. A file can declare its own requirements at the top.

```python
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

from PIL import ImageColor


def red_channel(color: str) -> int:
    """Return the red component of a named color."""
    return ImageColor.getrgb(color)[0]
```

`hug inspect red_channel` works without Pillow. `hug run red_channel red`
checks the selected environment before importing the file. In an environment
with Pillow the answer is 255. Hug never installs script dependencies.
Set `HUG_PYTHON` to a prepared Python executable containing the matching
Hug wheel. Direct URLs and dependency extras are unsupported. Hug reports
an unclosed script block as an error to avoid launching with missing requirements.

## Bind more than one interface

In [examples/timer](https://github.com/hugapi/hug/blob/codex/hug-3/examples/timer/timer.py) one function has three explicit
registrations. From that directory try the following.

```sh
hug inspect --runtime timer.py
hug run timer.py seconds 2 --extra 5
hug dev timer.py
```

Open `/timer` at the printed address or request `/seconds?minutes=2&extra=5`.
Both return 125. The dev server only serves declared web routes. Imported
functions can also be bound with `hug.cli()(function)`. A change to
`@hug.cli(defaults={"extra": 5})` affects only the command. For a declared
dataclass result, `@hug.get("/directory", include=["name"])` narrows its
public fields. An empty selection exposes no fields.

## Review the next edit

```sh
hug inspect calculate_shipping --json > before.json
# Edit the function, then review the change without importing the file.
hug inspect calculate_shipping --against before.json
hug inspect calculate_shipping --json > after.json
hug diff --strict before.json after.json
```

Strict mode exits 1 for new exposure or uncertainty in the compared source
facts. It cannot establish access rules, nested output changes or business effects.

## Preview a project

```sh
hug docs . --explain
hug docs . --no-open
# Stop the preview with Ctrl+C before exporting.
hug docs . --build site
```

Open the printed address. Edit a guide and refresh the page. A bad edit
keeps the previous page visible with a warning. Open the exported
`site/index.html` from disk to browse the same guides and search the
reference. Choose a new output directory each time. The Python equivalent
is `hug.docs.build(".", output="site")`.

From a Hug checkout, run `python -IB tools/check_docs.py site` to verify
the export's internal links, heading targets, navigation, assets and search
index offline. It skips external links.

`hug dev timer.py` watches that file and the local modules it imports at
the top level. On an error it stops serving the old application until a
successful edit. See [reload limits](docs/troubleshooting.md#the-app-stopped-responding-after-a-save).
In-flight work gets two seconds to finish before
the supervisor stops the old worker. Check the outcome of interrupted writes.

## Build a message board

With a development wheel installed, try the [board](https://github.com/hugapi/hug/blob/codex/hug-3/examples/board/board.py)
from a fresh directory.

```sh
hug dev board.py
```

Visit the printed address in two browsers. Submit a fictional email and a
message. The submitting form keeps the email, clears the message and
focuses it for the next post. With JavaScript enabled the second browser
checks for new messages every 30 seconds. Without it use Refresh.
Stop the server with Ctrl+C and run `hug run recent_posts` to see the same
messages in the terminal.

This is an unauthenticated local example. Anyone who can reach the server
can read and post. It stores the email in plaintext in `board.sqlite3`
in the working directory. Public rows show only the timestamp and message.
Use disposable data.

## Try more examples

Use these directories in a development checkout with the wheel installed.

| Example | Command from the example directory | Extra packages |
| --- | --- | --- |
| [Spreadsheet paste](https://github.com/hugapi/hug/tree/codex/hug-3/examples/csv_tool) | `hug web spreadsheet_to_csv` | None |
| [PNG thumbnails](https://github.com/hugapi/hug/tree/codex/hug-3/examples/image_tool) | `hug web upload_thumbnail` | packaging and Pillow |
| [Low Tide journal](https://github.com/hugapi/hug/tree/codex/hug-3/examples/blog) | `hug dev blog.py` | Jinja2 |

For all three, install from the repository root with
`python -m pip install '.[scripts,templates]' Pillow`. Templates use
HTML escaping and require defined values. Keep templates trusted. Mount
only a dedicated public asset directory with `hug.assets`. A template or
stylesheet edit is visible on the next request.

## Review who can act

In the [expense tracker](https://github.com/hugapi/hug/tree/codex/hug-3/examples/expenses),
run `EXPENSES_ACTOR=alex hug run expenses.py submit Books 50000` from a
Bash shell. Switch to `EXPENSES_ACTOR=max hug run expenses.py recent`.
Change the amount by one cent and compare the available actions. One
Python rule controls both the list and approval under a SQLite write lock.
The account selector is a local demonstration. Anyone controlling the
environment can switch accounts.

The [issue tracker](https://github.com/hugapi/hug/tree/codex/hug-3/examples/issues)
uses two disposable tokens and per-account issue lists. Follow its setup
instructions before starting `hug dev issues.py`. The server forgets the
issues on reload. Look for these two lines to find the source of identity.

```python
@hug.get("/issues", provide={"_actor": _current_user})
def list_issues(*, _actor: str) -> list[_Issue]:
```

The underscore keeps the argument out of client input. The provider checks
the credential. The handler still decides which issues the user can read.

## Check trusted registrations

`hug check app.py` reads the file without importing it. Use
`hug check --stdin app.py --json` to inspect an unsaved buffer.

`hug check --runtime app.py` imports trusted code in the selected Python
environment. It checks registered plans, provider signatures and generated
command options without dispatching requests. Use `--json` for structured
findings and `--strict` to fail on an empty registry. Static checks and
runtime checks answer different questions. Run both when reviewing an app.
Application imports and annotations can run arbitrary Python. A successful
check leaves permissions and dynamic page content unverified.

For the [disposable shipping checks](docs/fixtures.md),
review `hug test calculate_shipping --interfaces --plan` in `examples/shipping`.
Run without `--plan` for seven adapters with Python curses, `hug[app,mcp]`
and a local loopback listener.
To [see where time goes](docs/profile.md),
run `hug profile timer.py` in `examples/timer` and open the timer route.

A [string-valued Enum](docs/enums.md)
gives the same choices to the CLI, dropdown and HTTP endpoint.
[Adjust the shipping form](docs/presentation.md)
with a sibling `file.hug.toml` to change a caption, field order or hint.

See [local date and time inputs](docs/temporal.md)
for a pickup scheduler. To review changes to public record fields,
[compare saved registrations](docs/runtime-diff.md)
with `hug diff --strict before.json after.json`.

[Group inputs with dataclasses](docs/records.md) to use the same nested
shipping address in Python, the browser, CLI and JSON API. The
[nullable input guide](docs/nullable.md) explains how to distinguish
omission, zero, false and an explicit null.

For a registered app, try the [isolated HTTPS exercise](docs/proxy.md)
with a native Unix worker and a local reverse proxy. This branch is
still experimental.

## hug 3.0 artwork

[Transparent koala logo](artwork/hug-3/logo.png) ·
[App icon](artwork/hug-3/icon.png) ·
[Banner with “embrace simplicity.”](artwork/hug-3/banner.png)

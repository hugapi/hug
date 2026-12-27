# hug 3.0

![hug — embrace simplicity.](artwork/hug-3/banner.png)

Turn ordinary Python functions into commands, native apps, web forms and APIs.

Early development branch. Build from this checkout using the
[contributor instructions](https://github.com/hugapi/hug/blob/codex/hug-3/CONTRIBUTING.md). Published hug 2 packages
do not include these commands.

Run `hug docs --manual` to browse the installed guides offline.
Start with [five minutes from a blank folder](docs/offline-trial.md) for a working form, a rule and a persistent practice journal.

Save this as `file.py` in an empty directory.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
```

Run these in that directory after [installing the development wheel](docs/installation.md)
with `hug[app]` for Flutter desktop and browser applications.

```sh
hug inspect calculate_shipping
hug run calculate_shipping 10 --international
hug ui calculate_shipping
```

The command prints `45.0`. The form opens in a native window. Enter 10,
submit, then check International and submit again. Expect 12.5 and 45.0.
Close the window to exit.

For a browser, use `hug web calculate_shipping`. For semantic HTML with the base wheel,
use `hug web --html calculate_shipping`. Use `--no-open` to print a local URL without
opening a tab. Stop the web server with Ctrl+C.

Install `hug[app,studio]` with the matching [hug studio](docs/designer.md)
wheel to edit the same project with `hug design calculate_shipping`.
It also opens natively. Use `hug design --web calculate_shipping` for the
browser editor with `hug[studio]`.

For a complete application try the
[message board](https://github.com/hugapi/hug/tree/codex/hug-3/examples/board).
In its directory run `hug web board.py` or `hug ui board.py`.
Both use the same SQLite file. The [library](https://github.com/hugapi/hug/tree/codex/hug-3/examples/library)
shows how to bind an edit to one record and check permission again on save.

Try `hug web --preview calculate_shipping` to explore the form with sample
values and submission disabled. Preview, static inspection and `hug docs
calculate_shipping` read source without importing it. Live forms, run and
serve load real project code. Use trusted files
and non-sensitive test data. The current form is for local development.
Each submission invokes the function. Do not use it for consequential writes.

[Command reference](docs/commands.md) · [Troubleshooting](docs/troubleshooting.md)

## Start with code you already have

In an empty directory, try `hug ui calendar` or `hug web calendar`.
Find `isleap`, review where the module came from and choose an integer
for `year`. Loading the module can run Python, so check the origin before
you approve the import. Submit 2024, then 2025. Expect True, then False.
Use `hug library calendar.isleap` for a source-only look at the same
function. See [using an existing library](docs/library-api.md).

## Keep an example with the function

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

[Architecture](https://github.com/hugapi/hug/blob/codex/hug-3/ARCHITECTURE.md) · [Roadmap](https://github.com/hugapi/hug/blob/codex/hug-3/ROADMAP.md) ·
[Evidence and gaps](https://github.com/hugapi/hug/blob/codex/hug-3/IMPLEMENTATION_STATUS.md) · [Measurements](https://github.com/hugapi/hug/blob/codex/hug-3/BENCHMARKS.md)

## Check a file offline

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
run `hug test calculate_shipping --interfaces` in `examples/shipping`.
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

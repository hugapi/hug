# Hug command reference

Use [one file across six interfaces](six-interfaces.md). For `run`, `serve`,
`ui`, `web`, `tui` and `mcp`, `FILE.py --preview` reviews the selection
without importing. `FILE.py --explicit` requires registrations. Without it,
new public helpers can join each unregistered interface.

Use this page with the Hug 3 development wheel. If you want to make your
first form, start with [a single function](1.-first-steps.md). If a command
failed, see [troubleshooting](troubleshooting.md). See [browser launch](browser-launch.md)
for automatic opening and manual fallback.

| Goal | Commands | Runs project code? |
| --- | --- | --- |
| Find and describe functions | `hug list`, `hug inspect`, `hug check` | Only with `--runtime` on inspect or check |
| [Inspect installed extensions](extensions.md) | `hug extensions`, `hug extensions inspect DIST`, `hug extensions check` | No |
| Review an interface change | `hug diff`, `hug inspect TARGET --against FILE` | No |
| Read or build documentation | `hug docs` | No |
| Review selected test adapters | `hug test TARGET --interfaces --plan` | No |
| Execute a function or its tests | `hug run`, `hug test` | Yes |
| Preview with sample data | `hug web --preview TARGET` | No |
| Try a desktop form, browser form or JSON endpoint | `hug ui`, `hug web`, `hug serve` | Yes |
| Serve a registered application | `hug dev`, `hug profile`, `hug start` | Yes |

## hug tui

Try `hug tui stdlib` in an interactive terminal. Press F to filter,
Enter to open a module and R to review a call. Use `hug tui calculate_shipping`
to open a trusted local function. See [terminal controls](terminal.md).

## hug example

Use `hug example file.py:calculate_shipping --tui` for the keyboard
[example editor](example-authoring.md). Use `hug example file.py:calculate_shipping` to
[save a reviewed example](save-example.md). Enter public scalar values,
choose whether to run trusted code, approve the expectation and review
the proposed edit. Saving writes a companion JSON file.

## hug mcp

Use `hug mcp statistics.mean --preview` before configuring an MCP client.
Launch `hug mcp statistics.mean --expose-library` for one `mean` tool with
a `data` field containing a JSON array. An installed package needs a separate
trust decision, for example `hug mcp idna.encode --expose-library --trust-library`.
This authorizes repeated calls by that client. Inspect the import origin first.
See [incomplete library results](#incomplete-library-results) before enabling retries.

Use the same overload number in preview and in the client configuration.
For example, `hug mcp itertools.repeat --overload 2 --preview` shows the
finite form with both `object` and `times`. Check the numbering on your
interpreter with `hug inspect itertools.repeat`. A client cannot switch
overloads in a request.

A selected method creates a fresh receiver on each request. For example,
`hug serve datetime.date.isoformat --preview` shows `new_year`, `new_month`
and `new_day`. With `--expose-library` in place of `--preview`, POST
`{"new_year":2024,"new_month":2,"new_day":29}` to `/isoformat`.
Only this method is available. There is no persistent object handle.
MCP uses the same three fields for this tool.

Run `hug mcp calculate_shipping --preview` before connecting a client.
With the MCP extra installed, `hug mcp calculate_shipping` serves just
that tool on local standard input and output. See [client setup](mcp.md).

## hug review

Use `hug review` in a project or `hug review calculate_shipping` for one
function. Save `hug inspect calculate_shipping --json > before.json` before
editing. Then run `hug review calculate_shipping --against before.json`.
Compare the implementation with [type stubs](type-stubs.md) using
`hug inspect calculate_shipping --types`. Runtime access still needs review.

## hug adapt

Use `hug adapt statistics.mean --preview` to review an editable Python
wrapper. Save with `hug adapt statistics.mean --output averages.py`.
Choose a new filename and review the original library before executing it.
The wrapper imports that library when you run the application.

## hug agents

Read the installed guide with `hug agents instructions`. Use `hug agents check`
to compare local guidance with the installed version. See [authoring](authoring.md).

## hug init

Preview a starter project and its guidance with `hug init myapp --agents --diff`.
Review the changes before repeating the command without `--diff`.

## hug extensions

Run `hug extensions check` to validate installed manifests without importing
providers. Review [extension permissions](extensions.md) before enabling code.

## hug build

Use `hug build calculate_shipping` to package the defining file.
Review every included file before sharing. See [Linux bundles](application-sharing.md).
For [websites](static-sites.md), choose `--static` or `--hybrid`. Use
`--platform web` for a [bespoke application](unique-apps.md).

## hug install

Read a bundle using `hug install calculate_shipping.hug --inspect`.
Run `hug install calculate_shipping.hug` to extract it into a new directory.
Installation leaves execution and dependency setup to the recipient.

## hug execution

For experimental private execution, type `hug execution`. The client
can render a trusted function without importing the project. Try this
in a private directory you own (mode 700) with the shipping example below.
In one terminal run `hug serve calculate_shipping --socket quote.sock`.
In a second terminal in that directory, run one command at a time.

```bash
hug run calculate_shipping 10 --on quote.sock
hug ui calculate_shipping --on quote.sock
hug web calculate_shipping --on quote.sock
hug inspect calculate_shipping --on quote.sock
hug deploy calculate_shipping --aws --build shipping.zip
```

Only the last command packages code. It builds a new ZIP offline and
lists its contents. Review the whole source file and every dependency.
No website is published. The socket trusts your OS user. The destination
can receive your inputs. A lost reply can follow a successful write.
Check the outcome before trying again. Stop the worker with Ctrl+C.

Use `hug run --local NAME` for local parameters named `on`, `aws` or
`remote_only`. For overlapping remote options use
`hug run --on worker.sock NAME -- --profile Alice`.

## hug deploy

Use `hug deploy --help` for AWS options. With explicit account settings
a plan reads provider state. Applying changes requires its review digest.
Remote inspection sends a real request and can incur costs. Ordinary
`hug inspect NAME` stays offline.

## hug status

Use `hug status --help` to see the required AWS identity options.
Status reads the selected managed Lambda and its published versions.

## hug rollback

Use `hug rollback --help` to plan moving the live alias to its previous
version. Review the plan before supplying its approval digest. This
does not undo application writes.

## hug undeploy

Use `hug undeploy --help` to plan deleting a managed Lambda including
every version. Applying that plan is irreversible. The execution role
and application data remain.

## Help and version

```sh
hug --help
hug --version
hug --protocol
```

`hug`, `hug help` and `hug -h` also show the command list. Use `hug -V`
for the native version. Use `hug --protocol` to check the exact
[editor handoff](designer.md#if-the-installed-versions-disagree) tag. A command's own help can import code. For example,
`hug run calculate_shipping --help` reads the live function signature.

## Choose a target

Save this as `file.py` in a new directory. Run the examples from that
directory. Use trusted code for commands that import a module.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package.

    >>> calculate_shipping(10)
    12.5
    """
    return weight * (4.50 if international else 1.25)
```

A bare name searches the current tree. Use `file.py:calculate_shipping`
for one file. Commands such as `hug inspect file.calculate_shipping` accept
a local module name. In `hug ui` and `hug web`, a dotted name opens the
[library browser](#hug-library) unless you request a preview. Discovery
skips private names and respects explicit exports. Only `run` and
`inspect` allow a private helper through the explicit file-and-name form.

## hug list

`hug list [--json] [FILE.py | .]` lists public functions and classes
defined directly in the selected file or the current tree. Classes appear
as source references only. Hug will never construct one as a command.
The JSON report lists `classes` separately from `functions`. A class
entry gives its file, line and name. Both groups respect `__all__`.

```sh
hug list
hug list file.py --json
```

## hug library

Look up an existing Python module or one public member without importing
the library. Start from an empty directory to try the standard library.

```sh
hug library calendar
hug library calendar.isleap --only --json
hug library colorsys.rgb_to_hsv --json
```

Use `--only` to inspect one qualified function without listing siblings.
For installed and standard modules the default catalog uses the same
`symbols` and `parameters` as the explorer, with no launch permission.
Use `--source-only` for the original version 1 `callables` file catalog,
including when running a script that expects that format. Local sources
and explicit roots continue to use the file catalog. For a deliberately trusted
live signature check, use `hug library math.sqrt --inspect --trust-library`.
This imports code and reports argument names and declared scalar types.
If the selected interpreter embeds `math`, add `--builtin`. On those builds
you can then use `hug web math.sqrt --builtin --trust-library --type x=float`.
The built-in path supports public `math` functions with inspectable scalar inputs.
To check whether CPython embeds `math`, run `hug library --builtins --trust-interpreter`
after reviewing the selected interpreter. This prints names without inspecting members.

Use `--root DIRECTORY` to choose the directory containing the module or
package. The default search includes the project and the selected Python
environment. This skips import hooks. A missing declaration, an unsupported
export or a compiled function without stubs can limit what you see.

Use `hug ui calendar` or `hug web calendar` to browse. Dotted names such as
`hug web calendar.isleap` open the library browser before import, even when
the project has its own `calendar.py`. If both copies define the function,
choose a directory with `--library-root DIRECTORY`. For example,
`hug web calendar.isleap --library-root .` reviews the project copy.
Keep that root when launching a form from the command line. For a picker
in your own application, use [the Python catalog](library-api.md).

Bare function names still select local code. For a trusted project file,
`hug web file.py:calculate_shipping` or `hug ui file.py:calculate_shipping`
opens the function directly. Use `hug web --preview file.calculate_shipping`
for a source-only preview of the local function.

For a library you trust, `hug web calendar.isleap --trust-library --type year=int`
imports the module, verifies the callable and opens just that form. Enter
`2024` and submit to get `true`. Use `hug ui` for the desktop equivalent.
Imports can run code. Confirm each missing type with `--type NAME=TYPE`
using `int`, `float`, `str` or `bool`. Suggestions explain the evidence
behind a possible type. The live signature can still reject your choice.

## hug inspect

For supported local record results, look for **Public record fields before
interface selection**. These names can reach a caller by default. A table
or registered operation can select fewer fields. See the
[board exposure check](runtime-diff.md#catch-a-public-field-before-running-the-board).

`hug inspect TARGET [--json]` explains inferred inputs and controls.
With a directory marker `.` or filename it lists functions. For a single
function you can also use `--against BASELINE.json [--strict]`.

```sh
hug inspect calculate_shipping
hug inspect file.py:calculate_shipping --json > before.json
hug inspect calculate_shipping --against before.json --strict
```

Try `hug inspect file.py --layout` before running an unfamiliar module.
It explains the proposed layout, lists visible groups in display order
and tells you why a public function was excluded. Add `--json` for a
machine-readable report. Compare the result before and after the
[shipping layout edit](#browse-a-project). Remove just that preference
to return to the inherited layout.

The report reads one file and its applicable `hug.layout.toml` settings.
Direct registrations take precedence, even on private functions.
A possible reader or correction is a question for review. The input
names alone cannot establish behavior, access or a refresh relationship.
Dynamic registrations still need a live check. The report never imports,
calls, saves or publishes anything.

For final registrations use
`hug inspect --runtime FILE.py [FUNCTION] [--json | --openapi]`.
The text view groups registrations by function. Each registration shows
its own defaults, any CLI overrides and declared public result fields.
Stream results describe one item. Use `--json` for a comparison snapshot
or `--openapi` for the registered HTTP operations.
This imports the trusted app and can evaluate annotations. It does not
call the registered handlers. See the registered timer example below.

## hug check

`hug check [--strict] [--json] [--stdin | --runtime | --examples] FILE.py` checks one
file. Source checks cover syntax, exports and recognizable declarations.
`--stdin` reads a UTF-8 buffer up to 16 MiB and treats the filename as a
label. `--runtime` loads saved code and checks its live bindings. Choose one
input mode. Errors exit 1. With `--strict`, unresolved findings also exit 1.
A saved file that uses an interface its project does not list gets
`HUG-NEED-001`. See [what to list](shared-core.md#say-what-you-ship).
Use `--examples` on a saved file to check its public functions' companion
examples after a signature edit. This reads example data without importing
the application or testing its answers.

```sh
hug check file.py
hug check --strict --json file.py
hug check --examples file.py
```

For editors, see [unsaved buffers and the optional language server](editor.md).
The standard wheel omits the experimental `hug lsp` command.

## hug diff

`hug diff [--strict] [--json] BEFORE.json AFTER.json` compares two saved
snapshots offline. Save a second snapshot after a change. Use the same
function for source comparisons or the same registration selection for
two runtime exports.

```sh
hug inspect file.calculate_shipping --json > after.json
hug diff --strict --json before.json after.json
```

Strict review exits 1 for expanded exposure or incomplete comparisons.
Inspect all changes even on success. See [runtime review rules](runtime-diff.md).

## hug run

For an installable application such as `inventory users list`, see [named commands and CliRunner](named-commands.md).

For a public library selection, first check `hug inspect statistics.mean`.
Try `hug run statistics.mean '[10,20,30]'` for the average. Hug checks local
modules first. Library arguments accept positional values and named options
such as `--digits 2`. Use JSON for collections, `--overload 2` for the second
listed signature, and `--json` for a bounded result with a truncation flag.

For an installed package, check the origin with `hug inspect idna.encode`
before running `hug run idna.encode --trust-library example.org`.
Imports and calls can execute code with your account's permissions.
The trust decision applies to one command. The process limits do not
isolate effects on files or services. Use a reviewed wrapper when a
function needs Python objects, private inputs or access rules.

`hug run TARGET [ARG ...]` executes the function. Pass `-h` or `--help`
alone after the target to see its arguments. Help imports the module and
runs top-level code without calling the function. Use `hug inspect TARGET`
to read the source without importing it. Mixing help with arguments is a
usage error. The last two calls print 12.5 and 45.0.

```sh
hug run calculate_shipping --help
hug run calculate_shipping 10
hug run calculate_shipping 10 --international
```

Use `--no-international` to pass false explicitly. Multiword option names
use hyphens. For options that take a value, `--speed express` and
`--speed=express` mean the same thing. Only the first equals sign
separates the name from the value. Boolean switches and explicit null
flags take no value. Help shows defaults drawn from public choices while
keeping arbitrary string defaults hidden. See [nullable inputs](nullable.md), [string lists](string-lists.md),
[enums](enums.md) and [dates and times](temporal.md) for more examples.

If a named value starts with `--` or equals `-h`, attach it with `=`.
For example, `--title=--dry-run` sets the title to the text `--dry-run`.
Writing `--title --dry-run` leaves the title missing, so Hug stops before
calling the function. To pass a positional value that looks like a flag,
put `--` before it. For negative numbers, `--offset -2` works as usual.

For `email: Annotated[str, hug.Email()]`, help shows an example address.
For `text: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=6)]`, help
explains that the text must contain more than whitespace. The row count
only affects the form. Quote text with spaces to pass one argument.

### Format a command result

By default Hug prints a string as text and a structured result as JSON.
Use `@hug.cli(output="json")` for JSON even when returning a string.
For a human-readable receipt, pass a formatter. Save this as `rates.py`.

```python
import hug


def receipt(total: float) -> str:
    return f"Shipping costs ${total:.2f}"


@hug.cli(output=receipt)
def shipping(weight: float) -> float:
    return weight * 1.25
```

Run `hug run rates.py shipping 10` to print `Shipping costs $12.50`.
Calling `shipping(10)` from Python still returns the number `12.5`.
A formatter takes one positional argument and returns text. It can be
asynchronous. It receives the public result, so a returned dataclass
becomes a dictionary without private fields. Hug adds a final newline.

Keep formatting free of side effects. If formatting fails, the command
exits 1 and the action may already have committed a write. Check the
outcome before trying again. Help and [runtime comparison](runtime-diff.md)
never call the formatter.

## hug test

`hug test TARGET` runs the selected function's doctests and asserted
`@hug.example` cases. This example has one doctest. A failed assertion
exits 1. No runnable examples exits 2.

```sh
hug test calculate_shipping
```

Use `hug inspect TARGET --examples` to review static cases. Run
`hug test TARGET --example NAME_OR_ID` on a trusted, unregistered function
to [check a single assertion](fixtures.md#run-one-assertion-on-the-trusted-module),
including an assertion from a companion file.

`hug test TARGET --interfaces` uses a separate interface fixture.
For this example the filename is `file.calculate_shipping.hug.json`.
Add `--plan` to review the selected checks as JSON without importing
the application. An explicit `--plan --json` gives the same report.
Follow [the interface fixture guide](fixtures.md) to supply cases.
Request `native` for the offscreen desktop form or `browser` for Playwright.
Include both in a case to check the same answer on both forms. Only
run trusted tests. A disposable copy does not isolate external effects.

## hug ui

Run `hug ui calculate_shipping` to open a native window. This requires
`hug[app]`. For an interactive selection, try `hug ui file.py` or
`hug ui .`. A script should supply one unambiguous function.

## hug web

Run `hug web calculate_shipping` to open a local browser form with
`hug[app]`. Use `hug web --html calculate_shipping` for a semantic HTML form. To choose your own browser, run
`hug web --no-open calculate_shipping` and visit the printed address.
Enter 10, check International and submit to get 45.0. Stop the server
with Ctrl+C before trying the next command.

Use `hug inspect TARGET --presentation [--json]` to see the source of
each label, hint, button and field order. For an interactive preview
without imports or submission, run `hug web --preview [--no-open] TARGET`.
Refresh the preview to pick up source and [presentation](presentation.md) edits.

### Open a page application

In the board example directory, run `hug ui board.py` for a desktop
window or `hug web board.py` for a browser.

The web command serves the file's registered pages and explicit asset
mounts on loopback. It skips standalone forms, commands and HTTP APIs.
If a link leads to a standalone `@hug.ui("/quote")` form, that address
will return 404 in this mode. Use `hug dev app.py` for the full set of
web routes, or put `hug.form(calculate_shipping)` in a
[`@hug.page` function](shipping-site.md#add-a-packing-guide).
Use `--no-open` to print the address without launching a browser.
Existing page providers still apply. Stop with Ctrl+C.

By default, the browser starts at `/`. If `desk.py` declares
`@hug.page("/review")`, run `hug web --page /review desk.py` to start
there, even if the app has no root page. To print the URL without opening
it, use `hug web --no-open --page /review desk.py`.

`--page` must match a declared fixed page route exactly. It changes the
starting address only. Other registered pages remain reachable under
their existing access rules. It does not enable API routes or development
reload. A browser start page cannot be combined with `--sign-in` or
`--preview`.

Add this function to the shipping example in `file.py`. Run `hug ui file.py`
or `hug web file.py` to open both tools. If this is the only module in the
directory, `hug ui .` or `hug web .` works too.

```python
def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
```

Calculate shipping for 10, then add 12 and 8. Both answers stay visible
when the forms fit. Narrow windows stack the forms. The enhanced browser
keeps independent drafts during submission. With scripting disabled a
full navigation replaces the previous screen.

To put Sum first, save this optional `hug.layout.toml` beside `file.py`.

```toml
[project]
layout = "grid"
order = ["file.py:sum"]
```

Other tools follow in source order. Remove these preferences to restore
automatic layout. An authored page takes precedence over generated forms.
Use `hug web --no-open file.py` to print the application URL.
Even a file with `__all__ = []` can register pages. If you trust the
file and it registers `@hug.page("/")`, use `hug web file.py` to open
the application. To choose a single function in either renderer use
`file.py:calculate_shipping`. A source preview never starts the registered
application.

### Browse a project

With multiple files or nested modules, `hug ui .` and `hug web .` open
a source browser. Open the directory **above** a package. Browse into
a module, search the current level and review its source details.
Choose **Search project** to look through nested directories. Try a
parameter name such as `weight`. Results lead back to the selected module
for review. The same [source search](library-api.md) is available with
`hug library --search weight`.

In a module with `@hug.get` and `@hug.post` functions, select **POST** to
see the functions registered for that method. Enter part of a name to narrow
the list. In a browser, press **Search** to apply the filter. A function
registered on multiple interfaces appears in each matching group. **All**
restores the list. **Search project** always checks every interface.
The filter reads direct Python declarations only. Opening an authored
application still runs its original access checks.

The source list includes declarations that the layout can omit. Check the
ordered groups and tools before opening a module. If you see a public alias
such as `delivery = calculate_rate`, opening the module may show only
`calculate_rate`. Native builds with the separate **Open delivery** button
let you open just that reviewed alias. This still imports its module.

The launch review explains the initial layout. One visible tool gets a
single form. Two to four compact forms share a responsive grid. A long
summary or a tall form can switch those tools to a stack. Five or more
get a searchable sidebar. An explicit setting can override the automatic
choice for multiple forms. Changing window size reflows the grid without
resubmitting a form.

Only trust a module if you trust its imports, including package initializers.
Opening it runs Python. Keep the original window or tab open while
using another module to preserve your drafts.

For example, start in an empty project directory, create a `tools`
directory and copy the two-function `file.py` above to `tools/shipping.py`.
Save this in `hug.layout.toml` at the project root and open
`hug web tools/shipping.py` from there to skip browsing.

```toml
[project]
layout = "grid"

[packages.tools]
layout = "stack"

[modules."tools/shipping.py"]
order = ["tools/shipping.py:sum"]
```

The shipping tools stack with Sum first. Set a module's layout to
`"auto"` to choose by control size and count, or remove its layout to
inherit again. Use slash-separated paths even on Windows. Ordering and
layout never grant a function access or register an API route.

To group tools, add these lines to the module table above.

```toml
groups = { "tools/shipping.py:calculate_shipping" = "Shipping", "tools/shipping.py:sum" = "Arithmetic" }
hidden = []
```

The first visible member determines where each group appears. New
ungrouped tools appear together. Try changing `hidden` to
`["tools/shipping.py:sum"]` to leave only the shipping calculator.
Set `hidden = []` to restore every tool. Hiding affects the generated
view only. People can still find Sum and run `hug ui tools/shipping.py:sum`.
Use explicit access checks for protected actions. When renaming a
function, update its entries in `order`, `groups` and `hidden` together.

Reviewed launches check the file, package initializers and layout again
before starting. Refresh and review if they changed. The check doesn't
lock files or verify external dependencies. The browser keeps at most
eight open module workers. Stop the project with Ctrl+C to close them.

Existing scripts can still use `hug ui --web` for `hug web`. On `hug ui`,
`--preview` and `--no-open` select browser forms and conflict with
`--native`. Use `hug web --no-open file.py` to open an authored page
application on loopback. Use `hug web --no-open file.py:calculate_shipping`
to select one plain function explicitly.

### Use a desktop window

With the [app extra](installation.md#add-just-the-features-you-use),
run `hug ui calculate_shipping`. Enter 10 and submit. Flutter uses a
private pipe on Linux and a loopback session with `hug web`. Both use
the same Rust input checks. If a display is unavailable, choose the
browser explicitly.

From a copy of the board example, run `hug ui board.py` to open its public
root page. This imports trusted code and can write to the same database as
`hug dev board.py`. A forced stop can interrupt a write. Check its outcome
before submitting again.

Run `hug ui app.py` in the shipping example. Type a weight, visit
**Packing guide** and choose **Back** to see your draft. Flutter links
support public component pages at fixed paths. App navigation keeps
its own history. For templates, [local images](routes.md#show-a-local-image)
and [typed links](routes.md#link-to-a-particular-book), use
`hug web --html app.py`. Mounted assets are public even on a protected page.

For a protected root page, use `hug ui --sign-in tracker.py`
with the [issue tracker](https://github.com/hugapi/hug/tree/codex/hug-3/examples/issues).
The page must declare a provider for its required `_actor` argument.
Only enter an Authorization value in the masked prompt for an application
you trust. This example expects the word Bearer, a space and a disposable
token. Hug retains the value in memory for this window. No local account
or earlier window grants access.

To start elsewhere, select a fixed component route. For example, if
`desk.py` registers a protected `@hug.page("/review", ...)`, open it with
`hug ui --page /review --sign-in desk.py`. Check the destination
in the prompt before entering a value. A public page omits `--sign-in`.
The path must match a registration exactly. Templates, route parameters,
query strings and fragments cannot be starting pages. The app need not
register `/` when you choose a different page. If the route is missing,
Hug stops. Use a separate window to sign in with a different provider.

The provider runs before reads and writes and again before returning their
results. Signed-in pages stay isolated. Open a separate session for
another destination. A changed account, revoked access or changed page bindings retire
the session at the next check. Check whether an in-flight change took effect
before submitting again. Closing a window during a submission keeps it open
until a result arrives. Close it again after reviewing the outcome.

An unregistered function with one explicitly annotated `hug.File` byte
input can use the native file picker. Choosing a file reads at most one
byte beyond the declared limit to detect excess data. The handler gets
only the bytes on submit. Choose again after each attempt. A string input
never opens a file.

## hug serve

Run `hug serve statistics.mean --preview` to review the selected library
function and origin. Use `hug serve statistics.mean --expose-library` to
offer just `POST /mean` on loopback. Send `{"data":[10,20,30]}` for
a result of `20`. Use native arrays and objects as the schema indicates.
Check the printed address and `/openapi.json` for the exact input schema.

An installed package also requires `--trust-library`. Each request can
run package code with your permissions. Choose a wrapper with explicit
access checks when data or operations need protection. Stop with Ctrl+C.

`hug serve TARGET` starts a local JSON API. Run `hug serve calculate_shipping`.
At the printed origin, send `POST /calculate-shipping` with content type
`application/json` and body `{"weight":10,"international":true}` for a JSON
number equal to 45. View `/openapi.json` to inspect request and response schemas.
An unannotated result uses an open schema. Hug never calls the function
to guess the result type.
The function name supplies the path, with underscores replaced by hyphens.

To include one reviewed public request in that schema, use
`hug serve TARGET --example NAME_OR_ID`. See
[sharing a request example](fixtures.md#share-one-request-in-openapi).

### Incomplete library results

A direct library call can finish before Hug discovers that the return value
is opaque or exceeds its display limits. For example, `PIL.Image.new`
returns an image object. Preview warns about this possibility without
calling the function.

HTTP returns 500 with a JSON body. MCP sets `isError` to true and returns
the same object in `structuredContent`, with the message also in text.
Look for `code` equal to `incomplete_library_result`, `executed: true`
and `retryable: false`. The `error` message contains no partial result
or exception details. **Do not retry.** Check for effects from the call.

For Pint quantities, a bounded plain `int` or finite `float` with one simple
unit can cross this boundary as text, for example `2 meter`. Hug uses the stored unit name even if your
local formatter displays `2 m`. Use a wrapper for arrays, dimensionless
values, compound units or custom formatting.

For future requests, expose a reviewed Python wrapper that returns only the
public values you need. For example, return the image dimensions with
`return {"width": image.width, "height": image.height}`. Review the inputs
and permissions before exposing the wrapper.

## hug dev

`hug dev FILE.py` runs the routes you register and watches the entry file and
[local imports](troubleshooting.md#the-app-stopped-responding-after-a-save). See [action labels](actions.md), [callback deadlines](deadlines.md), [private request resources](providers.md), [HTTP responses](http-responses.md) and [streaming JSON](streams.md)
for registered applications. Save this separate example in `timer.py`.

```python
import hug

@hug.ui("/timer")
@hug.get("/seconds")
@hug.cli()
def seconds(minutes: int, extra: int = 0) -> int:
    return minutes * 60 + extra
```

Inspect the trusted app and run its registered command using
`hug run FILE.py COMMAND [ARG ...]`. The final command prints 125.

```sh
hug check --runtime timer.py
hug inspect --runtime timer.py
hug inspect --runtime timer.py seconds --json
hug inspect --runtime timer.py --openapi
hug run timer.py seconds 2 --extra 5
```

Run `hug dev timer.py`. Visit `/timer` at the printed origin or fetch
`/seconds?minutes=2` for 120. The app has no route at `/`. Stop it with
Ctrl+C. For a multi-part page see [the message board](2.-message-board.md).

### Review the JSON API

The OpenAPI command writes a local JSON document to stdout. After changing
`extra` to default to 5, run it again and check the query parameter default.
Pass a function name before `--openapi` to narrow the export. This imports
trusted code and resolves annotations. It skips handler calls, lifespans
and provider acquisition. It adds no route to your app.

The export covers registered HTTP operations and streams. It excludes
pages, forms and CLI commands. See [application documentation](application-openapi.md)
for the interactive explorer and generated clients. Public dataclass fields follow
the same selection as responses, including `include=[]`. An empty schema
`{}` means the output is unspecified, for example a dynamic dictionary
or a recursive model. Review the file before sharing. It can contain
docstrings, defaults, choices and protected route names. It cannot infer
authorization policy. Set the API version before publishing.

## hug profile

`hug profile FILE.py` serves the registered routes with local timings.
Run `hug profile timer.py`, request `/seconds?minutes=2` and read stderr.
Add `--export samples.jsonl` to save aggregate snapshots to a new file.
Restart the profiler after edits. [Reading profiles](profile.md) explains
which observations contribute to each percentile.

## hug docs

Use `hug docs --manual` to read the guides and examples shipped with your
installed Hug command. This works in an empty directory. Add `--no-open`
to print the local URL without opening a browser, or `--build manual` to
save an offline copy in a fresh directory. The command renders its own
inputs in memory and never imports Python or scans your project.

Use `hug docs FILE.py --commands` to print a [command guide](named-commands.md)
from literal CLI definitions. Set `--name` for the installed program name,
`--title` for the heading and `--output guide.md` to create a new file.

`hug docs TARGET` prints Markdown for one public function. For a site,
use `hug docs DIRECTORY [--no-open | --explain | --build OUTPUT]`.
The preview opens a browser by default. Try `hug docs . --no-open` to
print the preview address. Refresh the page after edits.

```sh
hug docs calculate_shipping
hug docs . --explain
hug docs . --build site
```

`--explain` shows the selected inputs. `--build` needs a new output path.
Open `site/index.html` from disk to browse and search offline. Review the
export before sharing it, especially the contents of docstrings and guides.

## Bookmark a filtered page

Save this as `catalog.py` and run `hug dev catalog.py`.

```python
import hug

@hug.page("/")
def catalog(tag: list[str], available: bool = False):
    title = "Available" if available else "All items"
    return hug.column(hug.heading(title), hug.text(", ".join(tag)))
```

Open `/?tag=books&tag=games&available=true` on the printed origin.
Query fields use the same conversions as JSON GET routes. Include at
least one tag. An invalid or missing argument returns 400 before the
page or its identity provider runs. Keep secrets out of URLs.

When a page includes forms and tables, pagination and submissions
preserve explicit filters. Hug reserves `cursor.*` and `filter.*` for [tables](table-filters.md). Form
actions receive their own submitted fields and declared dependencies.
A filter never grants permission to edit a record. Recheck access in
the action. Opening a different filter in another tab can expire an
older form in the same session. Reload the intended view before submitting.

## hug completion

Run `source <(hug completion bash)` in Bash to enable Tab completion
for this shell. The command prints the function for inspection and
does not change your shell startup files.

With the shipping example in the current directory, type `hug ui calc`
and press Tab. Try `hug web calc` or `hug design --web calc` for
the browser. Completing `hug ui --` suggests only compatible
options. Type the path after `--page` yourself. Completion does not
enumerate routes.

For a local file with literal `@hug.cli(...)` registrations or one
`hug.mount(app)`, try `hug run team.py ` and press Tab to list commands.
After `hug run team.py greet --`, Tab offers the command’s public option
names. Bash also recognizes `team.py:greet` for a plain function when
the shell splits the selector at the colon. For dynamic registrations,
use the application’s own completion script. File discovery reads the
saved source without importing it and skips ambiguous declarations.

Try `hug run calculate_shipping 10 --int` and press Tab. For a function with a literal speed choice, try completing
`--speed=e` to see matching choices. Suggestions read saved Python source without starting Python.
They skip private names and ambiguous functions. Use `hug list` to see
qualified targets. A syntax error can prevent a complete index.
For dynamic registrations use `hug inspect --runtime` on trusted files.

## hug start

Experimental Unix trial for a trusted registered app behind a separate
HTTPS reverse proxy. Read [the local proxy exercise](proxy.md) before
using it. The worker opens a private Unix socket, never a public TCP port.
It serves all registered web routes, with no development watcher.
Use `hug start --help` for required options.

## hug design

Launch the separately installed [hug studio](designer.md) with
`hug design calculate_shipping` or choose a target in the current project
with `hug design .`. Native is the default. Choose `--web` for the browser. Use `--no-open` to skip automatic browser launch.
For a read-only preview without hug studio, use `hug web --preview TARGET`.

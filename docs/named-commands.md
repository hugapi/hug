# Install a named command

Use the inventory example in an environment with
the matching Hug wheel installed. Run these commands at the repository root.

```sh
python -m pip install ./examples/inventory
inventory --version
inventory --help
inventory users list --help
inventory users ls -s active
```

The last command prints `["Ada"]`. To make your own package, expose a bound
method in `inventory/__init__.py` and point your console script at it.

```python
from typing import Annotated, Literal

import hug

users = hug.Group("users")


@users.cli("list", aliases=("ls",), output="json")
def list_users(
    status: Annotated[
        Literal["all", "active"],
        hug.Option("-s", env="TEAM_STATUS", help="Filter by status"),
    ] = "all",
) -> list[str]:
    """List team members.

    Example: inventory users list -s active
    """
    return ["Ada"] if status == "active" else ["Ada", "Lin"]


app = hug.Group()
app.include(users)
main = app.main
```

Add the following to your project's `pyproject.toml`.

```toml
[project.scripts]
inventory = "inventory:main"
```

The package and its top-level code run when you launch the installed
command, including for help. Keep setup and effects in callbacks or commands.
Use `callback=prepare` on a group or command. After the native parser
accepts both root options and command arguments, callbacks run from the outer
group to the command, then Hug acquires the command's explicit providers and
calls the function. Put access checks in those providers or the application.
A direct Python call skips CLI callbacks, provider injection and projection.

If you create the CLI before defining setup, use `@app.callback` once,
before registering commands.

```python
import hug

app = hug.CLI()


@app.callback
def prepare(verbose: bool = False):
    if verbose:
        hug.echo("Starting", err=True)


@app.cli
def greet(name: str):
    return f"Hello {name}"


if __name__ == "__main__":
    app()
```

Run `python team.py --verbose greet Ada` to see the startup message.
Invalid arguments and help skip setup. An included group keeps its
callback even without a group name. If the child has no CLI commands,
there is nothing in the parent to run the callback. Hug warns when you
include that child or try to add setup to the already included empty
child. The latter leaves the callback unregistered. Changing setup after
commands have been registered raises `ValueError`.

A callable `hug.CLI()` can be the console entry point itself. For example,
use `inventory = "inventory.main:app"` when your group is named `app` in
`inventory/main.py`. To provide the same commands through
`python -m inventory`, put these lines in `inventory/__main__.py`.

```python
from .main import app

app()
```

Help shows the invocation used to run the package. Use the installed
console script name when generating shell completion.

Within each help panel, commands follow registration order. A subgroup
appears at its first registration, and aliases follow their command.

Commands normally accept `-h` and `--help`. Use `@app.cli(help_option=False)`
on a command that must reject these options, or `@hug.cli(help_option=False)`
on a standalone function. Parent help still lists the command. To pass the
literal word `--help` to a positional parameter, put it after `--`.

Run `hug run team.py --help` to see each visible registered command and its
short description. Without `--help`, the file launcher lists names alone.

If you mount an app in a file with `hug.mount(app)`, you can require
a group when launching it. For example, `hug run team.py --group users list`
uses the same setup and checks as `hug run team.py users list`. Use
`hug run team.py --group users --help` to list that group's commands.
The selector accepts the public name of a top-level group with a visible
command. Names starting with `-` or `_` are reserved.
A leaf command, hidden group or Python variable alone cannot
match. This is useful in scripts where the group name comes from input.

Use `hug.commands()` when the caller must choose a command. Empty input
prints help and exits with status 2. The optional positional argument is the
group name (matching `hug.CLI("inventory")` and `hug.Group("inventory")`);
the name counts once the group is included or mounted;
pass setup with `callback=` and pre-registered functions with `commands=`, as
in `app = hug.commands("inventory", callback=prepare)`. Setup runs only after
validation. To run an action on empty input, supply `default=` instead.

`hug.CLI()` prints help and exits successfully on empty input. Its
`require_command=True` setting gives the same behavior as `hug.commands()`.
Both write help to stdout. To keep stdout empty when a command is missing,
use `hug.CLI(require_command="stderr")`. This writes help to stderr and
exits with status 2 at the root and in subgroups. Explicit `--help` still
writes to stdout and exits successfully. Use `completion=False` to
omit and disable `--completion`. Use `suggest_commands=False` to keep
command names out of unknown-command errors. Suggestions never dispatch
a command. These settings do not restrict access to a command.

Use `@app.cli(hidden=True)` to omit a command and its aliases from help,
suggestions and completion. For a whole branch, use
`tools = hug.CLI("tools", hidden=True)` and `app.include(tools)` after
registering its commands. An explicit `tools --help` lists the visible
commands inside it. Hiding a command leaves explicit invocation, direct
Python calls and source inspection available. Use `requires=` for access
checks and keep sensitive information out of help text.

A subgroup can use `short_help="Manage users"` in its parent’s command
list and keep a longer explanation in `cli_help=` for its own help.
An individual command can do the same with
`@app.cli(short_help="Create a user", help="Create a user and send an invitation.")`.
The command list and completion descriptions use the short text. The command’s
own help uses `help=` or its docstring. Set `short_help=""` to omit the summary.
Set `options_metavar="[OPTS]"` on a CLI to change the options placeholder
in that group’s usage line and its commands. Override it for one command
with `@app.cli(options_metavar="[FLAGS]")`. Included CLIs retain their own labels.

### Organize a group in its parent’s help

Use `panel` and `deprecated` on a named subgroup to label the whole branch.

```python
import hug

app = hug.commands()
users = hug.CLI("users", panel="Maintenance", deprecated=True)


@users.cli
def list_users():
    print("Ada")


app.include(users)

if __name__ == "__main__":
    app()
```

Root help lists `users` under Maintenance and marks it deprecated.
`users --help` displays the commands inside it without a warning.
Selecting a known child prints a warning on stderr before the child
handles help or validates its inputs. Unknown children do not trigger
the warning. Nested deprecated groups each warn once, using their full
paths. The warning does not run setup or grant access.

These settings also work with `hug.commands(name="users", ...)`.
Both apply to the row in the parent. An unnamed root has no such row.
Groups that share a path must agree on the panel and deprecation setting.
For named groups in a literal declaration, `hug inspect tool.py --commands --json`
lists these settings under `groups`, keyed by the complete command path.
The field is absent when every group uses the defaults. Source inspection
includes hidden groups and never calls the handlers.

### Write a command guide

Run `hug docs tool.py --commands` to print Markdown without importing your
application. For a console script installed as `team`, give the guide a title
and save it in a new file.

```console
hug docs tool.py --commands --name team --title "Team tools" --output commands.md
```

Use a literal CLI declaration with explicit commands and includes. The
guide shows command paths, usage, arguments, options and public help text.
Keep secrets out of that text and out of public default labels. The guide
omits hidden inputs and leaves private string defaults out. Use
`default_label="World"` to publish a specific label for a default.
The destination must end in `.md` and its directory must already exist.
Existing files are never replaced.

This command reads literal named groups and a single local function called
with `hug.run(function, ...)` under a main guard (including literal `markup=`,
`positional_collections=`, `public_choices=` and `argv=` settings).
A plain function needs no registration decorator. Use simple command
names, literal CLI declarations, named subgroups and one line per
parameter in `Args:`.
It does not document options supplied by callbacks or dynamic registrations.
Rich prose supports bold, red, green and bold red. Other markup stays literal.
Review the generated guide before sharing it.

### Run an action when no command is given

Use a zero-argument function as the root default. It can be async.
For example, this script prints a greeting on its own or runs `create Ada`.

```python
import hug


def welcome():
    print("Welcome")


app = hug.CLI(default=welcome)


@app.cli
def create(name: str):
    print(f"Created {name}")


if __name__ == "__main__":
    app()
```

Use `hug.commands(callback=welcome, default=welcome)` to also greet before
named commands. The empty invocation calls the function once. A separate
callback can take root options. The default follows the group's requirements
and result settings. It applies only at the root, including when the user
supplies just root options. Help, completion, unknown commands and incomplete
child groups never select it. Choose either a default or `require_command=True`.

### Read the selected command

A callback can use `hug.console.command_name()` to get the registered path
such as `"users create"`, even when the caller used an alias. It returns
`None` outside a named invocation, including in a root default and a
standalone function. A nested invocation restores its caller's selection.
Use the name for display. Keep access checks in `requires=`.

### Share state and transform a public result

```python
import hug
from hug.console import context


def setup():
    context().obj = "Hello"


def finish(value):
    return f"{value}!"


app = hug.commands(callback=setup, finish=finish, case_sensitive=False)


@app.cli
def greet(name: str):
    return f"{context().root.obj}, {name}"


assert app.resolve_command(["GREET", "Ada"]) == ("greet", greet, ["Ada"])
assert hug.test.invoke(app, "GREET", "Ada").return_value == "Hello, Ada!"
```

To start with existing functions, pass a list or tuple. The group keeps
the functions callable directly and checks the entire batch before adding it.

```python
import hug


def greet(name: str):
    print("Hello", name)


app = hug.CLI(commands=[greet])
assert app.commands == {"greet": greet}
```

The constructor skips anonymous lambdas and functions with an empty name.
Use `@app.cli("name")` for an explicit command name. The read-only
`app.commands` snapshot maps canonical paths relative to the group to
functions. It includes hidden commands, so keep it for application code.
Use `resolve_command` for aliases and dispatch through the CLI to enforce
its requirements.

Each invocation gets a root and one context per selected name. Setups
run from root to leaf. Use `context().parent` to move one level up or
`context().find_object(Settings)` to find the nearest matching object.
Outside dispatch, `context()` returns `None`. Keep authorization in
explicit requirements, separate from this application state.

Each group can transform the public command result, starting with the
innermost group. Hug applies the finish function's return annotation
before passing its result outward. The test runner exposes the final
public value separately from printed output. Silent and status-only
commands skip these hooks and expose no return value. A failed hook
prevents atomic output publication. Earlier handler effects may persist.

Names are case-sensitive by default. Opting out on the root folds only
command names and aliases during lookup and dispatch. Option names and
argument values retain their spelling. Conflicting spellings fail before
setup. Pass command words without root options to `resolve_command`.
It returns the canonical path, function and remaining words or raises
`LookupError` for an unknown command. It performs no authorization or
dispatch. Use the CLI to execute the command with its checks.

### Accept unfamiliar flags as data

A command that reads another tool's arguments can explicitly accept every
word in one positional list. Ordinary commands still reject unknown flags.

```python
from typing import Annotated

import hug


def show(args: Annotated[list[str], hug.Argument(passthrough=True)]):
    for word in args:
        print(word)


if __name__ == "__main__":
    hug.run(show)
```

For example, `python show.py -vv --name Ada` prints three lines. The first
`--` is a separator. Use `python show.py -- --help` to pass literal help
text. Put leading Hug controls such as `--traceback`, `--no-input` and
`--completion` after that separator to keep them as data. With no input
the function receives a fresh empty list. The list takes no defaults or
environment fallback. A synchronous
`check=` can reject the list before setup. Validate any downstream options
before using them. Hug never runs the supplied words.

To consume your own switches first, declare them explicitly. Only defaulted
boolean options without prompts, custom parsers or factories can accompany
the list. For example, `-zvq` sets `verbose` and leaves `["-zq"]`. After
`--`, even declared switches stay in the list.

```python
import hug


@hug.argument("args", passthrough=True)
@hug.option("verbose", "--verbose", "-v")
def show(args: list[str], verbose: bool = False):
    print(verbose, args)


if __name__ == "__main__":
    hug.run(show)
```

## Keep CLI settings next to an ordinary function

```python
import hug


@hug.argument("name", help="Team member")
@hug.option("profile", "--profile", "-p", env="TEAM_PROFILE")
def greet(name: str = "World", profile: str = "guest"):
    print(f"{name} ({profile})")


if __name__ == "__main__":
    hug.run(greet)
```

Try `python team.py Ada -p staff`. The first decorator argument identifies
the Python parameter. Additional positional strings on `@hug.option`
give the exact spellings. Use `short="-p"` to add a short spelling to
the generated long one. When there is exactly one parameter, you can
omit its name, as in `@hug.option(prompt="Email")`. Give the name when
adding a second parameter.

For a slash spelling, `@hug.option("/last-name")` selects the Python
parameter `last_name` and accepts `/last-name Roe` or `/last-name=Roe`.
It replaces the generated `--last-name`. Only an exact declared option
matches, so `/last-name/data` remains a path. Use `--` before positional
paths that would otherwise match an option.

These decorators return the original function. They neither register
a command nor alter its Python defaults. `greet("Ada")` always uses
`"guest"`. The CLI reads `TEAM_PROFILE` when no option was supplied.
The decorators accept the settings of `hug.Argument` and `hug.Option`.
Use one declaration per parameter. With `@hug.argument`, the CLI accepts
a positional value even when the parameter has a default. Python callers
can still write `greet(name="Ada")`. An explicit `Annotated[str, hug.Argument()]`
has the same effect. Use `/` only when Python callers should also pass
the value positionally. For a named command, put `@app.cli` above the input decorators.

For an interactive step inside the handler, `hug.prompt("Label")` and
`hug.confirm("Continue?")` use the same streams and input rules as
`hug.console`. Raise `hug.Abort` to stop with status 1 and print
`Aborted!` on stderr. A declined `hug.confirm("Continue?", abort=True)`
raises the same exception.

`hug.prompt("Flavor", choices=("a", "b"))` sends the question and retry
messages to stderr. Pass `err=False` to put the entire exchange on stdout.
A retry explains the problem without repeating the rejected answer.

Press Enter to keep a default, as in `hug.prompt("Copies", 1)`. A reply
uses the type of the default for text, integers, finite floats and booleans.
For a custom object, Enter returns the original instance. Hug never
prints the object or calls its constructor on typed text. A nonempty
reply asks again. To accept a new object, prompt for text and validate it
in your own code. Use string defaults with `choices`.

For a terminal progress bar, install Click 8 and use
`with hug.progressbar(items, label="Processing") as bar:` inside your
handler. Iterate over `bar` in the block. Hug imports Click on demand.
Click controls rendering and defaults to stdout. Pass `file=sys.stderr`
to keep stdout available for data.

## Use options in a single file

Save this as `team.py`. Either `hug.Option` or `hug.Argument` on a parameter
opts a plain `@hug.cli()` command into the same argument parsing, help and
prompt rules as a group command.

```python
from typing import Annotated

import hug


@hug.cli()
def greet(
    name: Annotated[str, hug.Argument(help="Team member")],
    profile: Annotated[str, hug.Option("-p", env="TEAM_PROFILE")] = "guest",
):
    return f"{name} ({profile})"
```

Run `hug run team.py greet --help` to see both spellings. With
`TEAM_PROFILE=staff`, `hug run team.py greet Ada` prints `Ada (staff)`.
Pass `-p guest` or `--profile guest` to override it. Help imports the file
and leaves the handler uncalled. Static `hug check team.py` never imports it.

Put the marker on the entire parameter, as in
`Annotated[int | None, hug.Option("-p")]`. A marker inside a union or list
is rejected before invocation. Use `hug check --runtime team.py` to check
these declarations in a trusted app.

Opting in also sends progress from `print()` to stderr and keeps unexpected
application error details private by default. For trusted local debugging,
run `hug run team.py --traceback greet Ada`. Place the switch immediately
after the file, before the command or group name. Tracebacks may contain
private data. Commands without either marker keep their existing parsing,
help and output behavior.

## Short options and exits

Group short boolean switches together. With switches `-x`, `-y` and a
value option `-p`, write `-xy`, `-pVALUE` or `-xpVALUE`. The first option
that needs a value takes the rest of the token. Put `--` before positional
text that looks like a flag. Repeat a list option once per item. Supplying
a scalar twice, including `-xx` or two `--quiet` flags, is a usage error
(exit 2). This catches conflicting script inputs before the command runs.
A bare group prints help to stdout and exits 0, just like `--help`.
Use [result policies](first-class.md#set-a-default-result-policy-for-a-cli)
for boolean exit codes and commands that write their own output.

## Paths and root options

Here is a standalone example for a console script named `files`.

```python
from pathlib import Path
from typing import Annotated

import hug


def prepare(verbose: Annotated[bool, hug.Option("-v", help="Show progress")] = False):
    if verbose:
        print("Reading file")


app = hug.Group(version="2.4", callback=prepare)


@app.cli("count")
def count(source: Annotated[Path, hug.Argument(help="Input file")]) -> int:
    return len(source.read_bytes())


main = app.main
```

Run `files --version`, `files count --help` or `files -v count data.csv`.
The last command writes progress to stderr and the byte count to stdout.
A `Path` annotation converts text into a Python path without opening it,
expanding `~` or resolving symlinks. The application owns file access and
error handling. Use `hug.Argument` to describe a positional parameter.
In a group command or a script using `hug.run`, put a scalar before
`/` to keep it positional when it has a default.

```python
from typing import Annotated

import hug


def greet(
    name: Annotated[str, hug.Argument(env=("TEAM_NAME", "USER"))] = "World",
    /,
    *,
    loud: bool = False,
):
    return name.upper() if loud else name


if __name__ == "__main__":
    hug.run(greet)
```

Try `python greet.py Ada --loud`. Without a name, the first defined
environment variable supplies text for validation. If neither exists,
the Python default applies. Direct calls such as `greet()` always use
Python defaults. Help lists the variable names and leaves their values
private. For an existing defaulted positional-only parameter that should
still take a long flag, declare an explicit `hug.Option()`.

The root group's version also works with `docs=False`. Public annotated
parameters of its callback function become options before the command.
Use a leading underscore for private defaults. Pass `--no-input` before
root options to suppress prompts. The root and the command can each use the same
short option. Help, version and completion skip command callbacks. Keep
callbacks on included groups and individual commands callable without
arguments. The module launcher (`hug run`) starts at the command name
and uses callback defaults. For a required root option such as `--env`,
use the installed entry point, for example `inventory --env dev users list`
if you add that option. A group with one command still uses its name.

For an optional word before a named command, declare a single plain
text argument on the root callback. In this script `python tool.py run Ada`
uses the default. `python tool.py staging run Ada` selects staging.

```python
import hug


@hug.argument()
def prepare(profile: str | None = None):
    if profile:
        print(f"Using {profile}")


app = hug.commands(callback=prepare)


@app.cli
def run(name: str):
    print(f"Hello {name}")


if __name__ == "__main__":
    app()
```

A command name or alias takes priority over the optional word. To select
a profile literally named `run`, use `python tool.py -- run run Ada`.
Put root options before the optional word. This form requires named
commands without a default action. The callback runs only after the child
inputs validate. Help and errors use `[profile]` in the usage line.

## Arguments, prompts and output

Required parameters are positional in declaration order. Keyword-only,
defaulted and `hug.Option` parameters use long flags. Pass `-s active`,
`-sactive`, `-s=active`, `--status active` or `--status=active`. A short
option takes one attached value. Write boolean switches separately.
Repeat `--tag red --tag blue` for `tag: list[str]`. For an optional list,
use `tag: list[str] | None = None`. Keep the item type when making a list
optional. For example, `port: list[int] | None = None` turns
`--port 80 --port 443` into `[80, 443]`. Use `None` and create a fresh list
inside the function if Python callers need one. Hug does not infer a type
from a mutable list default.

For a read-only fallback in a script or named command, use a tuple.
Passing `--port 80 --port 443` replaces the fallback with `(80, 443)`.
Calling `ports()` in Python returns the same text as the command prints
when you omit the flags.

```python
import hug


def ports(port: tuple[int, ...] = (8000,)):
    return ", ".join(map(str, port))


if __name__ == "__main__":
    hug.run(ports)
```

Pass `--show` or `--no-show` for
`show: bool = True`.
In a script or named command, put a list before `/` for a variable number
of positional words. Required scalars and fixed tuples can follow it. This script
reads paths as data and leaves file access to the application.

```python
from pathlib import Path
import hug


def show(files: list[Path], caption: str, /):
    for path in files:
        print(caption, path.name)


if __name__ == "__main__":
    hug.run(show)
```

Try `python show.py a.txt b.txt Report`. To keep Python keyword calls
like `show(files=paths, caption="Report")`, omit the slash and use
`hug.run(show, positional_collections=True)` in the main guard. This script
setting treats one unmarked required list or variable-length tuple as
positional, and composes cleanly with `argv=`, `public_choices=` and `markup=`.
Use a keyword-only parameter or an explicit option for repeated flags.
Two positional collections of variable length are ambiguous and fail
before the function runs. The choice applies only to this invocation.
Use `hug.CliRunner(show, positional_collections=True)` in tests of this
entry point. For a single call, use
`hug.test.invoke(show, "a.txt", "Report", positional_collections=True)`.
A runner with no setting uses normal `hug.run` rules.

For `def split(items: list[str], pair: tuple[str, str])`, use
`hug.run(split, positional_collections=True)` or decorate the function with
`@hug.argument("items")` in a group. With `a b c x y`, the list receives the
first three words and
the tuple receives `("x", "y")`. Switches and their values do not count.
An argument with `env="NAMES"` takes fallback words only when omitted.
Lists split on whitespace and path lists use the platform path separator.
A fallback word such as `--help` stays data.

Use a homogeneous fixed tuple,
such as `names: tuple[str, str, str]`, to require an exact count. A list
of string enum members accepts repeated named options. Invalid choices
and wrong counts stop dispatch before group setup. Collection defaults
stay out of help unless you request them with `help="{default}"`.

If a Python default such as `pair: tuple[int, str] = (1, None)` has a
missing item, `--help` still works and `--pair 2 pencil` supplies a full
replacement. Omitting the pair reports the missing item before group
setup. Direct Python calls keep the original default.

A nonempty tuple default such as `def show(pair=(1, "book"))` declares a
fixed group without a separate annotation. Try `--pair 2 pencil`. Each
item must be a plain string, integer, float or boolean. Use explicit
annotations for empty or repeated collections.

A required fixed tuple takes positional words by default. Use a keyword-only
parameter or `hug.Option` to name the group. For example, this script accepts
`2 vanilla --topping nuts --topping fudge`.

```python
from typing import Literal

import hug


@hug.option("toppings", "--topping")
def main(
    scoops: tuple[int, Literal["vanilla", "chocolate"]],
    toppings: list[Literal["nuts", "fudge"]],
):
    count, flavor = scoops
    print(f"{count} scoops of {flavor} with {' and '.join(toppings)}")


if __name__ == "__main__":
    hug.run(main)
```

String, integer and boolean literal choices use their exact text. For
`Literal[1, True]`, `1` gives an integer and `True` gives a boolean.
Hug rejects ambiguous spellings like `Literal[1, "1"]`. Use
`case_sensitive=False` on the outer argument or option to match choices
without regard to case. Each column keeps its declared type.
A missing required enum or literal shows its public choices in their
declared spelling. Set `show_choices=False` to omit them.

By default, an error leaves out the rejected word. When a choice is safe
to print, set `show_in_errors=True` on its `Option` or `Argument` declaration.
For the example above, put `@hug.argument("scoops", show_in_errors=True)` and
`@hug.option("toppings", "--topping", show_in_errors=True)` on `main`. Entering
`2 mint --topping nuts` then reports that `'mint'` is not one of the allowed
flavors. Hug quotes only the rejected choice. Other tuple columns, earlier
list entries and runner defaults stay private. Use only one declaration
per parameter. Hidden, sensitive, prompted and environment-backed inputs
cannot opt in.

For a standalone script, use
`hug.run(order, public_choices=("scoops", "toppings"))` (or the space-separated
string `public_choices="scoops toppings"`) inside the main guard to make the
same disclosure for that invocation only. Always name the public choice
parameters explicitly; `hug.run` never infers disclosure from parameter count
or type. This setting composes with `argv=`, `positional_collections=True` and
`markup="rich"`. Omit `public_choices` to keep rejected values private.

To test that script, name the same public inputs on the runner. For example,
`hug.test.invoke(train, "--network", "other", public_choices="network")`
can quote the rejected network. Use
`hug.CliRunner(order, public_choices=("scoops", "toppings"))`
to share that setting across calls. Tests and `hug.run` enforce the same
explicit names. Other runners and direct calls are unaffected.

For a fixed group of values use a tuple. Each occurrence of a repeated
option supplies one complete row.

```python
import hug


def order(*, user: tuple[str, int, bool], item: list[tuple[str, int]]):
    print(user, item)


if __name__ == "__main__":
    hug.run(order)
```

Try `python order.py --user Camila 50 yes --item apple 2 --item pear 3`.
Hug checks each column before group setup. Use `set[str]` or
`frozenset[int]` when duplicate values and input order do not matter.
Collection options read whitespace-separated environment values. Lists
of paths use the platform path separator instead.

Use `--` before positional text that looks like a flag. Attach such option
values with `=`. By default, use `-h` or `--help` after a command path, even after entering
some arguments. Hug checks option syntax but skips value conversion,
prompts, setup and the handler. For example, `python order.py --user Camila 50 yes --help`
shows help. After `--`, both help spellings are literal text.

For several related options, `@hug.cli(env_prefix="APP")` reads
`APP_RETRY_COUNT` for `retry_count`. On a group, `hug.CLI(env_prefix="APP")`
adds the canonical command path. The `repo clone` command reads
`APP_REPO_CLONE_RETRY_COUNT`, even through an alias. A command's own
prefix takes precedence. Root options use the root prefix. Use
`hug.console.env_prefix()` inside a handler to inspect the active prefix.

Automatic lookup covers named options, including hidden ones. Positional
arguments, prompted options and file streams need explicit environment
names. Use `hug.Option(env=())` to disable lookup for an option, or
`hug.Option(env=("PRIMARY", "FALLBACK"))` to replace the generated name
and use the first variable present. An empty string counts as present by default.
Direct Python calls do not read the environment.

An explicit argument wins over an environment variable, then an interactive
prompt, then a command's `defaults={...}`, then the Python default.
Boolean values accept
`true`, `yes`, `on`, `1`, `t`, `y` and their counterparts `false`, `no`, `off`,
`0`, `f`, `n`, ignoring case and surrounding whitespace. Empty and unknown
values fail validation. This applies to explicit CLI values, including
environment variables and runner defaults. A defaulted boolean still takes
a switch such as `--verbose` or `--no-verbose`. Confirmation prompts use the
narrower set of answers described below.

For a command that reads a blank positional word as false and treats an
empty environment variable as absent, choose each behavior explicitly.

```python
@hug.argument("ready", empty_is_false=True)
@hug.option("verbose", env=("VERBOSE", "LOGGING"), ignore_empty_env=True)
def show(ready: bool, verbose: bool = True):
    print(ready, verbose)
```

With both variables empty, `show ""` prints `False True`. Omitting the
required word still fails. Only the exact empty string gets special
treatment. A whitespace-only word still fails. The option tries the next
environment name before falling back to the usual sources. Choose
`ignore_empty_env` only where that fallback is safe. Both settings
apply to live commands. Static inspection rejects these settings.

```python
@account.cli("register")
def register(
    passphrase: Annotated[
        str,
        hug.Option(prompt="Passphrase", hide_input=True, confirmation=True),
    ],
):
    return create_account(passphrase)
```

Here `account` and `create_account` belong to your application.
Command diagnostics escape control characters. This keeps a rejected
option name from changing the terminal display. Applications still
control the text they print on success.

For a verbosity level, count occurrences instead of requesting a number.
Use `@hug.count` with a plain `int` parameter. The short flag is optional.
The long flag comes from the parameter name.

```python
import hug


@hug.count("verbose", "-v", minimum=1)
@hug.count("quiet", "-q", maximum=3)
def report(verbose: int, quiet: int = 0):
    print(verbose, quiet)


if __name__ == "__main__":
    hug.run(report)
```

`python report.py -vvqqq` prints `2 3`. The command requires a verbosity
flag because `verbose` has no Python default. Both limits are inclusive.
The minimum defaults to zero. Counts outside the limits fail before setup,
including values from `env=`. Direct calls keep the Python signature and
skip CLI validation. For a single parameter, use `@hug.count("-v")`.

Use an annotated option for exclusive bounds or additional option settings.

```python
from typing import Annotated
import hug


def report(verbose: Annotated[int, hug.Option("-v", count=True)] = 0):
    print(verbose)


if __name__ == "__main__":
    hug.run(report)
```

`python report.py -vv --verbose` prints 3. An explicit count replaces the
environment or default level. An attached value like `-v=3` is invalid.
Omit the Python default to require the switch. For example,
`verbose: Annotated[int, hug.Option("-v", count=True), hug.Range(ge=1, le=3)]`
accepts `-v`, `-vv` or `-vvv`. The range also applies to an environment
value. The CLI checks the total before running setup.

For numeric input, choose whether out-of-range values should fail or use
the nearest limit. Use `hug.Range` to reject them across interfaces.
For example, `Annotated[int, hug.Range(ge=1, lt=10)]` displays
`1<=x<10` alongside the plain-language limits in help. An invalid number
gets a correction for the boundary it crossed.
For repeated values, put the range on the item type. For example,
`values: list[Annotated[int, hug.Range(gt=0, le=10)]]` checks every
occurrence of `--values` before running the callback. In a mixed tuple,
`tuple[str, Annotated[int, hug.Range(gt=0)]]` constrains the second word.
A repeated row with a text label can take a flag as data, such as
`--item --width 2`. Use `--item=--width 2` if the label is also an option
on this command.

For numeric limits shared across CLI and HTTP routes, lead with
`Annotated[int, hug.Range(ge=18)]` so both interfaces enforce the same rule.
Validate inside the function if direct Python callers must follow the same rule.

For CLI-only inclusive checks on several parameters, keep the types in the
signature and put their limits together with `@hug.bounds`.

```python
import hug


@hug.bounds(item=(0, 1000), age=(18, None), score=(None, 100))
def rate(item: int, age: int = 20, score: float = 0.0):
    print(item, age, score)


if __name__ == "__main__":
    hug.run(rate)
```

`python rate.py 25 --age 17` fails before the function runs. Use `None` for
an open end. `@hug.bounds` applies only to plain `int` and `float` CLI inputs.
Direct calls such as `rate(25, age=17)` keep Python behavior.

If you also register the function as an HTTP route, `hug check` flags
CLI-only limits with a nonblocking note (`HUG-CLI-002`) when you run
`hug check`, so you can spot CLI-only bounds on shared HTTP routes early.

When the same input needs other settings, keep them together.
For example, `@hug.option("age", bounds=(18, None), env="AGE")` checks
both command-line and environment values. `hug.Argument` accepts the
same pair. Choose `bounds` to reject out-of-range values or `clamp` to
adjust them. Combining the two or adding another range is an error.

For inclusive limits you can use the same words as `hug.count`.
`@hug.option("age", minimum=18, env="AGE")` rejects ages below 18.
To adjust an input instead, say so explicitly. For example,
`@hug.option("volume", minimum=0, maximum=100, clamp=True)` turns
`--volume 110` into 100. A direct Python call still receives 110.
Clamping needs at least one inclusive limit and cannot use `gt` or `lt`.

For an exclusive endpoint, use the same names as `hug.Range`
on the CLI declaration. For example, a discount can be zero and must be
less than 100.

```python
import hug


@hug.option("discount", ge=0, lt=100, env="DISCOUNT")
def price(amount: float, discount: float = 0.0):
    print(amount * (1 - discount / 100))


if __name__ == "__main__":
    hug.run(price)
```

Run `python price.py 20 --discount 25` to print `15.0`. Use `ge` or `gt` for
the lower limit and `le` or `lt` for the upper limit. These keywords also work
with `@hug.argument`, `hug.Argument` and `hug.Option`. Use one spelling per
side. For example, `minimum` and `ge` both include the lower limit.
Keep endpoint keywords separate from `bounds` and `clamp` pairs.
Hug rejects conflicting settings when
you declare them. It checks type-specific limits when it plans the command.
For example, no integer fits between `gt=0` and `lt=1`.


Use `@hug.parse(parse_color, "foreground", "background")` to apply one
synchronous text converter to several named parameters. Annotate each
with the type it returns. Required parameters stay positional and
defaulted parameters stay options unless the signature specifies
`/` or `*`. Help and completion do not run the converter. Use a single
input declaration per parameter.

A function like `def view(val=Widget(42))` can keep its existing Python
object on the CLI. Without a converter, Hug passes the same instance
when the caller omits `--val`. Help labels it as a Python default only.
Hug rejects a supplied word before setup and never treats the class as
a text parser. To accept new values, annotate `val: Widget` and declare
`@hug.option(parser=parse_widget)`. Use a factory for fresh mutable state
on each invocation.

A numeric parser can preserve a custom type, as in
`Annotated[Port, hug.Option(parser=Port), hug.Range(gt=0, le=65535)]`
for an integer subclass. An optional parser may return `None`. When a
parser and clamp are both set, Hug parses first, clamps numeric values
and checks the range before setup. Direct Python calls keep their inputs.

To limit a value only at the command line, put `clamp` on the CLI parameter.

```python
from typing import Annotated, Literal

import hug


def play(
    mode: Annotated[Literal["Solo", "Team"], hug.Argument(case_sensitive=False)],
    volume: Annotated[int, hug.Option("-v", clamp=(0, 100))] = 50,
):
    print(mode, volume)


if __name__ == "__main__":
    hug.run(play)
```

`python play.py team -v120` prints `Team 100`. Calling `play("Team", 120)`
prints `Team 120`. Use `None` for an unbounded end, as in `clamp=(0, None)`.
Limits are inclusive. The declared default must already fit. Hug parses
the number before clamping and passes the limited value to `check`.
Malformed input still fails. On a repeated option such as
`numbers: Annotated[list[int], hug.Option(clamp=(0, 10))]`, Hug limits
each item in order. Passing `--numbers -1 --numbers 11` gives `[0, 10]`.
A check receives a copy of the complete list once.

Use `case_sensitive=False` for string enums
or string literals. Ambiguous spellings after Unicode case folding fail
before setup.

### Write help for the command line

Hug shows the first line of a command docstring in the command list and
the full description on `--help`. Put a form feed (`\f`) before Python-only
notes. Use `help=` to replace the public description entirely without
changing the Python docstring. An `epilog` follows the options in help.

```python
import hug

app = hug.CLI(epilog="See the team handbook for examples.")

@app.cli(help="Create a member.", epilog="Example: team create Ada")
def create(name: str):
    """Internal notes for Python callers."""
    print(name)
```

Plain help uses the terminal width. Set `COLUMNS` to a positive number
to choose a width, including when testing or redirecting output. Hug uses
at least 20 columns. Redirected help keeps the original lines when no
width is set. Long command summaries end at a word boundary with `...`.
Open a command’s own help to read the full description.

Use `app = hug.CLI(reflow=True)` when source lines wrap in the middle of
a sentence. Plain help joins lines within each paragraph of a description
or epilog before wrapping to fit the terminal. Leave a blank line between
paragraphs. Rich joins just the opening paragraph of a description and
keeps later lines and the epilog as written. Markdown uses its own rules.
This setting also works on `hug.Group` and applies to included commands.
Short command listings still use the first line.

Keep example lines indented to preserve their spacing. A line containing
just `\b` (a backspace in a Python string) also preserves the following
paragraph through the next blank line. Program names, option labels and
preformatted examples can exceed the available width. Plain wrapping
counts Python characters, so wide glyphs may occupy more terminal cells.

Help is plain by default. Install `rich` separately and set
`hug.CLI(markup="rich")` for Rich tags or `markup="markdown"` for Markdown.
A subgroup inherits its parent’s format unless it sets its own. Its
`epilog` appears only on that subgroup’s help page. Without Rich, formatted
help reports the missing dependency. Completion scripts still work and
omit descriptions that need formatting.

For a single function, pass `markup="rich"` (or `markup="markdown"`) to
`hug.run` to opt into formatted help for that invocation. It composes with
`argv=`, `positional_collections=` and `public_choices=`, and leaves command
output and normal Python calls alone.

```python
import hug


def show(name: str):
    r"""Print a [bold]name[/bold] from list\[str]."""
    print(name)


if __name__ == "__main__":
    hug.run(show, markup="rich")
```

Use a raw docstring and escape a literal opening bracket as in `list\[str]`.
Without the backslash Rich can treat `[str]` as a style and remove it.
Test this mode with `hug.test.invoke(show, "--help", markup="rich")` or
`hug.CliRunner(show, markup="rich")`.
To keep a markup setting on the function across invocations, use
`@hug.cli(markup="rich")` and `hug.run(show)`. For Markdown use
`@hug.cli(markup="markdown")` and `hug.run(show)`.

Only authored descriptions, parameter help and epilogs use markup. Keep
markup in trusted source text. Values and parameter labels stay literal.
Formatted help frames sections when the heading and rows
fit the available width. Wider sections and ASCII streams keep plain
headings so names and flags remain intact. Redirected help keeps the
layout without terminal colors. Normal dispatch
does not need the optional renderer.

Both `hug.Option` and `hug.Argument` support these help settings.

- `panel="Files"` groups related inputs under a heading.
- `metavar="USER"` labels a value without renaming the Python parameter.
- `default_label="current folder"` supplies public text in place of the
  default. Keep sensitive values out of the label.
- `show_env=False` omits environment names from help and error hints while
  retaining lookup. When a named public option fails native type or range
  validation, the error can list its declared fallback names. This does
  not indicate which source supplied the input. Hidden and sensitive
  names are omitted from error hints, and values stay private.
- `hidden=True` omits a parameter from the detail section and completion
  suggestions. Positional slots stay in the usage line. Hidden inputs
  still bind and remain inspectable. Use a provider for private authority.

Use `@app.cli(panel="Maintenance", deprecated=True)` to group an older command,
mark it in help and warn on stderr when invoked. Direct calls stay unchanged.

For several spellings use `hug.Option("-u", aliases=["-x", "--user"])`.
The flag derived from the parameter name remains available.
To choose the entire set of positive spellings, use
`user_name: Annotated[str, hug.Option(names=("--name", "-n"))]`.
This accepts `--name Ada` and `-nAda` and rejects `--user-name`. A one-item
tuple such as `names=("-n",)` allows only a short spelling. Use `negative=`
to add a negative switch to a boolean with explicit names. Runner defaults
and direct calls still use the Python parameter name.

With one parameter, give the exact spellings directly to `@hug.option`.
For multiple parameters, put the Python name first, as in
`@hug.option("force", "--force/--no-force", "-f/-F")`.

```python
import hug


@hug.option("--accept/--reject")
def main(accept: bool = False):
    print("Accepted" if accept else "Rejected")


if __name__ == "__main__":
    hug.run(main)
```

The left switch sets `True` and the right sets `False`. Use
`@hug.option("--force")` to offer only a positive switch or
`@hug.option("/--demo", "/-d")` for two ways to set a default of `True`
to `False`. Use one form throughout a declaration. Supplying both sides
for a scalar is an error. With `accept: bool | None = None`, omitting
both switches leaves the value at `None`. Exact boolean names do not add
a third `--null-accept` switch. Direct Python calls keep their defaults.

For an ordered sequence of decisions, use a boolean list with paired
switches. Each occurrence adds one value, including duplicates.

```python
import hug


@hug.option("--accept/--reject", "-a/-r", default_factory=list)
def main(choices: list[bool]):
    print(choices)


if __name__ == "__main__":
    hug.run(main)
```

Both `-ara` and `--accept --reject --accept` produce
`[True, False, True]`. The CLI creates a fresh empty list on omission.
Direct Python callers pass a list. Without the paired declaration,
boolean lists still take values such as `--choices true`.

In the usage line, `{name}` identifies a required argument, `[name]` an
optional one and `...` a repeated one. A custom metavar replaces the
generated placeholder. Help marks required inputs with `[required]` and
lists environment sources in lookup order. It never reads their values.

For a public Python default, end the parameter help with the standalone
word `{default}`. Hug adds a literal default label to that parameter.
Use `@hug.argument(help="{default}")`, `hug.Argument(help="Who to greet {default}")`
or a final `Args:` section. For a single parameter you can write `@hug.argument`
or `@hug.option` without parentheses. The function keeps its Python signature,
including keyword calls.

```python
import hug


@hug.argument(help="{default}")
def greet(name: str = "World"):
    print("Hello", name)


if __name__ == "__main__":
    hug.run(greet)
```

Run `python hello.py Camila` or call `greet(name="Camila")` in Python.
Combine this with an environment variable or other settings in the same decorator.

```python
import hug


@hug.argument(env="AWESOME_NAME", help="{default}")
def greet(name: str = "World"):
    print("Hello", name)


if __name__ == "__main__":
    hug.run(greet)
```

Help shows `World` even when the environment supplies a different name.
Use `@hug.argument(env="AWESOME_NAME")` to keep the default private.
The usual redaction rules still apply. Here is the Args form.

```python
import hug


def greet(name: str = "World", /):
    """Say hello.

    Args:
        name: Who to greet {default}
    """
    print(f"Hello {name}")


if __name__ == "__main__":
    hug.run(greet)
```

Help shows `[default: World]`. Only request this for public data. It uses
the declared value, never a runner override or an environment value.
The marker supports plain text, numbers and simple lists and tuples,
including lists of enum choices. It never calls factories, evaluates
format expressions or renders the value as markup. Sensitive parameter
names and masked inputs stay protected. A `default_label` takes precedence.

Generated labels show types, tuple columns, date formats and stream modes.
Use `hug.Option(show_choices=False)` or `hug.Argument(show_choices=False)`
to show the type instead of listing accepted choices and to suppress automatic
choice suggestions. This is a display setting. Validation errors and explicit
suggestions can still name values.

If an explicitly marked option or positional-only argument has a string
default incompatible with its type, explicit help can still show the type.
Hug warns on stderr and omits those defaults from the display plan.
Fix the declaration before running the command or generating completion.

To calculate a missing value, pass a zero-argument function as
`default_factory`. A `parser` takes one word and returns the annotated type.

```python
from datetime import date
from typing import Annotated

import hug


def parse_id(word: str) -> int:
    return int(word, 0)


def lookup(
    item: Annotated[int, hug.Argument(parser=parse_id)],
    day: Annotated[date, hug.Option(default_factory=date.today)],
):
    print(item, day)


if __name__ == "__main__":
    hug.run(lookup)
```

`python lookup.py 0x2a --day 2026-03-14` prints `42 2026-03-14`.
Omit `--day` to use today's date. Explicit arguments, environment values,
runner defaults and prompts precede the factory. Choose a factory or a
Python default for each parameter. A text default on a parameter with
a custom parser is parsed on CLI invocation.

A conflicting declaration stops before the factory, setup or handler runs.
For example, this command supplies two defaults.

```python
import hug


@hug.option(default_factory=list)
def greet(names: list[str] | None = None):
    print(names)


result = hug.test.invoke(greet)
assert result.exit_code == 2
error = result.exception
assert isinstance(error, hug.ParameterConflict)
assert error.parameter == "names"
assert error.code == "factory_default"
assert error.markers == (hug.Option,)
```

Remove `= None` and use `names: list[str]` for a new list on each CLI call.
The runner reports `duplicate_marker` when an input has multiple declarations
and `marker_default` when another marker occupies the Python default slot.
For `argument_default`, move the default out of `Argument(default=...)`
and into the signature, as in `name: Annotated[str, hug.Argument()] = "World"`.
The first positional value of `Argument` is help text.
The error includes the public argument and option classes in declaration
order. It contains no default values or factory objects.

Keep both hooks synchronous and free of effects. Input processing precedes
authorization and can run even if a later field fails validation. Help,
completion and source inspection skip both hooks. A plain Python call
such as `lookup(42, date.today())` uses the original signature and skips CLI
conversion. Parser exceptions become usage errors without their private text.

For public inputs only, `@hug.argument(parser=parse_id, show_in_errors=True)`
includes the rejected command-line word in a conversion error. With this
setting, raise `hug.CommandError("Choose a supported format.")` in the parser
to provide a public explanation instead. Keep secrets out of that message.
On a non-atomic file stream, `show_in_errors=True` includes the supplied path
and a system error description when opening fails. Runner and Python
defaults stay private. Hidden, sensitive, prompted, environment-backed
and factory inputs cannot opt in. Control characters are escaped.

For commands where even surplus positional words are public, use
`@hug.cli(show_extra=True)` to identify the first unexpected word.
Words starting with a dash, containing `=` or longer than 256 UTF-8 bytes
stay private. Other words, including URLs and words after `--`, can appear
in full. Leave this disabled if a caller might paste a secret. Hidden or
sensitive parameters preclude this option. Registering the function as a
new command requires a fresh opt-in.

On a command that takes only named options, you can instead name one
public text option whose value is safe to repeat in an error.

```python
import hug


@hug.cli(show_extra="--name")
def hello(name: str = "World") -> None:
    print(f"Hello {name}!")
```

With this saved as `greet.py`, run `hug run greet.py hello --name Ada`.
If you enter `hello -- --name Ada`, the separator makes both words
positional. The error identifies `--name Ada` and the function stays idle.
Hug shows this pair only when those are the only two words after `--`.
The value can contain letters, numbers, underscores and hyphens, cannot
start with a dash and must fit in 256 UTF-8 bytes. Other surplus words stay
private. Use the generated long name of a plain text option without a
prompt, environment fallback, custom parser or factory. A simple word can
still be a secret. Leave this off whenever values might be private.

For a short description beside each argument or option, end the function
docstring with an `Args:` section. Keep each description on a single line.

```python
import hug


def hello(name: str, lastname: str = ""):
    """Greet someone.

    Args:
        name: First name
        lastname: Optional family name
    """
    print(f"Hello {name} {lastname}".rstrip())


if __name__ == "__main__":
    hug.run(hello)
```

Run `python hello.py --help` to see the descriptions. An explicit
`help=` on the option or argument takes priority. Hug keeps the section
in the main description if a name is unknown, repeated or has a multiline
description.

Use a synchronous check on a plain scalar or a list of strings, integers,
floats or booleans to reject input before group setup or resource acquisition.
A check sees the bound value, including a
Python default when omitted. It may take the parameter name as a
keyword-only argument called `name`.

```python
from typing import Annotated

import hug


def check_team(value: str):
    if not value.isidentifier():
        raise hug.CommandError("Use a team identifier.")


@hug.cli(version="Teams 1.0")
def teams(team: Annotated[str, hug.Option(check=check_team, suggest=["core", "docs"])]):
    print(team)


if __name__ == "__main__":
    hug.run(teams)
```

Run `python teams.py --team core`. A check accepts with `True` or `None`.
Return `False` to reject or raise `hug.CommandError` with a public message
for exit 2. Other exceptions lose their details. Keep checks free of
effects and avoid putting private input in messages. Use `hug.Argument`
for the positional equivalent. Direct Python calls bypass CLI checks.

For a public check, `hug.CommandError("Use a known team.", hint="team ID")`
replaces the option label in the diagnostic. Without a hint, the error
lists the public spellings. Keep hints free of private data.

A check can require a more specific choice after validating a string
`Literal`. For example, a command can reserve a placeholder for direct
Python use.

```python
from typing import Literal
import hug


def require_stage(value):
    if value == "unset":
        raise hug.MissingParameter("Choose a stage")


@hug.option("--stage", "-s", check=require_stage)
def build(stage: Literal["unset", "dev", "test"] = "unset"):
    print(stage)


if __name__ == "__main__":
    hug.run(build)
```

The check runs before setup. The CLI exits with status 2 on rejection
and shows the public choices unless suppressed. The runner preserves
a `hug.MissingParameter` with the public message in `result.exception`.
The diagnostic also names the parameter. A direct `build()` call keeps
the Python default.

In the teams script `--version` prints the declared label and exits without
prompting or validating values. Unknown flags and options missing their
values are syntax errors even with `--version`. To pass literal flag text
as a value use `--team=--version`. The team check would reject that value.

To check a team only if it appears before `--version`, use
`@hug.option(check=check_team, check_before_version=True)` on
`def teams(team: str)` under the same `@hug.cli(version="Teams 1.0")`.
Now `--team 123 --version` fails and `--version --team 123` prints the
version. Hug checks the entire command line for syntax errors first.
Only explicitly supplied, opted-in public text options run their checks,
in command-line order up to the first version flag. Omitted values,
prompts, converters, setup and the handler are skipped. This setting
is for standalone versioned commands and does not apply to a group.

Use `datetime.timedelta` for durations such as `--duration 25:30:00`.
The format is hours, minutes and seconds, with an optional sign and up
to six fractional digits on seconds. It accepts durations over a day.
Use `--duration=-00:00:00.5` for negative half a second.

A positional datetime can specify an ordered tuple of `strptime` patterns
with `hug.Argument(formats=("%Y-%m-%d", "%m/%d/%Y"))`. The script rejects
other formats. The same setting works with `hug.Option`. Commands also accept IPv4 and IPv6 addresses and networks
from `ipaddress`. A `bytes` parameter receives the UTF-8 encoding of its
argument.

With Pydantic 2 installed, scripts can use scalar types such as `HttpUrl`,
`ByteSize`, `SecretStr` and `AwareDatetime` directly. `EmailStr` also needs
email-validator. For example, `Annotated[str, AfterValidator(str.upper)]`
normalizes a supplied value before group setup. Keep validators free of
effects. They run before command authorization. Help skips validation.
The CLI suppresses exception details to keep supplied values private.

Use `def report(when: hug.PydanticDatetime)` to opt in to Pydantic 2's
datetime parser. It accepts dates at midnight, local times with a date,
UTC offsets and Unix timestamps in seconds or milliseconds. An offset
produces an aware datetime. A date alone produces a naive datetime.
Use plain `datetime` when the command requires a local date and time.
This choice affects CLI parsing. Python callers supply a datetime directly.

Pydantic's versioned UUID types (such as `UUID4`) and `FilePath`,
`DirectoryPath` and `NewPath` keep their constraints in a script or group.
For example, `def backup(source: DirectoryPath, target: NewPath)` receives
two `Path` objects. Validation runs before setup and does not create the
target. A successful check cannot reserve a name or guarantee future
access. Handle creation errors in the command.

Use `hug.Option(path="readable_file", resolve=True)` for an existing
readable regular file. This combines `path="file"`, `exists=True` and
`readable=True`. The separate `resolve=True` passes the resolved path to
the function. Add
`writable=True` for a write check. These checks use the process's current
access to existing paths. The application still controls authorization
and must handle errors when opening the file. No file is opened for help.

For a required path that is safe to print, add `show_in_errors=True`.
Hug quotes the original command-line word on a failed path check and
keeps the resolved location private. For example, `--config ./` reports
`file './' is a directory.` Runner overrides stay private. Inputs with
defaults, environment fallbacks, prompts or hidden names cannot opt in.

For a script that works with streams, declare the direction in the type.
This example reads a UTF-8 text file and writes only nonempty lines.

```python
import hug


def clean(source: hug.TextInput, *, dest: hug.TextOutput):
    for line in source:
        if line.strip():
            dest.write(line)


if __name__ == "__main__":
    hug.run(clean)
```

Run `python clean.py input.txt --dest clean.txt` with separate paths, or
`python clean.py - --dest -` to use stdin and stdout. A dash borrows the
current command stream, so use a script with ordinary stdout for pipelines.
For binary data use `hug.BinaryInput` and `hug.BinaryOutput`.
Call `clean(source, dest=target)` directly with open Python streams.
The caller owns those streams.

CLI inputs open after command checks and providers succeed, before the
handler runs. A text or binary output opens on its first write and truncates
an existing destination. Use `hug.TextAppend` to append UTF-8 text or
`hug.TextExclusive` to create a new text file without overwriting one.
By default an unused output stays untouched. On a lazy CLI output,
`output.name` is the supplied spelling (including `-`) and
`output.writable()` reports the stream mode. Neither checks filesystem
permissions or opens the destination. A direct caller supplies its own
stream, which may lack a name. On `hug.TextAppend` only,
use `@hug.option(lazy=False)` or `@hug.argument(lazy=False)` if opening
must succeed before calling the handler. This happens after authorization,
providers and input opening. An open failure exits 2 without calling the
handler. Eager append can create an empty file even when the handler never
writes or a later destination fails. A failure after a write may leave a partial
file. Use distinct paths for reading and writing. If access depends on the
path, accept a `Path` and authorize it before opening it yourself.

For an all-or-nothing replacement of one file, choose `atomic=True` on an
option or argument with `hug.TextOutput` or `hug.BinaryOutput`.

```python
from typing import Annotated

import hug


def save(config: Annotated[hug.TextOutput, hug.Option(atomic=True)]):
    config.write("ready\n")


if __name__ == "__main__":
    hug.run(save)
```

Run `python save.py --config settings.txt`. Hug opens a private temporary
file in the destination directory after authorization. Closing or flushing
that stream leaves the old file visible until the command returns normally
with a successful status. A successful empty write replaces the file with
an empty file, even when the handler never writes. An explicit `raise hug.Exit(0)`
from the handler also commits the output. A nonzero exit, interruption or
failure discards the staged file. Direct Python calls still
receive the stream supplied by the caller.

To check a staged file before the handler runs, supply a synchronous
`check` on the atomic output. Here the user can choose a different name
if the destination already exists.

```python
from pathlib import Path

import hug


def new_file(output):
    if Path(output.name).exists():
        raise hug.CommandError("Choose a new file name.")


@hug.option(prompt="Output", atomic=True, check=new_file)
def save(output: hug.TextOutput):
    output.write("ready\n")


if __name__ == "__main__":
    hug.run(save)
```

The check runs after authorization and receives the same writable stream
as the handler. Returning `None` or `True` accepts the stream. Returning
`False` or raising `hug.CommandError` discards that attempt. Only a value
entered at the prompt gets another try. Hug closes and removes the rejected
temporary file first. It never repeats setup or handler effects. Other
exceptions stop the command. Treat the check's error message as public.
The example checks existence at one instant. Use `hug.TextExclusive` for
exclusive creation when another process could create the file concurrently.

Use a trusted directory and distinct destinations. A dash, a borrowed stream,
a symbolic link, an append or exclusive mode cannot provide this replacement.
Each rename is independent. Existing permissions and other metadata are not
copied to the new file. A power loss or forced process termination can leave
a temporary file behind. This option does not provide crash durability or a
transaction across several files.
Help and completion never open command files. For a named group,
`hug inspect app.py --commands --json` reports the stream type and
`file_mode` without importing the application.

Use `hug.Option("-f", negative="-F")` on a defaulted boolean to add
short forms for both `--force` and `--no-force` on a parameter named
`force`. Either short form can appear in a cluster of switches.
Set `negative=False` to offer only the positive switch. A custom long name
replaces the generated negative spelling. For example,
`in_prod: Annotated[bool, hug.Option(negative=("--demo", "-d"))] = True`
accepts `--demo` or `-d` for false and rejects `--no-in-prod`. Earlier builds
also accepted the unlisted generated spelling when a replacement was set.

For only the negative spellings, omit the generated positive switch
with `in_prod: Annotated[bool, hug.Option(positive=False, negative=("--demo", "-d"))] = True`.
The decorator form is `@hug.option("in_prod", "--demo", "-d", positive=False)`.
The default stays true. Either switch sets it to false. Help, completion
and parsing omit both `--in-prod` and `--no-in-prod`. This setting needs
an explicit negative spelling and a defaulted, non-nullable boolean.

For a boolean option such as
`force: Annotated[bool, hug.Option(prompt="Continue?")] = False`,
the prompt accepts y, yes, true, n, no or false, ignoring case.
A blank or invalid answer stops before the handler runs. Passing
`--force` or `--no-force` skips the prompt. When prompting is disabled,
the ordinary fallback rules apply. Omit `= False` to require a decision.
Without a supplied answer or fallback, `--no-input` then stops before
setup with status 2. A direct Python call also requires the argument.
Required booleans without a prompt continue to take a value.
Keep the action behind an explicit
`if force` check.

To offer a public Python default when someone presses Enter, end the prompt
with ` {default}`. Reserve this for preferences where accepting the default
is safe. Use a required answer for authorization.

```python
from typing import Literal
import hug

@hug.prompts(city="City {default}", size="Size {choices}")
def order(*, city: str = "London", size: Literal["small", "large"]):
    print(city, size)
```

`City [London]:` accepts an empty line as London. EOF still fails.
Boolean defaults show `[Y/n]` or `[y/N]`. The default must be a plain
Python string, integer, float or boolean. A factory, command override
or display label cannot supply it. `Size (small, large):` lists the text
choices and still requires an answer. Both suffixes are for public,
visible options only. Hidden input and confirmation reject them.
For several public inputs, pass labels by parameter name. For one input
that needs confirmation or masking, give the parameter name and label
first. Keep both settings explicit when asking twice for a password.

```python
@hug.prompts("email", "Email", confirmation=True)
@hug.prompts("password", "Password", hide_input=True, confirmation=True)
def register(email: str, password: str):
    print("Registering", email)
```

Masking suppresses terminal echo. It cannot protect values passed on the
command line or printed by the handler. For additional settings such as an
environment variable, use `@hug.option("city", prompt="City", env="CITY")`.
The usual flag, environment and runner overrides still bypass prompts.

For a question inside a handler, use
`hug.console.confirm("Continue?", abort=True)`. The prompt marks the
default with a capital letter. A negative answer stops the command with
status 1 and an abort diagnostic. Omit `abort=True` to handle the boolean
yourself. An explicit empty line accepts the default. EOF always stops
the command.

With `confirmation=True` on an option, the user must supply the same
nonempty value twice. A mismatch discards the pair and asks again before
setup. EOF stops the command. This does not confirm values from flags or
environment variables. Avoid putting secrets on command lines. Masking
controls terminal echo only. Keep sensitive data out of return values,
examples, explicit errors and logs. Prompts require interactive stdin and
stderr and an unset `CI`. Use `inventory --no-input users list` in automation.
Missing required inputs exit with status 2.

Return the result you want to pipe. A default `hug.Group` directs
`print()` to stderr. In standalone functions and text commands on
`hug.CLI`, use `hug.echo("Working", err=True)` for progress on stderr.
`hug.echo` flushes output, supports `file=stream` and accepts `nl=False`
to omit the newline. Bytes go to a binary stream or the binary buffer
under a text stream. Write text for terminal color, for example
`hug.echo("Done", fg="green", bold=True)`. Use `bg="red"` for a red
background. To style just one word, write the prefix with `nl=False`.
Hug uses color on terminals and active ipykernel stdout and stderr streams.
Ordinary redirected output stays plain. `NO_COLOR` and `TERM=dumb` disable
automatic color in both terminals and notebooks.

Use `hug.echo("Done", fg="green", color=True)` when the destination explicitly
needs ANSI, even on a pipe or with `NO_COLOR` set. The override applies to
one write. Use `color=False` for plain text, including text previously styled
with `hug.style`. This removes style codes only. Other terminal controls and
raw bytes pass through. For a diagnostic showing untrusted text, use
`hug.echo(repr(value))`.

For a buffered binary destination such as `io.BytesIO`, `hug.echo` writes
text as UTF-8 and flushes without closing the stream. Pass bytes to preserve
the exact encoding. Color settings require text.

```python
from io import BytesIO

import hug

output = BytesIO()
hug.echo("café", file=output)
assert output.getvalue() == "café\n".encode()
```

For a terminal that needs explicit ANSI text, `hug.style("Done", fg=123)`
returns a string without writing it. Both `style` and `echo` accept a color
name, a palette index from 0 through 255, or an RGB triple such as
`bg=(20, 40, 60)`. In `style`, use `True` to enable an attribute such as
`underline`, `False` to turn it off and `None` to leave it alone.
The string ends with a reset unless you pass `reset=False`.
It contains escape codes even when redirected. Use `echo` with color
options for automatic terminal detection.

| Named command result | Standard output |
| --- | --- |
| Return a string | The text followed by a newline |
| Return a structured value | Projected JSON |
| Return `None` or finish without a return statement | No output |
| Set `output="json"` | JSON including quoted strings and `null` for `None` |
| Set a custom formatter | The text it returns for the projected value |

This applies to named group commands, including mounted ones. An ordinary
function with no registration also keeps its own printed lines when run
as a command with `hug run file.py main`. Returning `None` adds no output.
Returning the string `"null"` still prints that text. Use the explicit
function selector `hug run file.py:main` to see the return value as data,
including `null` for `None`.

For registered module
commands under `hug run`, annotate a printing function with `-> None` to
keep its printed lines without a trailing `null`. An unannotated
`@hug.cli()` command still prints `null` for `None`. Explicit output and
result settings take precedence.

If the function prints its own output, use `result="stdout"`. For example,
save this as `team.py` and run `hug run team.py greet --name Ada`.

```python
import hug


@hug.cli(result="stdout")
def greet(name="World"):
    print(f"Hello {name}!")
```

This prints just `Hello Ada!`. The command and its setup share stdout.
Keep diagnostics on stderr and keep private data out of those writes.
Hug discards the return value after projection and skips result hooks.
Use `cli_result="stdout"` for a whole group. As with other result policies,
a command can override the group default. Direct Python calls are unchanged.

Status 0 means success, 1 application failure or denial, 2 usage error,
75 an explicit busy refusal and 130 interruption. Check the outcome after
a failure before retrying a write.

For a trusted local command, put `--traceback` before root options, as in
`files --traceback count missing.csv`. Unexpected errors then show a Python
traceback on stderr. Paths, source lines and exception messages can contain
private data. Leave this off in shared logs. Permission denials still have a
short message, and providers and formatters can mask underlying exceptions.
The switch works with `--no-input` in either order.

### Debug a local script

Use `hug.debug` in place of `hug.run` only for a trusted local script.
The selected entry point makes unexpected errors visible on stderr.
Source lines, file names and exception messages can contain secrets.
Keep `hug.run` for shared logs and production.

```python
import hug


def main(name: str = "morty"):
    print(name + 3)


if __name__ == "__main__":
    hug.debug(main, show=("name",))
```

This deliberately failing example prints the line, the type error and
`name = 'morty'`. Without `show`, Hug leaves local values out. Select only
public parameters whose values are safe to print at the point of failure.
Hug rejects hidden, masked, sensitive and environment-backed inputs before
dispatch. It only displays simple built-in scalar values in the first
handler frame. This does not sanitize the source line or exception message.

Use `hug.debug(main, context=1)` to include one preceding handler line.
Check that line for private data before sharing a traceback.
Larger counts may reveal other code or comments. The default is zero.
Pass `argv=[...]` to debug a fixed invocation without modifying `sys.argv`.
Use `full=True` to include the script call and dispatch frames. With Rich
installed, Hug styles the selected lines. Without it the same information
is plain text. These views skip chained errors and avoid formatting
application objects. Use `rich=False` or set `HUG_STANDARD_TRACEBACK=1`
to let Python handle unexpected exceptions instead. Python's own hooks
and formatting apply in that mode. The leading `--traceback` switch still
requests the ordinary Hug diagnostic. Usage errors, permission denials,
interrupts and explicit exits keep their usual behavior.

## Test the console entry point

For one call, pass a Python function or group and one string per command
line argument. Spaces inside an argument are preserved. Use `*argv` for
an existing list. No shell is involved.

```python
from hug.test import invoke


def greet(name: str):
    print(f"Hello {name}")


result = invoke(greet, "Ada Lovelace")
assert result.exit_code == 0, result.stderr
assert result.stdout == "Hello Ada Lovelace\n"
```

`invoke` returns the full runner result even on failure. Use
`hug.test.cli` when you want the decoded value of a registered command.
Bind a runner to reuse the same command or an isolated filesystem.

```python
runner = hug.CliRunner(app)
with runner.isolated_filesystem() as folder:
    result = runner.invoke(["users", "ls"], env={"TEAM_STATUS": "active"})
    assert result.exit_code == 0, result.stderr
    assert result.stdout == '["Ada"]\n'
```

For a short test, `runner.invoke("users ls")` splits a string using
`shlex.split` with POSIX quoting. No shell runs. Variables and wildcards
stay literal. Unclosed quotes raise `ValueError`. Use a list for exact
words, especially Windows paths and user-supplied data.

Use `color=True` on either form of `invoke` to capture ANSI styles from
`hug.echo` on stdout and stderr. Color opt-outs still apply. This leaves
other files and terminal detection alone.

A string passed to `sys.exit` can include private data. Scripts and runners
exit with status 1 and write `Command failed. Exit message withheld.` to
stderr. To tell users how to recover, raise a public error such as
`hug.CommandError("Choose a different file.")`. Numeric exit codes stay silent.

When every string exit message in a test is public, use
`hug.test.invoke(main, exit_message="stdout")` or pass
`exit_message="stderr"` to either runner. This records the message on
the chosen stream with terminal controls quoted. It affects only that
test invocation and replaces the generic message.

For tests that need to inspect a rejected option, use
`usage_errors="exception"`. The runner captures a parsing error as a
failed invocation with status 1 instead of printing it with status 2.
At a command group, an unknown flag also produces `hug.UnknownOption`.
A misspelled subcommand can still suggest a visible command. The option
name excludes attached values. Explicit handler exits retain their own status.

```python
import hug


@hug.cli(help_option=False)
def greet(name: str):
    print(f"Hello {name}")


result = hug.test.invoke(greet, "--help", usage_errors="exception")
assert result.exit_code == 1
assert isinstance(result.exception, hug.UnknownOption)
assert result.exception.option_name == "--help"
```

Use `input="answer\n"` to simulate a prompt or supply stdin. Bytes also
work as input. The runner keeps answers private by default. Pass
`echo_prompts=True` to `invoke` to record visible Hug prompt answers
alongside the questions. Use only synthetic values in such tests.
Masked prompt answers are never echoed by the runner. A handler can
still print the value itself. Check `result.stdout_bytes` and `result.stderr_bytes` for
exact output. Text results decode UTF-8 with replacement for invalid bytes.
Pass
`env={"CI": None}` to remove a variable, `cwd=folder` for an existing
directory and `prog_name="inventory"` to override the program name in help.
Set `hug.CliRunner(app, prog_name="inventory")` once to reuse the same name
across calls. An individual invocation can override it. A runner
bound to a function uses its Python name by default. Instantiate a
runner with `overrides={original_provider: test_provider}` to substitute a
private dependency. `result.output` aliases stdout. `result.exception` can
contain private application details. The result repr identifies the exception
type. Pass `["--traceback", "users", "list"]` to `invoke` to capture a
traceback in `result.stderr` for local debugging. The runner restores Python streams,
argv, environment and working directory. These changes are process-wide.
Run such tests serially and use a subprocess for native file descriptor
writes, concurrent applications or an actual terminal.

Pass `default_map={"team": "ops"}` to `invoke` to supply a missing
parameter for one call. Use Python parameter names and nest maps under
command names, as in `{"orders": {"ship": {"level": 2}}}`. Root setup
parameters go at the top level. Explicit arguments and environment values
win. Runner defaults precede prompts and Python defaults. They cannot
replace private providers. Use a sequence for repeated options and a
sequence of tuples for repeated rows. A numeric or boolean runner default
can supply one list item, so `default_map={"nums": 7}` gives a `list[int]`
parameter `[7]`. Text still requires a sequence such as `["one"]`. Factories
must return the full collection.

For plain text parameters and lists of text, the runner decodes byte
defaults using the original stdin encoding (the preferred locale encoding
on Windows), then the filesystem encoding, then UTF-8 with replacement.
Simulated stdin remains UTF-8. A selected open file or in-memory
stream stays open after dispatch. An explicit `-` still selects the
standard stream.

## Open a viewer from a local command

```python
import hug


def main():
    if hug.launch("https://www.python.org/"):
        raise hug.CommandError("Could not open the documentation.")


if __name__ == "__main__":
    hug.run(main)
```

Use trusted HTTP(S) URLs or local files selected by the application.
Opening a file with its associated program can execute code. Never pass
untrusted input through to the desktop. Use a `Path` for relative files
or an absolute path string. To show the location of a config file, use
`hug.launch(config, locate=True)`. Linux opens its parent directory.

By default a successful handoff returns zero. This does not confirm that
a window appeared. With `wait=True` the helper waits for the opener and
returns its exit status. An OS error returns 127. The standard browser
fallback only reports acceptance (0) or refusal (1). Windows file
associations do not support waiting and raise `ValueError` if requested.
Mock `hug.launch` in tests to avoid opening a real viewer.

## Locate user configuration

```python
from pathlib import Path

import hug


def main():
    config = Path(hug.config_dir("My App")) / "config.json"
    print(config)


if __name__ == "__main__":
    hug.run(main)
```

The helper returns a directory name as text. It never creates the directory
or opens the file. Use a single application name without path separators.
Linux uses an absolute `XDG_CONFIG_HOME` or `~/.config`, followed by
`my-app`. On macOS the base is the user's Library/Application Support.
On Windows it uses APPDATA, or LOCALAPPDATA with `roaming=False`, falling
back to the home directory. Both preserve the name `My App`. Pass
`force_posix=True` to select `~/.my-app` instead. Only use environment
values from a trusted user when deciding where to read configuration.

## Launcher help

Use `hug --help` to list built-in commands without Python. The launcher
frames the command list in a terminal. Set `HUG_HELP_PANELS=0` for plain
output or `HUG_HELP_PANELS=1` to keep the frame when redirecting output.
An empty value, `false`, `no`, `off`, `n` and `f` also disable the frame
regardless of case. Other values enable it. The launcher uses plain text
when `TERM=dumb` or the width is below 60 columns. It reads the terminal
width on Unix and falls back to `COLUMNS` or 80. This setting leaves
application help and command output alone.

## Completion without imports on Tab

Generate scripts once from trusted code. Replace `inventory --completion`
with `hug completion` for Hug itself. Regenerate the application script
after changing commands or options.

| Shell | Load for this session |
| --- | --- |
| Bash | `source <(inventory --completion bash)` |
| Zsh | `autoload -Uz compinit && compinit && source <(inventory --completion zsh)` |
| Fish | `inventory --completion fish \| source` |
| PowerShell | `inventory --completion powershell \| Out-String \| Invoke-Expression` |

Use `python -m hug` to run the native launcher from the current Python
environment. For example, `python -m hug docs inventory.py --commands`
uses the same offline command guide as the installed executable.

On POSIX, run `hug --install-completion SHELL` to install completion for
the launcher itself, or `inventory --install-completion SHELL` for a trusted command.
Choose `fish`, `bash`, `zsh` or `powershell`. Hug never edits shell profiles.
An application with only named commands and no public parameters can
complete from the exported command list alone. For example, an isolated
`uv tool install` can expose just your command. Its completion script
includes names, aliases, descriptions and available help flags. An unknown
command path or extra arguments stop suggestions.

For commands with parameters, the shell uses the native `hug` executable
on PATH to match values. If a tool manager exposes only your application,
also expose the launcher. With uv, use
`uv tool install --with-executables-from hug your-package`.
Single functions, extensions, version switches and large or unsupported
command lists also use the launcher.

With launcher completion enabled, type `hug run inventory.py list --name `
and press Tab. A registered command can offer literal public `suggest=`
words and labels. A plain file without registrations can offer public
function names and named options. Discovery reads source and skips
runtime callbacks, including `on_suggest`.

Fish loads the file from `~/.config/fish/completions`. Bash needs
`bash-completion` enabled and reads `~/.local/share/bash-completion/completions`.
Hug honors absolute `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and Bash's
`BASH_COMPLETION_USER_DIR`. Omit the shell to use the basename of `SHELL`.

Zsh and PowerShell need a one-time setup. Hug prints the instructions.

- For Zsh, add `fpath+=("$HOME/.zfunc")` in `.zshrc` before
  `autoload -Uz compinit && compinit`. This lets Zsh find the installed file.
- For PowerShell, add `. "$HOME/.config/powershell/completions/inventory.ps1"`
  to `$PROFILE`. Load only the commands you trust.

Restart the shell after installation. Hug prints the installed path.
An identical installation is a no-op. To update or remove it, review and
remove that file first. Hug rejects symbolic links and conflicting files.
Set `completion=False` on a group to disable export and installation.

With a named application or a standalone script, bare `--completion` uses
the last component of `SHELL` as a hint. It accepts bash, zsh, fish,
powershell and pwsh (including pwsh.exe and powershell.exe). These names also work
as explicit arguments. Hug never runs that path or edits your profile. Your login shell may differ from
the current shell. Pass the name explicitly to override it, to query
with `--stdin`, or when using `hug completion` itself.

The application script embeds public command names, flags, aliases and
simple string Literal or Enum choices. Standalone scripts using `hug.run`
also support `--completion SHELL`. For public free text, set
`suggest=["core", "docs"]` on an option or argument. The list offers hints
and still allows other input. It is embedded in the script, so keep secrets
out of it. Use `suggest=[("alpine:latest", "Latest Alpine image")]` for a
description. Bash offers words only. Zsh, Fish and PowerShell also receive
short plain descriptions and the first line of public command help when
it fits the same format. Use up to 240 ASCII letters, digits, spaces or
`.,!?_:/-` in a description. Words may include colons and slashes between
segments. Case-insensitive choices retain their declared spelling.

Use `@hug.argument("name", suggest_files=True)` on a public `str` argument
when a filename is one useful input. The shell suggests local files. Help
still describes text and Hug passes the original string to the function.
Use `path=True` instead when the argument represents a path.

Use `suggest_stem` to offer a name from a public file option already
on the command line. With `--output reports/April.csv --name Ap`, Tab
offers `April`. The user can still supply any other name.

```python
import hug


@hug.option("name", suggest_stem="output")
def main(*, output: hug.TextOutput, name: str):
    output.write(name)


if __name__ == "__main__":
    hug.run(main)
```

The setting names a Python parameter. The installed completion script
recognizes its public flags and aliases. It strips directories and the
last extension without opening the file, running validators or calling
Python on Tab. Use a named file stream or path as the source and a
public text option as the destination. Omitted and repeated sources,
hidden paths and unsafe filenames yield no stem. Only opt in when
showing the filename is appropriate. Defaults and environment values
never supply the suggestion.

For a repeated text option, `suggest_once=True` omits hints already
selected under any alias of that option. It does not prohibit duplicate
arguments or limit the accepted values.

```python
from typing import Annotated

import hug


def invite(
    name: Annotated[
        list[str] | None,
        hug.Option("-n", suggest=["Camila", "Carlos"], suggest_once=True),
    ] = None,
):
    for person in name or ():
        print(f"Hello {person}")


result = hug.test.invoke(
    invite, "--completion", "bash", "--stdin", input="-n\nCamila\n--name\nC\n"
)
assert result.exit_code == 0, result.stderr
assert result.stdout == "Carlos\n"
```

To check a trusted installed command without loading a shell script,
pipe one word per line, omitting the program name. Finish with the
current prefix, using a blank line for an empty prefix. For example,
`printf '%s\n' -n Camila --name C | invite --completion bash --stdin`.
Bash lists words. The other shells include optional tab-separated
descriptions. This checks the native suggestions before shell-specific
quoting and word splitting. It uses the installed Hug executable and
limits the snapshot and request together to 1 MiB. Running the application
for this explicit check executes its module-level code. Keep using the
generated script for Tab so the shell never reloads the application.

To inspect the active suggestion in an explicit `--stdin` query, add
`on_suggest` to a public argument or option with a declared list.

```python
import hug


def report(incomplete, ctx, param):
    print(f"{ctx.info_name} is matching {param.name} against {incomplete!r}")


@hug.option(suggest=["Camila", "Carlos"], on_suggest=report)
def invite(name: str = "World"):
    print(f"Hello {name}")


if __name__ == "__main__":
    hug.run(invite)
```

Save this as `invite.py` and try
`printf '%s\n' --name Ca | python invite.py --completion zsh --stdin`.
Both candidates go to stdout. The diagnostic goes to stderr. The hook
runs only on this explicit query path. Exporting or installing a script,
pressing Tab, calling `invite()` or running the command skips the hook.

Declare any of these parameters by name in any order. `ctx.info_name`
is the program name, `ctx.command` is the tuple of command words and
`ctx.shell` identifies the requested shell. `param.name` is the public
parameter name. `incomplete` comes from a matching declared suggestion,
including an empty prefix. `args` lists unconsumed words and is empty
because the hook requires an unambiguous request with all prior words
consumed. Unmatched prefixes, extra arguments and unknown flags suppress
the diagnostic. The synchronous hook can print a message. Its return
value is ignored. Hug does not pass raw input to the hook. Like any
trusted Python function, it can still read process state.
Choose a separate function from the command. Keep it free of side effects
beyond diagnostics. Hidden, sensitive, prompted and environment-backed
inputs cannot opt in.

For a public option, add `trace_suggestions=True` alongside `suggest=`
to debug which earlier selections the shell supplied. For example,
`@hug.option(suggest=["Camila", "Carlos"], trace_suggestions=True)`
on `def invite(name: tuple[str, ...] = ())` reports this on stderr
when completing `--name Camila --name C`.

```json
{"redacted":[],"words":["--name","Camila","--name"]}
```

The trace uses one canonical spelling across aliases. It omits the
unfinished word and other inputs. Previous values outside the declared
suggestions appear as `null`, with their zero-based word indexes in
`redacted`. Only enable this when the selections themselves are public.
Hidden, sensitive, prompted and environment-backed options cannot opt in.
Unknown flags, ambiguous option values and requests with more than 64
preceding words suppress tracing. Words longer than 128 bytes are redacted.
The launcher also reads this setting on registered commands. For example,
Tab after `hug run people.py invite --name Camila --name C` produces the
same trace without importing people.py. The file name, command path and
other options stay out of the trace. Regenerate older launcher scripts
and re-export standalone completion after changing the setting. The shell
can capture or hide stderr, so use the explicit query above to inspect it.

File parameters, `Path` parameters and
`hug.Option(path=True)` on text suggest relative file names. The completion
script expects the command path first and omits root callback options.
Use plain letters, digits, underscores, hyphens and dots for portable
suggestions. Completion omits unsafe words, hidden files,
private defaults and arbitrary values. Tokens go to the native executable
on stdin. Tab completion never calls Python.

## Ship one installed command

Use `hug.Command` for a synchronous console script with a flat argument
list. Keep the function directly callable. Install the bound method as
the console entry point, for example `report = "reports:main"`.

```python
from typing import Annotated

import hug


def report(
    sources: Annotated[list[str], hug.Argument(help="Files to inspect")],
    *,
    jobs: Annotated[int, hug.Option(names=("-j", "-w", "--jobs"), implicit=-1)] = 1,
    summary: bool = False,
    details: bool = False,
):
    print(len(sources), jobs, summary, details)


command = hug.Command(
    report,
    options={
        "summary": hug.Option(group="Output", exclusive="style"),
        "details": hug.Option(group="Output", exclusive="style"),
    },
    version="1.0",
)
main = command.main
```

Run `report one.py two.py -j --summary` to use the implicit value of
`-1`. Omit the flag for the Python default of `1`. A following value
takes precedence, so place a bare optional flag after paths or before
another switch. Use `--` to include paths beginning with a dash.

- Use required scalar `Argument` parameters and at most one trailing
  contiguous `list[str]` or `list[Path]`. A default makes that list optional.
  A named list collects repeated options.
- Use `str`, `int`, `Path`, homogeneous string or integer `Literal`, and
  nullable forms. Optional boolean switches get a negative spelling such
  as `--no-verify`, whatever their default. Set `negative=` for a custom
  spelling or `negative=False` for none. A switch that starts off and
  declares `names=` accepts only those names.
- Integers are an optional sign and ASCII digits, of any size Python reads.
  Spaces, underscores and other numerals are rejected. The same rule applies
  to `hug.CLI`, where declared bounds still limit the value. HTTP and forms
  keep their published signed 64-bit range.
- `Option("-j", aliases=("--workers",))` keeps the long name derived from
  the parameter. Use `names=` to replace all spellings for a legacy CLI.
  Each declaration belongs in either `Annotated` or the `options` mapping.
- A shared `exclusive=` label forbids combining options. Duplicate scalar
  flags are errors. Opt into last-value wins with `repeat="last"` or
  unambiguous long prefixes with `abbreviate=True`.
- Set `description=`, `version_help=`, `group=` and `positional_group=` to
  customize help. A string `usage=` supplies the entire synopsis after
  the usage prefix. A tuple of fragments wraps after the program name.
  `error_format=` accepts `{prog}` and `{message}`.
- `command.parse_args(argv)` returns supplied keyword values without
  calling the function. Help and version exit 0. Invalid arguments exit
  2. The handler owns its streams and returns None or an integer status
  from 0 through 255. Python exceptions and SystemExit propagate.

This entry point reflects trusted annotations in the local interpreter.
It does not register a group, start a worker, or confer access to a
protected operation. Keep commands that need providers, async execution,
policy checks, structured results, completions or multiple subcommands
on `hug.Group`. A standalone command refuses declared CLI policies at
binding and invocation. During a call, `command.supplied()` returns
only explicit overrides in signature order, including zero and false.
Outside the invocation it returns `None`. The application chooses how
those values interact with project settings.

### Grow a script into a command group

```python
from pathlib import Path
from typing import Annotated, Literal

import hug


def copy(
    source: Annotated[Path, hug.Argument()],
    dest: Annotated[Path, hug.Argument()],
    *,
    mode: Annotated[Literal["safe", "fast"], hug.Option("-m")] = "safe",
):
    print(source, dest, mode)


script = hug.Command(copy)
tools = hug.Group()
tools.cli(copy)
```

Both `script.main(["a", "b", "-m", "fast"])` and
`tools.main(["copy", "a", "b", "-m", "fast"])` bind the same values.
The group owns output and status handling. Deliberate capability boundaries:

- **Shared between `hug.Command` and `hug.run` / `hug.CLI` / `hug.Group`**:
  `Option` settings `names`, `short`, `aliases`, `negative`, `positive`,
  `help`, `panel` (or `group`, the same thing); `Argument` settings `help`,
  `panel`; plus `Literal` choices.
- **Standalone `hug.Command` only** (zero native/worker imports):
  `Option` settings `exclusive`, `implicit`, `choices`, plus
  `Unpack[TypedDict]`, `parse_args`, `parse_as` and `supplied()`.
- **`hug.run` / `hug.CLI` / `hug.Group` only**:
  `@hug.option`/`@hug.argument` decorators, prompts, environment lookup,
  numeric bounds/clamping, path checks, JSON, streams, completion and providers.

Unsupported settings and decorator combinations fail early before the function runs.

Run `hug inspect tool.py --commands --json` for a direct top-level
`hug.Command` binding to a local function. Use literal declarations.
Computed help, choices and implicit values appear as unresolved. For an
imported handler or a computed options mapping, the command record carries
an `unresolved` reason and `parameters` is null.
`hug check tool.py` reports duplicate spellings, unknown parameters and
unsupported option settings without importing the application.

### Pass explicit overrides to a settings layer

For a command with many optional settings, use a single
`**overrides: Unpack[Settings]` parameter. The keys of a `TypedDict`
describe the accepted options. Missing optional keys stay absent.
An explicit zero or false survives. Project defaults and precedence
remain with the application.

```python
from typing import Annotated, Required, TypedDict, Unpack

import hug


class Settings(TypedDict, total=False):
    files: Required[Annotated[list[str], hug.Argument()]]
    jobs: Annotated[int, hug.Option("-j", implicit=-1)]
    verify: Annotated[bool, hug.Option(negative="--skip-verify")]


def process(**overrides: Unpack[Settings]):
    print(overrides)


command = hug.Command(
    process,
    help={
        "Input": {"files": "Files to process"},
        "Options": {"jobs": "Worker count", "verify": "Check each file"},
    },
)
main = command.main
```

`main(["example.py", "--skip-verify"])` passes `files` and `verify=False`.
It leaves `jobs` to the settings layer. Keys arrive in declaration order.
Use either grouped help or inline option help for each field. Unknown
keys and repeated descriptions are errors.

This form is specific to standalone commands. Keep the schema local
for source inspection, with direct imports from `typing`, literal
section names and annotated fields. Use `total=False` for optional keys,
or mark individual keys with `Required` and `NotRequired`. The reader
does not resolve inherited dictionaries or run computed help expressions.

### Keep help next to the option

A standalone command accepts a final help string in `Annotated`. Put
an optional `Option` or `Argument` before it. A section starts at the
named field and runs until the next start. Moving a field across a start
changes its section. An explicit `Option(group=...)` overrides that field
only. Use either inline descriptions with `section_starts` or the grouped
`help` mapping above.

```python
from typing import Annotated, TypedDict, Unpack

from hug import Command, Option


class Settings(TypedDict, total=False):
    quiet: Annotated[bool, "Suppress progress."]
    jobs: Annotated[int, Option("-j", implicit=-1), "Worker count."]


def run(**settings: Unpack[Settings]) -> None:
    if not settings.get("quiet"):
        print(settings.get("jobs", 1))


command = Command(run, section_starts={"jobs": "Execution"})
settings = command.parse_as(Settings, ["-j"])
assert settings == {"jobs": -1}
```

`parse_as` returns the handler's declared dictionary type without invoking
the handler. It rejects a different schema even if its keys match.
For a small command, use ordinary named function parameters and
`parse_args` instead.

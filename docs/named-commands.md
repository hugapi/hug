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
error handling. Use `hug.Argument` to describe a required positional
parameter. It preserves the parameter's position and validation rules.

The root group's version also works with `docs=False`. Public annotated
parameters of its callback function become options before the command.
Use a leading underscore for private defaults. Pass `--no-input` before
root options to suppress prompts. The root and the command can each use the same
short option. Help, version and completion never run callbacks. Keep
callbacks on included groups and individual commands callable without
arguments. The module launcher (`hug run`) starts at the command name
and uses callback defaults. For a required root option such as `--env`,
use the installed entry point, for example `inventory --env dev users list`
if you add that option. A group with one command still uses its name.

## Arguments, prompts and output

Required parameters are positional in declaration order. Keyword-only,
defaulted and `hug.Option` parameters use long flags. Pass `-s active`,
`-sactive`, `-s=active`, `--status active` or `--status=active`. A short
option takes one attached value. Write boolean switches separately.
Repeat `--tag red --tag blue` for `tag: list[str]`. For an optional list,
use `tag: list[str] | None = None`. A mutable list default prevents command
planning and completion generation. Pass `--show` or `--no-show` for
`show: bool = True`.
Use `--` before positional text that looks like a flag. Attach such option
values with `=`. Help takes `-h` or `--help` alone after any command path.

An explicit argument wins over an environment variable, then an interactive
prompt, then a command's `defaults={...}`, then the Python default.
An empty environment value counts as supplied. Use `true` or `false` for
defaulted booleans. The same native validation applies to all supplied values.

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
Confirmation repeats a prompt. It does not confirm values from flags or
environment variables. Avoid putting secrets on command lines. Masking
controls terminal echo only. Keep sensitive data out of return values,
examples, explicit errors and logs. Prompts require interactive stdin and
stderr and an unset `CI`. Use `inventory --no-input users list` in automation.
Missing required inputs exit with status 2.

When porting a Typer command, return the result you want to pipe. Use
`print()` for progress messages, which Hug directs to stderr.

| Named command result | Standard output |
| --- | --- |
| Return a string | The text followed by a newline |
| Return a structured value | Projected JSON |
| Return `None` or finish without a return statement | No output |
| Set `output="json"` | JSON including quoted strings and `null` for `None` |
| Set a custom formatter | The text it returns for the projected value |

This applies to named group commands, including mounted ones. Plain
`@hug.cli` commands under `hug run` still print `null` for `None`.

Status 0 means success, 1 application failure or denial, 2 usage error,
75 an explicit busy refusal and 130 interruption. Check the outcome after
a failure before retrying a write.

For a trusted local command, put `--traceback` before root options, as in
`files --traceback count missing.csv`. Unexpected errors then show a Python
traceback on stderr. Paths, source lines and exception messages can contain
private data. Leave this off in shared logs. Permission denials still have a
short message, and providers and formatters can mask underlying exceptions.
The switch works with `--no-input` in either order.

## Test the console entry point

```python
runner = hug.CliRunner(app)
with runner.isolated_filesystem() as folder:
    result = runner.invoke(["users", "ls"], env={"TEAM_STATUS": "active"})
    assert result.exit_code == 0, result.stderr
    assert result.stdout == '["Ada"]\n'
```

Use `input="answer\n"` to simulate a prompt or supply stdin. Pass
`env={"CI": None}` to remove a variable, `cwd=folder` for an existing
directory and `prog_name="inventory"` for stable help. Instantiate a
runner with `overrides={original_provider: test_provider}` to substitute a
private dependency. `result.output` aliases stdout. `result.exception` can
contain private application details. The result repr identifies the exception
type. Pass `["--traceback", "users", "list"]` to `invoke` to capture a
traceback in `result.stderr` for local debugging. The runner restores Python streams,
argv, environment and working directory. These changes are process-wide.
Run such tests serially and use a subprocess for native file descriptor
writes, concurrent applications or an actual terminal.

## Completion without imports on Tab

Generate scripts once from trusted code. Replace `inventory --completion`
with `hug completion` for Hug itself. Keep the installed native `hug`
executable on PATH. Regenerate the application script after changing commands.

| Shell | Load for this session |
| --- | --- |
| Bash | `source <(inventory --completion bash)` |
| Zsh | `autoload -Uz compinit && compinit && source <(inventory --completion zsh)` |
| Fish | `inventory --completion fish \| source` |
| PowerShell | `inventory --completion powershell \| Out-String \| Invoke-Expression` |

The application script embeds public command names, flags, aliases and
simple string Literal or Enum choices. Both `Path` parameters and
`hug.Option(path=True)` on text suggest relative file names. The completion
script expects the command path first and omits root callback options.
Use plain letters, digits, underscores, hyphens and dots for portable
suggestions. Completion omits unsafe words, hidden files,
private defaults and arbitrary values. Tokens go to the native executable
on stdin. Completion never runs application callbacks or handlers.

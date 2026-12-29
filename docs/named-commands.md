# Install a named command

Use [the inventory example](../examples/inventory/) in an environment with
the matching Hug wheel installed. Run these commands at the repository root.

```sh
python -m pip install ./examples/inventory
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
Use `callback=prepare` on a group or command for a zero-argument function.
After the native parser accepts the arguments, callbacks run from the outer
group to the command, then Hug acquires the command's explicit providers and
calls the function. Put access checks in those providers or the application.
A direct Python call skips CLI callbacks, provider injection and projection.

## Arguments, prompts and output

Required parameters are positional in declaration order. Keyword-only,
defaulted and `hug.Option` parameters use long flags. Pass `-s active`,
`--status active` or `--status=active`. Repeat `--tag red --tag blue` for
`tag: list[str]`. Pass `--show` or `--no-show` for `show: bool = True`.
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

String results print as text. Structured results print as JSON.
`output="json"` also quotes strings. A custom formatter receives the public
projected value. Python prints during command execution go to stderr.
Status 0 means success, 1 application failure or denial, 2 usage error,
75 an explicit busy refusal and 130 interruption. Check the outcome after
a failure before retrying a write.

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
contain private application details. The runner restores Python streams,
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
simple string Literal or Enum choices. `hug.Option(path=True)` suggests
relative file names. Use plain letters, digits, underscores, hyphens and
dots for portable suggestions. Completion omits unsafe words, hidden files,
private defaults and arbitrary values. Tokens go to the native executable
on stdin. Completion never runs application callbacks or handlers.

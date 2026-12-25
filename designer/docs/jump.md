# Go to the saved Python definition

Select an existing function or page and choose **View source details**.
Copy the displayed relative file name and one-based line, such as
`file.py:1`, into your own editor. An unsaved new page has no definition
on disk yet. Save the reviewed page first.

## Configure an editor

To make the editor open a location directly, choose a trusted executable
outside the project. Set both variables in the shell that starts GuiBuilder.
For example, from [the shipping directory](../../examples/shipping) on a
system where the VS Code command is installed at the given path, run

```sh
export GUIBUILDER_EDITOR=/usr/bin/code
export GUIBUILDER_EDITOR_KIND=vscode
hug design calculate_shipping
```

Use your installation's absolute path. Supply the program only. The adapter
builds the argument list from the saved location.

| `GUIBUILDER_EDITOR_KIND` | Button | Arguments for line 23 |
| --- | --- | --- |
| `vscode` | Open in VS Code | `--goto` and `/path/file.py:23` |
| `sublime` | Open in Sublime Text | `/path/file.py:23` |
| `jetbrains` | Open in JetBrains | `--line`, `23` and `/path/file.py` |
| `emacs` | Open in Emacs | `+23` and `/path/file.py` |

Opening the details only looks up the location. Choose **Open in …**
to start the configured program. GuiBuilder checks the target against
the selected revision again and sends the absolute path as a literal
argument. If the file changed, reopen it and check the new location.
Launching a program cannot confirm that its window opened or that it
accepted the command. A configured editor can activate its own plugins
or project settings. Check its workspace trust options before opening
unfamiliar code.

## If the button is missing

Use the copyable location and check the executable, its permissions and
the adapter name. On Windows use an executable ending in `.exe`. Batch
and command files are unsupported. Restart GuiBuilder after changing
the environment. GuiBuilder ignores project configuration, `PATH`,
`EDITOR` and `VISUAL` for this choice. It starts the program from the
installation directory with selected user, language and desktop session
variables. A command that needs additional environment settings may
require manual use. Closing GuiBuilder leaves your editor running.

## Test the adapter

Use the combined environment from [the runtime checks](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_jump_runtime.py" -v
```

The [tests](../tests/test_jump_runtime.py) replace the editor configuration
and use a disposable recorder on POSIX systems. They check all four argument
lists, spaces and shell punctuation in names, rejected editor paths, stale
source and the absence of application imports. They never launch a GUI.
The recorder requires a Python path suitable for an executable shebang.
Real editor versions and desktop integration require separate checks.

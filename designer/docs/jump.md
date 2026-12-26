# Go to the saved Python definition

Select an existing function or page and choose **View source details**.
Copy the displayed relative file name and one-based line, such as
`file.py:1`, into your own editor. An unsaved new page has no definition
on disk yet. Save the reviewed page first.

After **New function**, F4 on desktop and **View source details** in the
browser point to the placeholder body. For the shipping example this is
`actions.py:6`. This shortcut applies to the latest function created in
this session while its Python source still matches the reviewed file.
After you implement it, reload the function to jump to its definition.

For a shared section in a saved page, open the whole Python module.
Select the section in Layers and choose **View section source** for
the helper definition. **View source details** still identifies the
page itself. The editor checks that the public helper is visible in
this session and used on the page. It checks the selected revision
again before launch. A single-function session cannot open a different
definition this way.

## Configure an editor

Existing `GUIBUILDER_EDITOR` and `GUIBUILDER_EDITOR_KIND` settings work
together when both new variables are absent. Switch both at once. A
partial new configuration leaves the location available to copy.

To make the editor open a location directly, choose a trusted executable
outside the project. Set both variables in the shell that starts hug studio.
For example, from [the shipping directory](../../examples/shipping) on a
system where the VS Code command is installed at the given path, run

```sh
export HUG_DESIGNER_EDITOR=/usr/bin/code
export HUG_DESIGNER_EDITOR_KIND=vscode
hug design --web calculate_shipping
```

Use your installation's absolute path. Supply the program only. The adapter
builds the argument list from the saved location.

| `HUG_DESIGNER_EDITOR_KIND` | Button | Arguments for line 23 |
| --- | --- | --- |
| `vscode` | Open in VS Code | `--goto` and `/path/file.py:23` |
| `sublime` | Open in Sublime Text | `/path/file.py:23` |
| `jetbrains` | Open in JetBrains | `--line`, `23` and `/path/file.py` |
| `emacs` | Open in Emacs | `+23` and `/path/file.py` |
| `vim` | Open in Vim | `+23`, `--` and `/path/file.py` |
| `nvim` | Open in Neovim | `+23`, `--` and `/path/file.py` |

For Vim or Neovim, choose a graphical executable that accepts these
arguments, or a trusted launcher outside the project that opens its own
terminal and passes the arguments through unchanged. hug studio detaches
standard input, output and error. A normal terminal-only Vim command has
no interactive terminal here. Try the command independently first.
You can also copy the location into an existing editor.

Opening the details only looks up the location. Choose **Open in …**
to start the configured program. hug studio checks the target against
the selected revision again and sends the absolute path as a literal
argument. If the file changed, reopen it and check the new location.
If the program cannot start or returns an error in the first 200 ms,
the location stays available with an error message. A successful request
cannot confirm that a window opened or detect a later failure.
A configured editor can activate its own plugins
or project settings. Check its workspace trust options before opening
unfamiliar code.

## If the button is missing

Use the copyable location and check the executable, its permissions and
the adapter name. On Windows use an executable ending in `.exe`. Batch
and command files are unsupported. Restart hug studio after changing
the environment. hug studio ignores project configuration, `PATH`,
`EDITOR` and `VISUAL` for this choice. It starts the program from the
installation directory with selected user, language and desktop session
variables. A command that needs additional environment settings may
require manual use. Closing hug studio leaves your editor running.

## Test the adapter

Use the combined environment from [the runtime checks](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_jump_runtime.py" -v
```

The [tests](../tests/test_jump_runtime.py) replace the editor configuration
and use a disposable recorder on POSIX systems. They check all six argument
lists, spaces and shell punctuation in names, rejected editor paths, stale
source, launch failures and the absence of application imports.
The recorder requires a Python path suitable for an executable shebang.
On Windows the installed tests check refusal of batch files and errors
from an invalid executable. Run `cargo test --locked jump::tests` from
`designer/` to compile a temporary native recorder with the Rust toolchain
and check literal arguments and early failure on the host OS. The
installed tests need no compiler.

## Rehearse a round trip through Vim

Use an absolute path to a trusted system Vim on POSIX. Install Playwright
and its Chromium browser in the combined test environment first.

```sh
GUIBUILDER_TEST_VIM=/usr/bin/vim GUIBUILDER_TEST_VIM_KIND=vim \
  "$CHECK/both/bin/python" -IB "$ROOT/designer/research/acceptance/test_vim.py" -v
```

To check Neovim, set the path to its executable and use `nvim` for the
kind. Set `GUIBUILDER_BROWSER` to `firefox` or `webkit` for the additional
Playwright engines. The [rehearsal](../research/acceptance/test_vim.py)
uses a temporary home and a test-only launcher with configuration,
plugins, modelines and editor history disabled. The editor verifies the
cursor location, renames a Python parameter and writes the file.
hug studio must reload a clean form, refuse an outdated jump, preserve a
draft for reviewed reapplication and ask before remapping a saved label.
A broken launcher must leave the location available.

On Linux, Vim 9.2 and Neovim 0.13.0 each passed all four cases in Chromium,
Firefox and WebKit with the development wheel. Vim used silent Ex mode.
Neovim ran headlessly from verified Fedora packages in a temporary directory.
Graphical launches and native desktop integration need separate checks.

The [five-case Vim rehearsal](../research/acceptance/vim.md) adds a
board heading edited in two places. It records the new line number,
the rejected save and the final Python diff after reopening the page.

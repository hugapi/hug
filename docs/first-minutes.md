# Your first fifteen minutes with Hug

See the [Linux alpha scope and shipping walkthrough](alpha.md) for the staged build and platform limits.

Start in a folder containing a trusted [wheelhouse](installation.md)
named `wheelhouse`. The first three commands after you write the function
need only the core wheel. On Linux with CPython 3.12, run

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[dev]==3.0.0a3"
python -m pip check
hug --build-id
mkdir hello
cd hello
```

For the complete desktop, browser, Studio and MCP walkthrough, use
`"hug[app,studio,mcp]==3.0.0a3"` in the install command above. If you
already started with core, you can add those features later from `hello`

```sh
python -m pip install --no-index --find-links=../wheelhouse --only-binary=:all: "hug[app,studio,mcp]==3.0.0a3"
python -m pip check
```

If pip cannot find an extra, check the [list of required wheels](installation.md#add-just-the-features-you-use).
You can continue with the CLI and `hug web --html greet` on core.

## Write the function

Save this as `file.py` in `hello`. You don't need a project generator,
a stub file or a decorator.

```python
def greet(name: str, excited: bool = False):
    return f"Hello, {name}" + ("!" if excited else ".")
```

```sh
hug inspect greet
hug run greet Timothy
hug run greet Timothy --excited
```

Inspection reads the signature without importing the file. Expect
`Hello, Timothy.` then `Hello, Timothy!`. Run and the interactive hosts
load trusted Python, including any top-level code. If Hug finds two
functions named `greet`, use `file.py:greet` as the target.

Try `hug run greet` to see the missing argument error. **Required** means
you must supply a value. A blank text box supplies the empty string, just
like `hug run greet ''`. Both can produce `Hello, .`. To reject blank or
whitespace-only names, replace the contents of the same file with the
optional version below, then retry. Keep the original for the walkthrough.

```python
from typing import Annotated
import hug


def greet(name: Annotated[str, hug.NonEmpty()], excited: bool = False):
    return f"Hello, {name}" + ("!" if excited else ".")
```

For a misspelled option like `--exited`, use `hug run greet --help`.
This imports the module and runs top-level code without calling `greet`.
Use `hug inspect greet` to check the parameters without importing the file.
The switch is `--excited`. Omit it for false.

## Try the same inputs

Run one command at a time from `hello`.

- `hug tui greet` opens the [terminal](terminal.md). Press Tab to highlight
  **Name**, then Enter to edit. Type `Timothy` and press Enter. Focus moves
  to **Excited**. Press Enter to check it and Enter again on **Greet**.
  Look for `Hello, Timothy!`. Press q to quit.
- `hug ui greet` opens a desktop form. Enter `Timothy`, select **Greet**,
  then check **Excited** and submit again. The name stays in the form.
  Close the window.
- `hug web greet` opens the browser. If needed, open the printed private
  link on this computer. Keep it private. Tab to **Name**, type `Timothy`,
  Tab to **Excited**, press Space, then Tab to **Greet** and press Enter.
  Stop the server with Ctrl+C.
- `hug serve greet` prints a loopback address. In another terminal set
  `base` to that address including its trailing slash. Use the commands
  below. The first request describes the endpoint. The second calls it
  and returns the JSON string `"Hello, Timothy!"`. Sending `"yes"` in
  place of `true` returns HTTP 400. Stop the server with Ctrl+C.

```sh
curl "${base}openapi.json"
curl --json '{"name":"Timothy","excited":true}' "${base}greet"
```

- `hug mcp greet --preview` lists the selected function without importing
  it. Have an [MCP client](mcp.md) launch `hug mcp greet` in this directory.
  In a terminal this command waits silently for protocol messages. Use
  Ctrl+C to exit. In the client list tools, then call `greet` with the
  same JSON object. Check the structured result for
  `{"result":"Hello, Timothy!"}`.
- `hug design greet` opens Studio. Change **Label for name** to
  `Your name`. Choose **Review changes**, inspect the diff, then **Save
  changes**. The preview uses sample inputs. **Run app** executes Python.
  Close Studio and run `hug ui greet` again. The new label comes from
  `file.hug.toml`. The Python argument is still `name`.

## Explore an installed library

```sh
hug ui stdlib
```

Search for `math`, select it, then search for `sqrt`. Choose **sqrt**,
enter `81` in **x** and select **Run**. Look for `9.0`. Browsing reads
descriptions. Run imports the module and executes Python on your computer.
Some entries are read-only. Close the window to return to your shell.

For a second exercise with an installed library, try the
[image and object walkthrough](objects.md).

## Extend it

Replace the original in `file.py` and try `hug run greet Timothy --prefix
Welcome`. You should see `Welcome, Timothy.`. Existing calls keep working.

```python
def greet(name: str, excited: bool = False, *, prefix: str = "Hello"):
    return f"{prefix}, {name}" + ("!" if excited else ".")
```

## Repeat the walkthrough from a source checkout

The Linux verification driver needs the system Python with GI and AT-SPI,
virtual KWin, D-Bus, Spectacle, Konsole, tmux, Chromium and a separate
Python with Playwright. These are test tools. The greeting uses none of them
as Python dependencies. From the checkout use a fresh output directory name.

```sh
/usr/bin/python3 -IB tools/check_first_minutes.py /path/to/.venv/bin/hug screenshots \
    --browser-python /path/to/playwright/bin/python --chrome /path/to/chrome
```

The driver creates a private desktop and an empty temporary project, opens
the private URL itself with `--no-open`, prints elapsed times and saves PNGs.
Times end at the first observed control, result, schema or tool list.
Inspect the images separately for rendering issues. Browser timing excludes
launching Chromium. Terminal timing includes starting tmux.

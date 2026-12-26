# Hug 3 · offline quickstart

Extract the kit. Open a terminal in its empty `project` directory with the
prepared Python environment active. Keep `wheelhouse` beside `project`.

```sh
python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre hug
hug --version
```

The default `hug ui` opens a desktop window. For this path you need a
display and the native extra. Place matching PySide6 Essentials and
shiboken6 wheels for your platform in `wheelhouse`. Install the extra
from `project`.

```sh
python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre "hug[native]"
```

With just the base wheel, use the `--web` commands below. They run
locally in your browser without Qt.

Hug uses ordinary public Python functions. Save this example in `clock.py`
if you want to try it. A parameter without a default is required.
Type annotations describe the expected inputs. The function still works
directly in Python.

```python
def minutes(hours: int, extra: int = 0):
    """Convert hours and extra minutes to minutes."""
    return hours * 60 + extra
```

| Goal | Example |
| --- | --- |
| Explore local help | `hug --help` or `hug ui --help` |
| Locate and describe a function | `hug list` and `hug inspect minutes` |
| See accepted arguments | `hug run minutes --help` |
| Run a command | `hug run minutes 2 --extra 5` |
| Open a desktop form | `hug ui minutes` |
| Open a browser form | `hug ui --web minutes` |
| Accept JSON locally | `hug serve minutes` |
| Run a file with registered routes | `hug dev app.py` |

The command returns 125. If more than one file defines your function,
use `clock.py:minutes` as the target. Use only trusted code for commands
that import Python, including `hug run minutes --help`. Servers print
their local address. To pick up edits, close the desktop window or
stop the server with Ctrl+C and run the command again.
With the JSON server running, send
`{"hours":2,"extra":5}` as an application/json POST to `/minutes`
at its printed address. See `/openapi.json` for the request schema.

A switch can use `enabled: bool = False`. Pass `--enabled` by itself to
turn it on. Limit choices with `typing.Literal["one", "two"]`. Use
fictional inputs throughout.

## Link to the same calculation

Keep `clock.py` as it is. Save this beside it as `app.py`.

```python
from clock import minutes

import hug


@hug.page("/")
def home():
    return hug.link("Clock", "/clock")


@hug.page("/clock")
def calculator():
    return hug.form(minutes)
```

Run `hug ui app.py` or `hug ui --web app.py` and follow **Clock**.
Enter 2 hours and 5 extra minutes. Check that the result is still 125.
Use `hug dev app.py` to reload after edits or include other web routes.
To explore the pieces in a Python shell, run `import hug`, then `help(hug.link)`,
`help(hug.page)` or `help(hug.form)`.

# Hug 3 · offline quickstart

Extract the kit. Open a terminal in its empty `project` directory with the
prepared Python environment active. Keep `wheelhouse` beside `project`.

```sh
python -m pip install --no-index --find-links ../wheelhouse --only-binary=:all: --pre hug
hug --version
```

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
| Open a browser form | `hug ui minutes` |
| Accept JSON locally | `hug serve minutes` |
| Run a file with registered routes | `hug dev app.py` |

If more than one file defines your function, use `clock.py:minutes` as
the target. Servers print their local address. Use Ctrl+C to stop them
and restart after edits. With the JSON server running, send
`{"hours":2,"extra":5}` as an application/json POST to `/minutes`
at its printed address. See `/openapi.json` for the request schema.

For an authored site, explore `help(hug.ui)`, `help(hug.page)` and
`help(hug.html)` after `import hug` in a Python shell. Only use trusted
literal HTML with `hug.html`. Use fictional inputs throughout.

A switch can use `enabled: bool = False`. Limit values with
`typing.Literal["one", "two"]`. In an authored site,
`hug.ui("/clock")(minutes)` and `hug.post("/minutes")(minutes)` can
register an imported function. A home page can link to the form.

```python
import hug
from clock import minutes

hug.ui("/clock")(minutes)


@hug.page("/")
def home():
    return hug.html('<a href="/clock">Clock</a>')
```

# Python scripts and FastAPI · offline quickstart

Use your prepared environment and local wheel directory. Work in a fresh
folder. Keep requests on loopback and use fictional data.

```sh
python -m pip install --no-index --find-links WHEELS --only-binary=:all: fastapi==0.168.4 uvicorn==0.58.0
```

Save an ordinary function in `clock.py`. It runs independently of the adapters.

```python
def minutes(hours: int, extra: int = 0):
    """Convert hours and extra minutes to minutes."""
    return hours * 60 + extra
```

For a command, save this in `command.py`. Try `python command.py --help`
and `python command.py 2 --extra 5`. Explore `help(argparse)` after
`import argparse`. A switch can use `action="store_true"`. Limit values
with `choices=["one", "two"]`.

```python
import argparse
from clock import minutes

parser = argparse.ArgumentParser()
parser.add_argument("hours", type=int)
parser.add_argument("--extra", type=int, default=0)
print(minutes(**vars(parser.parse_args())))
```

For web interfaces, save the parts you need in `web.py`. FastAPI reads
ordinary typed arguments from query parameters. A dataclass can describe
a JSON request body. Fields can use `typing.Literal["one", "two"]`.

```python
from dataclasses import dataclass
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from clock import minutes

app = FastAPI()


@dataclass
class Duration:
    hours: int
    extra: int = 0


@app.post("/minutes")
def convert(data: Duration):
    return minutes(**vars(data))


@app.get("/", response_class=HTMLResponse)
def home():
    return '<a href="/clock">Clock</a>'


@app.get("/clock", response_class=HTMLResponse)
def clock():
    return """<form action="/answer">
    <label>Hours <input type="number" name="hours" required></label>
    <label>Extra <input type="number" name="extra" value="0"></label>
    <button>Convert</button></form>"""


@app.get("/answer")
def answer(hours: int, extra: int = 0):
    return minutes(hours, extra)
```

Start `python -m uvicorn web:app --host 127.0.0.1`. Open the printed address
or send `{"hours":2,"extra":5}` as an application/json POST to `/minutes`.
See `/openapi.json` for the schema. Use Ctrl+C and restart after edits.
Use `type="checkbox"` for a switch and `<select>` with `<option>` for
choices. Keep HTML literal. Query forms are for read-only public values.

# Troubleshooting Hug commands

Start in the directory containing your file. Use `hug --version` to identify
the native executable and `hug --help` to see its commands. The
[command reference](commands.md) includes a working `file.py` and `timer.py`.

## Hug cannot find my function

Run `hug list file.py` first. Check spelling, the leading underscore
convention and any `__all__` list. Automatic interfaces need a public
module-level function. A method on a class is a different target. Try a
small public function that calls it.

- **Ambiguous function** means several declarations match. Copy the
  file-and-name form from the diagnostic, such as
  `hug run file.py:calculate_shipping 10`.
- **Cannot establish a complete index** means another file prevented a
  reliable search. Run `hug check` on the reported filename. To continue
  in the meantime, use `hug inspect file.py:calculate_shipping`.
- **Choose a function** in a noninteractive UI launch means Hug needs
  a specific target. Supply `hug web --no-open file.py:calculate_shipping`.

## I wanted a form but got the application

Use `hug ui file.py:calculate_shipping` for the function alone. For the
same form in a browser use `hug web file.py:calculate_shipping`.
A bare filename can open the whole registered application even when
`__all__` lists just one helper. That list controls function discovery.
The page decorator registers a route independently.

If your app starts on a fixed route such as `/review`, run
`hug ui --page /review app.py`. Add `--sign-in` when the page requires
an actor. For indirect registrations the launcher cannot recognize from
source, request the application explicitly with `hug ui --native app.py`.

## A record form is missing or fails at startup

Run `hug check --strict journal.py` in the project directory. It reads the
source without importing your module or calling a factory. A directory can
still open with other working forms. Try the missing function directly with
`hug ui journal.py:create` once you trust the code.

- `HUG-RECORD-005` points to a timestamp default. For a fresh UTC value
  each time Python constructs a record, use the declaration below. Calling
  `datetime.now(UTC)` directly in a class body freezes the time at import.
- `HUG-RECORD-006` points to a mismatched literal default. For example,
  replace `minutes: int = "10"` with `minutes: int = 10`.
- `HUG-RECORD-007` means a choice contains a non-string literal. For
  automatic choices use strings such as `Literal["Bench", "Lathe"]`.

```python
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class Entry:
    title: str
    added: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))
```

If a correction fails while preparing a page, check that `from_row` maps
each editable input to a displayed column. Display the identity and revision
columns too. Keep them separate from the editable fields.

If startup reports a collection schema change, stop writes. Preserve the
original database and its sidecar files. Follow the [migration exercise](workshop-progression.md)
to check a backup and review changes on a copy. Startup does no automatic
migration. A collection first used after launch can detect the change later.

## The form opens but the table says “Could not read entries”

Check the terminal running `hug ui .` or `hug web .`. A linked reader
can be the first operation to touch SQLite. If the terminal reports
**Collection schema changed**, refreshing cannot fix the mismatch. Stop
all writers. A previous save to another collection may already have
completed. Inspect the stored outcome before making another change.

For a rehearsal, use the fictional [workshop](workshop-progression.md)
after saving one task. From the folder with the **original** trusted
`file.py` and `workshop.sqlite3`, create a private copy. The Python commands
below import the application. Check that it does no work on import.

```sh
trial="$(mktemp -d)"
python -B - "$trial" <<'PY'
import sys
from pathlib import Path
import hug
import file

original = hug.store.sqlite("workshop.sqlite3")
copy = Path(sys.argv[1]) / "workshop.sqlite3"
original.backup(copy, verify=(file._tasks,))
print("Verified copy in", copy.parent)
PY
```

Proceed only if verification succeeded. Run `cp file.py "$trial/" && cd "$trial"`.
Add `tag: str = ""` at the end of `Task` in the copy.
Keep the relative database path. In a fresh interpreter inspect the plan.

```sh
python -B -c 'import file; print(file._tasks.plan_migration())'
```

Expect `Migration(fields=('tag',), records=1)`. If the count, field or
default is unexpected, stop. For this change only, explicitly approve
checking the record rules and migrating the copy with another fresh backup.

```sh
python -B -c 'import file; print(file._tasks.migrate(backup="before-tag.sqlite3", check_requirements=True))'
hug ui .
```

Confirm the old title and timestamp, then check the new field. The original
project remains intact. Databases with several collections need all their
matching declarations for verification. See [supported changes](2.-message-board.md#add-a-field-to-an-existing-collection).
If the terminal reports **Collection storage is incomplete**, stop writes
and compare with a verified backup before considering any migration.

## I have no desktop display

Use `hug web --no-open file.py:calculate_shipping` for a form or
`hug web --no-open app.py` for a page application with a root route.
Open the printed URL on the same machine. To edit the project without
desktop support, use `hug design --web --no-open .` with the matching [hug studio](designer.md)
wheel. Keep the editor URL private.

## Inspection works but execution fails

Source inspection works without Python. Execution requires the matching
Hug package in the selected interpreter. Check the interpreter in the
error message. Hug checks `HUG_PYTHON` first, then the active virtual
environment, then Python beside the Hug executable.

From the activated environment, check the interpreter and installed version.

```sh
python -I -c "import sys, importlib.metadata as m; print(sys.executable, m.version('hug'))"
```

If `HUG_PYTHON` points elsewhere, clear it or set it to the full path
printed above. Install the matching wheel in the chosen environment.
The Python package version may spell a prerelease like `3.0.0a3` while
the executable uses `3.0.0-alpha.3`.

For a script with inline requirements, inspect the script metadata with
`hug inspect file.py:calculate_shipping`. Check the selected Python version
and install reviewed dependencies in that environment. Hug verifies the
declarations and leaves installation to you.

## A decorator changed the inputs

`hug inspect shipping` reads the Python source. On trusted code, try
`hug run shipping --help` to see what the loaded function accepts. For
example, `Runtime signature differs from source. input 1: float -> str`
means the first public input now accepts text. If the decorator only
forwards arguments, put `@functools.wraps(function)` on its inner
function. If the change is intentional, a typed wrapper can make the
new interface visible in source.

For a decorated function, `run`, `ui` and `serve` compare public inputs
before accepting a command or starting the server. The warning uses
positions to describe name, binding, known type and requiredness changes.
It omits names, defaults and choice values. An unresolved source type
or an oversized signature can limit the comparison. Always review the
live help when a decorator changes how arguments are interpreted.

## I registered a function and the old command fails

Use `hug inspect --runtime timer.py` to see the registered names and paths.
This imports the module. A `@hug.cli()` registration is selected with
`hug run timer.py seconds 2`. For a registered UI or route run
`hug dev timer.py` and open the declared path. The printed server origin
can return 404 when the app declares no home page.

## Can a float parameter default to an integer?

Yes. With `def quote(weight: float = 2)`, omitting the argument in Python,
the CLI or JSON keeps Python's integer `2`. Typing `--weight 2`, sending
`{"weight": 2}` or submitting the prefilled numeric form passes the float
`2.0`. Use `2.0` as the default if the function needs a float in every case.

Integer defaults must fit a signed 64-bit integer and convert exactly to
a float. For example, `9007199254740993` would lose one when submitted
as a float. Use an integer parameter when exact whole numbers matter.
Booleans are rejected as numeric defaults.

## Two registrations conflict

For literal routes, `hug check app.py` points to both declarations without
importing the application. When the route comes from a function or setting,
run `hug check --runtime app.py` on trusted code. This imports the app.
The first conflicting registration stops the import.

`HUG-ROUTE-001` identifies a duplicate method and path or overlapping
route patterns. A page or registered form uses both GET and POST.
`HUG-CLI-001` identifies a repeated command name. The runtime check
points to both lines in the selected file without printing computed
names or paths. With `--json`, the earlier location is in `related`.
If an imported module fails, check that file separately.

## My home page works but the form link gives 404

Run `hug check app.py` before starting the site. If you see
`HUG-BINDING-001`, a call like `hug.ui("/calculator")` produced a decorator
and discarded it. The app still has no form at that path. Apply the
decorator to your imported function with a second pair of parentheses.

```python
import hug
from file import calculate_shipping

hug.ui("/calculator")(calculate_shipping)
```

If the function lives in this file, you can instead put
`@hug.ui("/calculator")` directly above its definition. Keep your link's
`href` equal to `/calculator`. For trusted code, `hug inspect --runtime app.py`
shows which routes were actually registered. A runtime check alone can't
see a decorator you discarded.

## My form uses a function from another file

Suppose `actions.py` defines `def send(email: str, text: str)`. In a neighboring
`app.py`, use `from actions import send` and
`hug.form(send, clear_on_success=["text"], focus_on_success="text")`.
Save both files and run `hug check app.py`. Hug reads the public parameters
without importing either module. If you rename `text` to `message`,
`HUG-FORM-001` points to each stale option and suggests the available names.
The related location identifies the import. Update both options and rerun
the check.

`HUG-FORM-002` means the checker needs more information. A saved, standalone
app can use a direct import from one adjacent Python file, including an
alias. Decorated targets, shadowed names, package imports, symlinks and
computed fields can remain unresolved. Hug checks at most 64 relevant
neighbors and 16 MiB of sibling files in total. Unsaved editor checks
stay within the supplied buffer. Check actual behavior in the generated
form when running a trusted app.

## Send JSON from Python

An address bar sends a GET. To try a POST, leave
`hug serve calculate_shipping` running. In another terminal start
`python -I`. Replace `PORT` below with the number printed after
`127.0.0.1:` and paste the lines at the Python prompt.

```python
from urllib.request import Request, urlopen

url = "http://127.0.0.1:PORT/calculate-shipping"
headers = {"Content-Type": "application/json"}
request = Request(url, b'{"weight":10}', headers)
print(urlopen(request, timeout=5).read().decode())
```

The [shipping example](1.-first-steps.md) prints `12.5`. Type `exit()`
to leave Python. To stop the server, press Ctrl+C in the first terminal.

## The file picker is disabled

A source preview cannot select or submit files. Stop it with Ctrl+C.
For the [line counter](file-input.md), run `hug check --strict file.py`
and then `hug web count_lines` on trusted code. A file input needs a
standalone form. For `HUG-FILE-001` or `HUG-FILE-002`, follow the
[file declaration checks](file-input.md#check-the-declaration-before-opening-the-form).
Choose the file again after correcting any input.

## A value was rejected

Run `hug run calculate_shipping --help` to see the live parameter names.
A defaulted boolean uses `--international` or `--no-international`.
For an unsupported parameter, add a typed wrapper around the existing
function. Use `hug check --runtime timer.py` to validate a trusted app.

For a decimal weight, enter `1.25` without units. The browser form asks for
a decimal keyboard and sends the typed text to Hug. If you enter `1,25`,
the form keeps the comma so you can correct it. Hug rejects the value
before calling the calculator. For an integer field use whole digits,
such as `12`.

For JSON, start `hug serve calculate_shipping` and read `/openapi.json`.
Send one JSON object to the POST path with `Content-Type: application/json`.

| Symptom | Next check |
| --- | --- |
| 400 | Read the field, code and message in the error response when present. Send a number like `10` for weight. Put POST inputs in the body and remove duplicate query values. |
| 403 | Use the exact printed local origin. For an expired form, reload and check whether you still have permission to act. |
| 404 or 405 | Check the path and HTTP method. A browser address bar sends GET. The generated API expects POST at `/calculate-shipping`. |
| 413 | Reduce the request body to at most 64 KiB. |
| 415 | Set the JSON content type explicitly. |
| 503 | The worker may be at capacity. Read the response and check the outcome before resubmitting any write. |
| Connection lost or 500 | Check the terminal and the actual saved state. A missing response does not establish whether a write committed. |

## The app stopped responding after a save

`hug dev` watches your app and follows ordinary top-level imports through
local UTF-8 Python modules. If `app.py` imports `calculate_shipping` from
`file.py`, editing either file reloads the app. A syntax error keeps the
old version offline. Fix the error and save again. Missing files can be
restored without touching the entry file.

Hug checks likely local paths, including package initializers, even if
Python ultimately resolves an import elsewhere. Keep watched files and
directories free of symbolic links. A single app can watch up to 1,024
candidate paths and 16 MiB of local Python source. Restart for changes to
dynamic imports, imports inside functions or conditionals, installed
packages or data loaded at startup.

After a restart, open a
fresh form so the session belongs to the new worker. For a busy worker,
[local profiling](profile.md) can show how many responses returned 503.

During reload on Unix, Hug can answer with a temporary 503 explaining that
the request did not run. On Windows you may see a connection error while
the port reopens. If the connection ends without a response, check the
saved state before submitting again.

## My test found no examples

A docstring summary alone supplies no test. Add a `>>>` call and the expected
output in the docstring. For `hug test calculate_shipping --interfaces`,
check that `file.calculate_shipping.hug.json` sits beside `file.py` and
contains explicit [interface cases](fixtures.md). An ordinary doctest
failure and a missing example have different exit statuses.

## Strict review failed on an unchanged file

`hug check --strict` counts unresolved findings. Inspect the correction
in the JSON report. `hug diff --strict` also flags incomplete comparisons
such as a hidden optional default. Compare two source descriptions for
the same target or two runtime exports with matching scope. Review the
unknowns in code before deciding how to proceed. See [runtime diffs](runtime-diff.md).

## The docs are stale or the export already exists

Use `hug docs . --explain` to check which directory and modules supply
the site. A failed preview rebuild retains the previous completed pages.
Read the terminal error, make the correction and refresh. For an export
choose a fresh directory such as `hug docs . --build site-next`. Hug
refuses to replace an existing destination.

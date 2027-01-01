# Build and use a Hug extension

An extension is a Python distribution with a small manifest. A command
group, a type and a decorator can ship together or separately. Hug reads
the installed declarations before loading any of their Python targets.
Official packages such as `hug-tasks` use the same entry point group and
public APIs as your own wheel.

## Measure a function

Start in an empty folder with the [Hug 3 development wheel](installation.md)
installed in a disposable environment. For the build below also install
`build`, `setuptools>=77` and `wheel` in that environment.

```sh
hug extensions new meter_demo
```

The scaffold uses the same name for the package and its first decorator.
Choose a lowercase Python identifier starting with a letter and ending in a
letter or digit. Before creating a directory, Hug checks for Python keywords,
standard library names, Hug API names and conflicts with installed extension
packages, distributions and aliases, including disabled extensions.

Open `meter_demo/pyproject.toml`. The distribution name is `meter-demo`.
Its `hug.extensions` entry points to the importable package `meter_demo`.
The package data includes `hug-extension.json` and `py.typed`. Keep the
generated manifest. Its decorator declaration is equivalent to this JSON.

```json
{
  "api": [1, 1],
  "hooks": [
    {"kind": "decorator", "name": "meter_demo", "target": "meter_demo:decorate"}
  ]
}
```

The interval includes both endpoints and refers to the extension API.
This host accepts versions 1 and 2. The sample uses version 1. A package
that requires `validate_call` must declare `"api": [2, 2]`. Hosts check for
an overlap before importing a target.
Use Python package dependencies to constrain compatible Hug releases.
Keep targets inside the advertised package. Avoid duplicate JSON fields,
reserved names and aliases claimed by other wheels.

Replace `meter_demo/meter_demo/__init__.py` with the following.

```python
import hug


def measure(completed, total):
    fraction = completed / total
    hug.progress(fraction, "Processing a partition")
    return format(fraction, ".0%")


def decorate():
    def mark(function):
        function.measure = measure
        return function

    return mark
```

The decorator adds a helper to the original function. Calling the helper
sends a fraction to the current execution host and returns a label the
application may choose to display. Leave the host's execution context in
place. Replacing it inside a decorator can hide cancellation or divert
events away from the worker.

Build and install the wheel. Run the application from a separate folder
so it can only see the installed package.

```sh
python -m build --no-isolation meter_demo
python -m pip install --no-index meter_demo/dist/meter_demo-0.1.0-py3-none-any.whl
mkdir application
cd application
hug extensions
hug extensions inspect meter-demo
hug extensions check
hug extensions stubs
```

Create `app.py` in the application folder.

```python
import hug


@hug.meter_demo()
def double(number: int) -> str:
    result = 0
    history = []
    for step in range(1, 3):
        result += number
        history.append(double.measure(step, 2))
    return " ".join(history) + " = " + str(result)
```

```sh
hug extensions inspect meter-demo --source app.py
hug run double 21
```

The first command identifies the decorated function without importing it.
The second runs trusted code and returns `50% 100% = 42`. The same text
can be returned through a form or an HTTP operation. It is a summary.
A subscribed [MCP client](mcp.md) can also receive increasing progress
fractions during a call. Use `hug.progress(items)` for a sized iterable
when each item represents one unit of work. Unsized iterables report
completion at exhaustion. Hug checks cancellation before pulling each
item and again before yielding it to the caller. A source already blocked
inside `next()` must use its own timeout or check cancellation itself.
Avoid secrets in progress messages.

## Run the same function as a task

Install matching local development wheels with
`python -m pip install --no-index --find-links WHEELHOUSE 'hug[dev,tasks]'`.
Use the path to your wheel folder in place of `WHEELHOUSE`. `hug[tasks]`
alone brings the core and no `hug` program. See [work later](shared-core.md#do-work-later). Use `hug[all]` or `hug[everything]` only when the
other optional dependencies are available too.

Add the following to the application's `pyproject.toml`.

```toml
[tool.hug.extensions]
enabled = ["hug-tasks"]
```

The explicit decorator lookup already selects `meter-demo`. The enabled
list allows the installed task commands to run. In this example the task
worker discovers the public function in `app.py` without another decorator.

```sh
hug task double 21 --enqueue
hug worker . --once
hug tasks list
```

Use the returned ID in `hug tasks logs ID`. Expect progress fractions
0.5 and 1 followed by completion. The local SQLite file in
`.hug-tasks` contains plaintext inputs and results. Use a private working
directory per principal. The foreground worker exits after this drain.
For explicit registration place `@hug.task()` above `@hug.meter_demo()`.
The ordinary Python call remains synchronous. With the explicit task
decorator in place, `hug.submit(double, 21)` returns a future and starts
a local worker. Only declare a task repeatable when it is safe
to repeat interrupted work. Investigate uncertain writes before retrying.

An extension that dispatches trusted Python calls can check their argument
shape with `hug.extensions.validate_call(fn, *args, **kwargs)`. This uses
the same argument aliases, directives and composed inputs as local calls.
For ordered adapter fields, first use `hug.extensions.bind_inputs(fn, values)`.
Perform runtime inspection only after selecting trusted code. The worker
still calls `hug.extensions.invoke` for conversion, policy and execution.
Both helpers reject file upload markers on queued inputs. For a core
`hug.local` task, hug-tasks calls `hug.extensions.check_call_policy(fn)`
before the core binds the stored JSON and runs the function. The policy
check alone does not validate arguments or run the function.

## Inspect, disable and remove

- `hug extensions` and `hug extensions list` show available hooks.
  `check` reports collisions and incompatible declarations. A re-export
  may still need verification at runtime.
- `hug extensions stubs` prints alias imports for editors. Regenerate
  shell suggestions with `hug extensions completion bash` after changing
  the selection. Review generated shell code before sourcing it.
- Before disabling the wheel, remove `@hug.meter_demo()` and replace
  `double.measure(step, 2)` with `format(step / 2, ".0%")` in the example.
  This keeps the labels but stops sending progress to the host.
- Add `disabled = ["meter-demo"]` to the same table. Disable wins over
  enable. On the next run, `hug.meter_demo` is unavailable. An app that
  still references it at import time will fail to load. A changed selection
  invalidates reviewed disposable test cases. An explicit Python import
  still runs ordinary trusted code.
- To retire the package, run `python -m pip uninstall meter-demo` and remove obsolete
  configuration entries. Restart long-running processes to release loaded
  code. If a distribution is missing, check that pip and Hug use the same
  environment.

For configuration, interface and backend hooks, see the
[service client guide](use.md). Project only public fields into rendered
views and progress summaries. Check permissions
again at the operation that reads data or changes state.

## Hosting a protocol

The optional GraphQL wheel (see `extensions/graphql/README.md`) pairs a group
and a protocol hook. The latter accepts command arguments and a mode from
`hug serve --interface NAME` or `hug dev --interface NAME`. A transport hook
contributes a capitalized constructor under hug.use. Resolve conflicts before
import. The independent tests in `tests/test_protocol_hooks.py`
exercise public discovery, private provider scopes, record fields, an ASGI
mount and typed response binding without importing the GraphQL package.

In a fresh disposable environment with the development Hug wheel, build,
setuptools and wheel, run `python -I tools/check_protocol.py`. It builds a
community line protocol, checks inert preview, invokes it through a typed
client and a generic server command, then removes the wheel.

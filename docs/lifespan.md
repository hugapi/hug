# Start and stop resources with an application

Use a worker lifespan when a registered application needs a resource
shared by requests. Here is a small example in `app.py`. It loads a
local rate table once and clears the in-memory data when the worker stops.

```python
import json
from pathlib import Path

import hug


rates = {}


@hug.lifespan
def load_rates():
    with Path(__file__).with_name("rates.json").open(encoding="utf-8") as source:
        rates.update(json.load(source))
    try:
        yield
    finally:
        rates.clear()


@hug.get("/rate")
def rate(country: str):
    return rates.get(country)
```

Put `{"CA": 450, "US": 125}` in `rates.json` beside the app.
Run `hug dev app.py` and open `/rate?country=CA` on the printed local
address. Expect 450. To refresh the rates after editing the JSON, restart
the command. The [source watcher](troubleshooting.md#the-app-stopped-responding-after-a-save)
tracks local Python imports and ignores JSON data. Treat shared data as read-only while serving.

## What runs and when

- Place `@hug.lifespan` on a zero-argument generator in the app module.
  Acquire resources before a single bare `yield` and release them in
  `finally`. Use a context manager or an exit stack to unwind partial
  setup if a later acquisition can fail before the yield.
- `hug dev`, `hug profile` and `hug start` enter these scopes in declaration order
  before advertising a working server. A startup failure unwinds scopes
  already entered, in reverse order. A normal shutdown or reload closes
  them in the same reverse order. Imported modules do not register their
  own hooks in the importing application.
- An async generator can await setup and cleanup. When any hook is async,
  all hooks run in one task on the worker's asyncio loop. Async handlers
  run in separate tasks on that loop. Keep sync setup short and never
  assume a task-local value will appear in a request.
- Use a [request provider](providers.md) for an individual caller's permissions, a
  transaction or a connection borrowed from a pool. Never store the
  current user or per-request data in a shared worker resource.
- `hug inspect --runtime app.py` reports the number of registered scopes.
  It imports the app, as does `hug check --runtime app.py`. Neither
  enters a scope. Standalone function commands and CLI invocations do not
  enter application lifespans. Keep ordinary Python calls independent
  of the server, passing explicit arguments when needed.

A crash or a forced stop can interrupt cleanup. On reload, the development
supervisor gives the old worker two seconds in total, including the
[one-second window for HTTP connections to finish](drain.md). Use durable
storage for changes that must survive an interruption.

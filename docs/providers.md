# Give a handler a private request resource

A request provider is a function you choose when registering a route.
It takes one request and supplies a private keyword argument. The caller
can supply `weight` here. Only the application can lend out a rate.

Save this as `app.py`.

```python
import asyncio
from contextlib import asynccontextmanager

import hug


@asynccontextmanager
async def borrow_rate(request):
    async with slots:
        yield 1.25


@hug.lifespan
async def start():
    global slots
    slots = asyncio.Semaphore(4)
    yield


@hug.post("/quote", provide={"_rate": borrow_rate})
async def quote(weight: float, *, _rate):
    return weight * _rate
```

Run `hug dev app.py`. POST the JSON body `{"weight":10}` to `/quote` on
the printed address to get 12.5. Adding `"_rate":0` gives a 400 response
before acquisition. In Python you can still call
`await quote(10, _rate=1.25)` with your own value.

The [worker lifespan](lifespan.md) creates four permits per worker.
Each accepted request borrows one until its result has been projected
or the handler exits with an exception. In practice you might borrow a
database connection from a pool here. Avoid blocking the event loop.

## Choosing a provider

- Use a plain function to return a value. Use a `contextlib.contextmanager`
  for a synchronous resource. Hug enters and exits it on a blocking thread.
- An async JSON route or [stream](streams.md) can also use an `async def` provider or an
  `asynccontextmanager`. List synchronous providers first. This keeps
  blocking acquisition off the worker's event loop. The asynchronous
  providers, handler and async cleanup share one task. Component pages
  currently accept only a synchronous `_actor` identity function.
- Hug acquires in mapping order and releases in reverse order, including
  after a later provider fails. Use `finally` for cleanup. A disconnect
  can cancel async work. A forced process exit can interrupt cleanup.
- For identity, verify `request.authorization` in application code.
  A header may be missing or untrusted. Raise `PermissionError` to deny
  the operation. Never return credentials or put them in logs.
  A private name keeps the argument out of public inputs. It grants
  no permissions. See the [issue tracker](https://github.com/hugapi/hug/tree/codex/hug-3/examples/issues)
  for a local example.

Run `hug check --runtime app.py` on trusted code to check the bindings.
It imports the module without calling these providers or starting the app.

## Protect a standalone form

Reuse the same synchronous identity function as a component page.
Here the application supplies `identify(request)` and `can_quote`.

```python
@hug.ui("/quote", provide={"_actor": identify})
def quote(weight: float, *, _actor):
    if not can_quote(_actor, weight):
        raise PermissionError
    return weight * 1.25
```

Return a stable, nonempty account name from `identify` after verifying
access to the form. Raise `PermissionError` to deny access. Never return
a credential. The form accepts one provider named `_actor`. The caller
cannot fill that argument. The handler still owns any checks that depend
on the submitted values.

A GET checks identity before showing any fields. After verifying the form
token, a POST checks identity again, including on validation failures.
A different account cannot submit the earlier form. Opening the form as
that account rotates the token. A denial returns 403 without a draft or
result. An already rendered page can remain visible until the next request.
Run the registered application with `hug dev app.py`. The form session
prevents cross-site submission and does not authenticate the visitor.

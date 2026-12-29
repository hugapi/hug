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

## Share a resource across a graph

A service can borrow a connection once, even when several providers need
it. Declare those relationships on the providers themselves. Here the
application owns a directory for the worker lifetime and checks access
again for every request. The two consumers see the same membership result.
Replace the fictional lookup with your own credential verification.

```python
import hug


@hug.provider(scope="application")
def directory():
    return {"Ada": "North", "Lin": "South"}


@hug.provider(scope="request", provide={"_directory": directory})
def member(request, *, _directory):
    name = request.member_from_env({"Ada": "ADA_TOKEN", "Lin": "LIN_TOKEN"})
    if name not in _directory:
        raise PermissionError
    return name


@hug.provider(provide={"_member": member, "_directory": directory})
def region(request, *, _member, _directory):
    return _directory[_member]


@hug.get("/me", provide={"_member": member, "_region": region})
def profile(*, _member, _region):
    return {"name": _member, "region": _region}
```

Set each environment variable to a different value generated with
`secrets.token_hex(32)`. Send one exact value in the Authorization header.
The example denies missing, incorrect or duplicate credentials. It makes
the access decision in `member`. Naming a parameter `_member` alone has
no effect on access.

| Scope | When the provider runs | Arguments |
| --- | --- | --- |
| `invocation` (default, including plain functions) | Once per use in the graph | Request, then declared private keywords |
| `request` | Once per request, shared by callable identity | Request, then declared private keywords |
| `application` | Once at startup per worker or test client, across selected routes | Declared private keywords only |

Application providers may depend only on other application providers.
They start after explicit lifespan hooks and close before those hooks,
including on partial startup failure. Choose resources that support
concurrent use. Never cache an actor or request data in an application
resource. A new worker or client gets a fresh cache.

Hug follows each mapping in order, acquiring dependencies first. It
rejects cycles during planning. List blocking request acquisitions before
asynchronous ones across the whole graph. For example, an async provider
can borrow a synchronous dependency. A synchronous request provider cannot
wait on an async request dependency. Put `@hug.provider(...)` above
`@contextmanager` or `@asynccontextmanager`. Cleanup runs in reverse
acquisition order, including on denial, exceptions and cancellation.
Component pages and standalone forms still require one simple synchronous
identity function.

For a test, pass `overrides={member: lambda request: "Lin"}` to the
client. The replacement skips the original provider's dependencies,
inherits its scope unless decorated, and can declare its own dependencies.
Other consumers of `directory` still acquire it. The original registration
and other clients keep their own behavior. Keep separate tests with real
access checks for each allowed user and a denied request.

For OpenAPI, declare the credential format on the route with
`security={"MemberToken": {"type": "apiKey", "in": "header", "name": "Authorization"}}`
when accepting the raw header above. Use an HTTP bearer scheme only if
your provider actually parses and verifies bearer credentials. Schema
metadata documents how a client sends credentials. The application still
checks the caller and decides what that caller may do.

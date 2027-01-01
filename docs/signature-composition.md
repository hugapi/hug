# Take an article in Python and an article number in Hug

A caller that already has an article should be able to use it. A command
can ask for a number and perform the lookup. Try this in `app.py` in an
empty directory with the development wheel installed.

```python
from dataclasses import dataclass

import hug


@dataclass
class Article:
    number: int


def load_article(article_id: int) -> Article:
    return Article(article_id)


@hug.inject(article=load_article)
def comments(article: Article) -> list[str]:
    return [f"Comment on {article.number}"]
```

```sh
hug inspect app.py:comments --json
hug check --strict app.py --json
hug run app.py comments --article-id 42
hug web --preview app.py:comments
```

Inspection shows the source signature, the dependency and the expanded
Hug signature. Compare these with `compositions` in the check report.
In the browser preview, expand **Python and Hug signatures** to see how
the article number supplies the article. Preview does no lookup. Stop it with Ctrl+C. Running trusted
code can execute imports and arbitrary I/O. The loader has no automatic
command, form, route or MCP tool of its own. A separate explicit registration
can expose a loader. Review that choice as a separate public operation.

```python
from app import Article, comments
import hug

article = Article(42)
assert comments(article) == ["Comment on 42"]
assert hug.call(comments, article_id="42") == comments(article)
```

Python rejects `comments(article_id=42)`. Add `@hug.managed()` above or below
`@hug.inject` to accept it in Python. Passing `article` by position or by name
then skips the lookup. Passing both forms is an error. Removing local only
changes Python invocation. Keep `@hug.require` and `@hug.ensure` for managed
checks. Direct calls to the ordinary function bypass adapter checks.

## Reuse a group of inputs

```python
@dataclass
class Page:
    start: int
    stop: int


def pagination(*, offset: int = 0, limit: int = 20) -> Page:
    return Page(offset, offset + limit)


@hug.inject(page=hug.bind(pagination, aliases={"offset": "start"}))
def numbers(page: Page) -> list[int]:
    return list(range(page.start, page.stop))
```

Reuse `pagination` on another operation. Run `hug run app.py numbers --start 5 --limit 2`
for 5 and 6. Public leaf aliases map from Python names. If you also supply a
prefix, it goes before the alias. Use `hug.bind` for composed aliases.

For nested groups, run these from `examples/composition`.

```sh
hug run journey.py journey --from-code 1 --to-code 2 --to-country CA
hug ui journey.py
hug web journey.py
hug tui articles.py
hug serve articles.py
hug mcp articles.py --preview
```

Run one interactive command at a time. The journey reads Portland, US to
Vancouver, CA. The two groups reuse the same async location function.
A sync handler with async dependencies returns an awaitable through
managed Python. Await that operation even when supplying both objects.

## Order and authority

The plan expands named inputs recursively. Conversion and leaf requirements
finish before any loader. Dependencies run depth first in declaration order,
once per binding. A loader may raise `hug.InputError("code", "Choose 1 or 2.")`.
The journey can point to `from_code` or `to_code`. Unexpected failures
stop execution. Completed writes remain possible. Hug never retries a
lookup. Only the final result goes through the operation's public projection.

Bind a private `_actor` on the consuming route with
`@hug.post("/comments", provide={"_actor": identify})`. A loader and
consumer can both request that provider by name. Use request-scoped
providers for shared resources and context managers for cleanup. The
provider scope encloses the consumer, including failure and cancellation.
Use the registered adapter for provider-backed operations. Never accept a
client-supplied actor or domain object. Keep authorization on the operation
so it runs even when a lookup can be skipped. A checked loader cannot be
skipped. Declare effects on the operation and review `hug inspect NAME --effects`.
The effect scope includes the loaders. Ordinary I/O remains trusted.

Use same-module loader names, named parameters and concrete return classes.
Cycles, conflicting names, generator loaders, opaque wrappers, hidden loader
policies and unsupported streams or page factories need an explicit adapter.
Spell the decorator as `@hug.inject` for import-free review. Direct
managed Python and in-process registries use trusted live declarations.
Use ordinary tests for expanded inputs because `@hug.example` binds the
raw names. Result checks that require a skipped input refuse shortcuts.
Static checks cannot prove arbitrary Python behavior. Keep the ordinary
function when another caller needs a different trust boundary.

## File and remote examples

With Pillow installed, run `hug ui resize.py:resize`. Choose a small PNG.
The file input supplies bounded bytes to a decoder, then the resize operation
works on a Pillow image. The form displays the new dimensions and a pixel.
File controls retain their existing standalone UI and web restrictions.

For a typed remote read, start the inventory API from a disposable copy
of `examples/inventory_client` with `hug serve api.py`. Set the loopback URL
printed by that process in a copy of `examples/composition/services.toml`.
In that copy run `hug run inventory.py availability --product 42`. The
loader opens `hug.use` only on submission. The static client contract in
`catalog.pyi` supplies editor types and runtime checks. Keep the endpoint
and interface under application control.

## Migration and evidence

Extract the lookup from a transport wrapper. Give it a concrete return
annotation, then bind the domain parameter. Compare the expanded schema
with the previous client contract before replacing a deployed operation.
Move shared policy to the consumer first. Keep Python object callers
unchanged. No Sigy package or separate service is needed.

The draft in the sibling HOPE checkout,
`drafts/HOPE-9999--Function-Signature-Composition.md`,
records the proposed contract. See `tests/test_composition.py`,
`tests/test_composition_interfaces.py`, `tests/test_tui_pty.py` and
`flutter/check_composition.py` for reproducible checks.

## Substitute a loader in one HTTP client

Keep the registered input names, types, preconditions and loader result
checks while replacing only a lookup for one test.

```python
import hug

app = hug.Group()


def load(limit: int = 4) -> int:
    return limit


@app.get("/value")
@hug.inject(value=load)
def value(value: int) -> int:
    return value


with hug.TestClient(app, overrides={load: lambda limit=4: 20}) as client:
    assert client.get("/value?limit=6").json() == 20
with hug.TestClient(app) as client:
    assert client.get("/value?limit=6").json() == 6
```

A substitute can be synchronous or asynchronous. It accepts the original
loader's keyword arguments or a subset. A constant substitute such as
`lambda: 20` skips unused child lookups. Public input checks, route
requirements and explicitly declared private providers remain active.
A replacement cannot introduce new required parameters. Entering
`TestClient` rejects overrides that select no active provider or loader,
including children skipped by a constant replacement. This check runs
before application resources are acquired.

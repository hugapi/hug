# GraphQL for Hug 3

This experimental wheel implements the [GraphQL Interface draft](../../../HOPE/drafts/HOPE-9999--GraphQL-Interface.md).
The matching development Hug wheel provides protocol and transport hooks.
Use a fresh Python 3.12 environment and a directory of local wheels. Neither
package needs a published release. From the Hug repository root run

```sh
export TMPDIR="$HOME/.cache/hug-graphql-build"
mkdir -p "$TMPDIR"
work=$(mktemp -d)
python -m pip install build
python -m pip wheel . --no-deps -w "$work/dist"
cp -r extensions/graphql "$work/source"
python -m build "$work/source" -o "$work/dist"
python -I tools/check_extension_boundaries.py \
  "$work/dist/hug_graphql-*.tar.gz" "$work/dist/hug_graphql-*.whl"
cd "$work"
python -m pip install --find-links dist 'hug[graphql]==3.0.0a3'
# Or install both local wheels directly
python -I -m unittest discover -s source/tests -v
cd source/examples
hug extensions check
hug graphql . --preview
hug graphql inspect inventory.py
hug graphql check .
hug graphql schema inventory.py
hug graphql diff inventory.graphql inventory.py
hug graphql inventory.py --ide
```

Open http://127.0.0.1:8000/graphql and enter the synthetic label `reader`
under Authorization. Press Ctrl+Enter or select Run operation.

```graphql
query { products(first: 2) { id name reviews { stars } } }
```

GET /ready remains a REST route. Use `hug graphql .` to serve both
examples, or select `benefit.py` for the BenefitPredict simulation. Use
`demo` with `{ benefit_plans { name providers { name } } }`. No real
accounts or patient data are involved. Replace both demonstration providers
with application-owned checks. Never treat labels as credentials.

## Discovery and hosting

Copy [the project opt-in](examples/pyproject.toml) to your project.
Installation alone does not enable CLI execution. Use
`hug extensions completion bash` for shell declarations and
`hug graphql docs` for the command guide. Preview, inspect and check read
source declarations and candidates without importing either wheel targets
or application code. They cannot verify dynamic bindings. Schema export,
diff and serving import trusted Python. Avoid top-level work. Compare SDL
against an approved snapshot. Breaking changes return nonzero. Review
changed defaults and deprecation notices even on a successful diff.

`hug serve --interface graphql inventory.py` and
`hug dev --interface graphql inventory.py` start the same loopback ASGI
server. Restart manually after edits. Only explicit REST bindings are
mounted. For an existing ASGI lifespan use

```python
import inventory
from hug.asgi import Application
from hug_graphql import schema
from hug_graphql.server import Endpoint, Limits

app = Application(
    inventory,
    host="127.0.0.1:8000",
    protocols={"/graphql": Endpoint(schema(inventory), limits=Limits(cost=200))},
)
```

A file without registrations uses Hug's implicit local candidates, including
literal exports and project ignores. Project module parts prefix inferred
names with underscores. Only annotated scalar inputs with simple constant returns, parameter returns or numeric arithmetic qualify.
Review unknown effects and explicitly classify them. One GraphQL declaration
narrows that module. Use --explicit to suppress all inference.

## Contracts and limits

Use `@hug.graphql.query()`, `.mutation()`, `.subscription()` and
`.field(Product)` or import the decorators from `hug_graphql`. The nested
resolver receives its parent first. Use `group("store_")`, `name=`,
`deprecated=` and `provide={"_actor": member}` as needed. Apply policy on
each protected field. Incompatible policies on other registrations fail
closed. Providers can be scoped to a request or invocation. Application
providers need a separate host lifetime. Queries guard managed effects.
Ordinary Python I/O remains trusted. Use `Batch` with authorization-aware
keys and an async function returning a mapping. `page` implements bounded
offset pagination from 1 to 100 items.

Annotate public data with dataclasses, enums, ID, scalar or collection
types. GraphQL list inputs become Python lists, tuples or sets according to
the annotation, including inside records. Built-in list, tuple and set
factories supply fresh empty collections when omitted. Use explicit wire
defaults for other factories. Optional annotations allow null. Give a default to distinguish
omission. A nullable argument without a default receives None when omitted. Use `schema(module, scalars={Tag: codec})` with a graphql-core
GraphQLScalarType. Private fields are excluded recursively. Expose a
purpose-specific record if some public data must remain restricted.

POST JSON with query, variables and operationName. GET never executes.
For a subscription send Accept text/event-stream and a subscription
document over POST. Each connection carries one operation. Parse next
events as JSON and close the connection to cancel. No WebSockets, replay,
resume, multiplexing or browser EventSource GET. The editor handles JSON
operations. Both --ide and --introspection default off. Limits default to
64 KiB input, depth 12, 500 expanded selections, 50 aliases and 15 seconds
including streaming. Timeouts are cooperative. Bound synchronous work and
list sizes separately. Cost counts selections, not database rows.

## Typed calls

Run [the client](client/client.py) against inventory.py. A TYPE_CHECKING
import of [the stub](client/store.pyi) gives autocomplete and static checks
with `mypy --strict client/client.py`. The same stub binds the installed
client. A module listing functions in __all__ works too. Use scalar or TypedDict inputs
and TypedDict return selections or send a custom document with request().
For a dataclass Product, name its input TypedDict Product too. The wire
type is ProductInput. Responses are capped at 16 MiB.
Declare mutation method names via mutations={"edit"}. Supply version= with
the server's `hug_graphql.client.revision(schema)` to require matching SDL.
GraphQLError exposes partial data and masked errors. Requests do not follow
redirects or retry. Reconcile uncertain writes before another attempt.

Set HUG_GRAPHQL_BROWSER to a headless Chromium executable and install
Playwright to include the editor test. Remove protocol registrations and
direct imports before uninstalling hug-graphql. A disabled manifest hides
discovery in a fresh process. It cannot disable ordinary Python imports.

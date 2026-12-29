# Managed effects · experimental

Start with `examples/managed_effects/app.py`. Its only arguments
are integer cents. A fictional gateway in `gateway.py`
writes a charge and an outbox entry to local SQLite. Nothing sends mail
or contacts a payment processor. Use a disposable copy of the directory.

```sh
cd examples/managed_effects
hug inspect checkout --effects --json
hug run checkout 125 --dry-run
hug run checkout 125 --record first.json
hug test checkout 125 --replay first.json
hug test checkout 126 --replay first.json
```

The demo sets a trusted local policy for a fictional actor. It approves up
to 500 cents and denies larger amounts on live calls. Try 501 in a form.
Only an active policy from trusted Python can replace that default.
Never use the demo identity or automatic approval for actual purchases.

The first command reads syntax. The second returns a preview receipt.
The third writes two rows. The fourth uses recorded results without adding
rows. The last one rejects changed cents. For an existing application
parameter named dry_run or record, use `hug run --local FUNCTION` to route
its flags directly to Python. That command disables managed CLI modes.
For an ordinary remote command with a similarly named flag, put
`--on SOCKET` before the function. A trailing destination combined with a
managed flag is refused. Managed rehearsal is local only.
Look in `audit.jsonl` after each
step. The audit callback writes even during dry run and replay.

**Only inspection avoids importing the application.** All execution modes
run real Python. Imports, callbacks, providers, validators, simulators, raw
file and network access, subprocesses and printed output remain your
responsibility. This is not a sandbox. Never run untrusted code or assume
that replacing one operation prevents other I/O.

## Replace one dependency at a time

Run Python in the same directory.

```python
import hug
from app import charge_card, checkout, send_email

outbox = []
def fake(cents):
    return f"demo-{cents}"

def queue(receipt):
    outbox.append(receipt)
    return True

with hug.handle(charge_card=fake, send_email=queue):
    assert checkout(125) == "Receipt demo-125 for 125 cents"
    assert outbox == ["demo-125"]
```

Use `hug.handle({charge_card: fake, send_email: queue})` for collisions.
Scoped overrides restore on normal return, exceptions and cancellation.
A missing key inherits the surrounding choice, including any explicitly
declared default. Replace **every** operation for a fully fake call.
A handler failure never triggers another handler. Context follows asyncio
tasks at creation, `asyncio.to_thread` and the ASGI request executor. Join
child tasks before leaving a resource scope. For a private executor, submit
`pool.submit(hug.effect_worker(function), argument)`. A bare thread or a
fresh context can lose overrides, policy and bounds and reach live defaults.
Do not dispatch from an unwrapped thread. Detached HTTP background callbacks
refuse managed calls after request cleanup. A fresh interpreter needs its
own bindings. Dry run, record and replay block child processes that inherit the
worker guard. A process with a replacement environment is outside that guard. Never send authorization objects as
business arguments.

Providers own resource lifetimes. Handlers use those resources. Clients
choose a destination. For example, install Hug with MCP support, then run

```python
from app import _via
client = hug.use.MCP("demo", config="services.toml")
print(_via(client, 125))
```

The installed tests in `tests/test_managed_effects.py` show the identical
call with Local and an ephemeral loopback HTTP server. Keep destination
methods in a separate module. Export only intended business functions with
`__all__` or explicit registrations. Avoid putting other public helpers in
a directory exposed through project discovery.

## API and migration

1. Extract one I/O call behind `@hug.effect()`. Keep the implementation as
   an explicit `default=` or supply it with `handle`. The stub body never runs.
   No implementation raises `hug.EffectError`. Choose `kind=` from read,
   write (default), delete, financial and communication. Add `simulate=` for
   dry runs. Only mark `public=True` for inputs **and** results safe to save.
2. Annotate inputs and return with exact str, bool, int, finite float or
   None. Defaults are bound before dispatch. Use eager signatures without
   variadics. Complete all work inside the call. Deferred closures and
   arbitrary user objects can perform later work outside the scope. An async operation accepts an async or synchronous handler.
   Use the same argument names and calling convention in both. A bad result
   can follow a completed write. Check the destination before retrying.
3. Add `@hug.effects(charge_card, send_email)` immediately above the business
   function, below route decorators. Its signature stays intact. Helpers
   inherit the bound and nested declarations can only narrow it.
   `@hug.effects()` allows no managed calls. Undecorated code continues
   normally. No continuation capture or automatic transaction is involved.
4. Keep authentication, projections and domain conditions in the application.
   Declarations expose intent, never permission. Do not mark writes as reads.
   Table readers, page builds and GET/HEAD handlers reject managed writes. Use separate submission
   and refresh functions.

## Review a single operation before calling it

Use an authenticated actor, trusted destination and current revision from
the application. Never accept a grant, actor or approval flag from a form.
This fictional example assumes the trusted operator reviewed 125 cents.
The communication rule is a separate decision in the application.

```python
who = {"actor": "Ada", "destination": "demo-journal", "revision": "order-7"}
with hug.handle({charge_card: fake, send_email: queue}):
    proposal = hug.preview(charge_card, inputs={"cents": 125}, **who)
    # A real application displays only fields this operator may see.
    assert proposal.inputs["cents"] == 125
    approved = proposal.approve(seconds=30)

    def authorize(intent):
        if intent.operation == charge_card.identity:
            return approved
        if intent.operation == send_email.identity and intent.actor == "Ada":
            return intent.approve()
        return None

    with hug.effect_policy(**who, authorize=authorize) as attempts:
        checkout(125)
```

`preview` binds the supplied inputs without running checkout or a handler.
`approval=True` on an operation requires a policy for live execution even
when a default exists. A policy checks every live operation in scope. Declare a no-argument
`policy=` context manager factory on `@hug.effects` for a default policy.
Explicitly nesting two `effect_policy` scopes fails, as does composing
different declared default policies without an explicit trusted choice. A callable `revision=`
is sampled before and after authorization. A fixed string is a snapshot.
Return a matching grant or deny. For an HTTP permission response raise
`PermissionError` at the trusted policy boundary. The preview and its scalar inputs are read-only. The dispatcher compares
operation and handler identity, actor, destination, revision and normalized
arguments, then consumes the grant once under a lock before the call.
Expiry uses a monotonic clock and is limited to five minutes. Recheck the
actual resource revision and actor access in the transaction. Process-local
grants cannot coordinate independent workers or detect a forged revision
supplied by application code. Never persist or deserialize them.

If a later operation depends on an earlier result, decide at that call.
Deny if there is no valid approval. Never execute checkout twice to solicit
approval. For approvals spanning requests, implement a durable workflow
with a separate explicit step and idempotency at the destination.

## Evidence and recovery

`hug inspect checkout --effects` and its JSON form separate direct declarations,
possible calls with line provenance, unknown paths and observations. A static
report has no observations. It shows explicit default and simulator names
when recognizable. The bounded AST walk follows local helpers and simple
imports. Aliases, shadowing, dynamic dispatch, packages, cycles and unreachable
branches can produce omissions or false positives. An empty list cannot
establish purity.

Use `@hug.effects(..., audit=sink)` for a synchronous, application-owned
receipt across hosts. Correlate the execution and attempt identifiers.
An intent precedes the handler. Completed means a type-checked return.
Denied means dispatch stopped. Uncertain means the call began but a valid
result was unavailable. A returned or failed body does not describe later
projection, cleanup or transport success. After a crash, reconcile unmatched
intents and completed charges with the journal. Never blindly resubmit.
Keep receipts private. The demo append log illustrates the order and does
not guarantee durability. Use a durable sink and handle its failures in
production. `effect_policy` also yields in-memory attempt events.

Fixtures are local v1 JSON, created exclusively with owner-only permissions.
The limit is 256 events and 256 KiB. Private events and recognized sensitive
input names omit values and cannot replay. Public fixtures contain plaintext,
including results. Review them before sharing. Replay checks target, ordered
operation identity, kind, type contract, canonical inputs and completed typed
results. It rejects incomplete, extra or exhausted events. A caught invalid call
still fails rehearsal and invalidates a recording, as does a failed body. It trusts the
supplied public result as test data. It cannot verify that a value came from
a particular destination. Use trusted fixtures and sequential workflows.
Do not expect a recording to survive a process crash.

## Interfaces

| Host | Try in the example directory |
| --- | --- |
| Python | Call checkout under the handlers above |
| CLI | Use the inspection and rehearsal commands above |
| HTTP | Run `hug serve app.py` and inspect `/openapi.json` before POSTing JSON to `/checkout` |
| Native desktop | Run `hug ui --flutter checkout`, enter 125 and submit |
| Web | Run `hug web --flutter --no-open checkout`, open the private loopback URL and submit |
| Terminal | Run `hug tui checkout`, press Tab, Enter, type 125, Enter, Enter, then q |
| MCP | Run `hug mcp app.py --preview` before connecting a stdio client to `hug mcp app.py` |

OpenAPI operations and MCP input schemas carry `x-hug-effects`. Forms use
the shared description. All hosts dispatch through the same Python boundary.
Approvals are issued by trusted application code. Clients do not receive
grants or private audit streams. Existing ordinary applications need no
migration.

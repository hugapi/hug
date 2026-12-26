# One function, multiple clients and destinations

Try the [five-minute guide](MORNING.md). This is a private experiment against
the draft HOPE-9999 at 3b10d5da in the HOPE repository. The existing protocol
28 still connects the local CLI, runtime and Studio. A separate versioned
operation description crosses the execution boundary. Acceptance of the
proposal and stable interoperability remain open.

## Make each decision explicitly

| Decision | Current choice |
| --- | --- |
| Operation | An ordinary named function in file.py. Keep domain rules, effects and dependencies in the application. |
| Interaction | Use `hug run`, `hug ui`, `hug web`, or the beta's `hug ui --flutter` and `hug web --flutter`. |
| Execution | Omit flags for local execution, append `--on PATH` for one Unix worker or [select private Lambda](DEPLOYMENT.md). Repeat the selection per command. |
| Authority | The local OS account, a socket in a private directory owned by that user, or the selected IAM principal. Enforce finer application permissions separately. |
| State | Open the application's store where the function runs. The client does not transfer files or connections. |
| Publication | No public route is created. A local browser session is a client. Publishing an API or attaching a trigger requires a separate decision. |

A worker serves one named operation serially. Use a short relative path in a
directory with mode 700. Only trust processes running under your account.
Another process with that identity can invoke the operation. The socket is
mode 600 and the client checks its owner and identity. This provides process
separation within one trust boundary. Stopping a worker requires reopening
clients after restart. Inspect a stale socket and confirm its owner and
process have stopped before choosing a new path.

## What crosses the boundary

Use `hug inspect NAME` for static local discovery. Add a destination to see
its description and execution ID. The client checks a local description by
default. Even a comment in the selected file changes its source digest.
That conservative comparison does not cover transitive dependencies, IAM,
state or environment. A matching description alone cannot establish trust.
An AWS discovery is a billable invocation of deployed code. Hug discovery
does not call the selected handler or import the application for inspection.

`--remote-only` explicitly skips local implementation lookup and comparison.
Only use it with a trusted destination. It still checks the public schema
and binds submissions to the discovered identity. No client code is
downloaded from the application. Treat field names, documentation, bounds,
choices, defaults, results and validation messages as visible to callers.
Use simple text, typed scalar inputs, supported dates, literal choices,
Range and Length. Keep secrets out of descriptions. The execution process
binds and validates again, checks application requirements and return
guarantees and projects supported results. Local presentation settings can
change the form without changing the operation. Registered applications,
guarded pages, arbitrary providers and full Python object graphs are outside
this remote subset.

For a function with a parameter named `on`, `aws` or `remote_only`, use
`hug run --local NAME --on value` locally. For remote operation flags that
overlap destination controls, use `hug run --on quote.sock NAME -- --profile Alice`.
Place destination controls before the name and function arguments after
the separator. A named example needs matching local source. Running
`hug test NAME --example LABEL --on PATH` sends a real call that can write
data. Never point tests at consequential operations without permission.

## Failure and recovery

The client sends one submission. A timeout or disconnect can occur after a
write. Check authoritative state before trying again. Hug provides no
automatic replay, fallback, cancellation guarantee or exactly-once delivery.
Use application request IDs and durable deduplication for consequential
operations. Reopen after an identity change. A failed result check can
withhold a response after effects have happened.

The SQLite exercise in tests/test_execution_store.py keeps state with a
worker. Lambda local disk is temporary. Use an explicitly provisioned
durable service with independent permissions for shared state. The beta
does not migrate data, provide remote database credentials, create users,
schedule events or deploy a web application. The scheduled example
rehearses delivery offline. Studio remains a local authoring tool.

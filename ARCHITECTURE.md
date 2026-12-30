# Hug 3 architecture

[Application composition](docs/first-class.md) adds a snapshot of selected
registrations to an entry module. The worker compiles each registration
with the same typed plan as a standalone operation. Both the listener and
the Python test client consume one route table. Public projection precedes
HTTP encoding, even for explicit envelopes. The named command dispatcher
also serves mounted commands. Static inspection stays separate from trusted
runtime reflection.

Read [ADR 001](docs/decisions/001-native-worker.md) for the execution boundary.
[Progress](IMPLEMENTATION_STATUS.md) distinguishes design from implemented behavior.

A Rust CLI resolves source targets. Inspections and docs are static unless
explicitly asked to import. Running a selected trusted function starts the
project interpreter. The runtime reflects once, builds a transport-independent
plan, and passes values through the plan before invoking the callable.
Python holds live objects. Rust owns the listener, routing, field validation,
HTML escaping and static descriptions. A renderer receives presentation
data only. No app callbacks during rendering of a plain form.

The actor, audience, writes, public output and permission rules belong to
application code. Static visibility is never authority. Never infer a write
is safe to retry. An import can execute arbitrary user code, so only run
trusted files. Keep sessions and input values outside any shared plan.

See [the roadmap](ROADMAP.md) for component dependencies and [the scorecard](BENCHMARKS.md)
for measurements. Record behavior changes with a focused example and a failing test.

## Installed libraries and standard modules

The project reader resolves local code first. The file catalog retains
its versioned source protocol, review identifiers and explicit search
roots through `hug library MODULE --source-only` and `hug.library.browse`.
For installed and standard modules, `hug library MODULE` and
`hug.library.forms` expose the
interpreter explorer for static declarations, including stubs and public
re-exports. An ambiguous origin cannot trigger fallback to a different
module. A missing file-catalog entry can be checked against the interpreter
catalog before a Flutter launch.

The explorer owns the current module, selected overload, parameter controls,
type evidence and receiver inputs. CLI, terminal, Flutter, HTTP and MCP
translate their inputs into these forms. Only a reviewed standard-library
operation or a deliberately trusted installed selection can enter the call
worker. Serving one library operation requires a separate exposure choice.
The worker checks the selected origin and reviewed declarations, verifies
the live binding and signature, then returns a bounded preview. A process
timeout limits waiting. It cannot undo effects or sandbox trusted code.

An installed [TypedDict input](docs/typed-dict-inputs.md) with a complete
supported declaration carries a checked key description. HTTP and MCP
project the same JSON Schema. The explorer validates supplied keys before
invocation. An incomplete result is a preview locally. Services return a
fixed error identifying the completed call and warn against replay.

The application owns persistent state. Explorers retain editable constructor
inputs in their own window and reconstruct a receiver for each method.
Reusing a complete result requires an explicit choice. No object reference
becomes a transferable credential. See [library forms](docs/library-api.md)
and [the milestone record](ECOSYSTEM.md).

## Test an interface without publishing it

An explicit `hug test TARGET --interfaces` case runs once per named adapter
in a fresh process. The launcher checks the requested UI runtimes before
importing project code. Only form cases get the same bounded presentation
snapshot beside their copy of the script. The native path submits through
the Flutter runtime and the compiled form plan. The browser path intercepts the form in a
headless browser and runs the in-memory Rust router. Neither adapter needs
a running service. Ordinary Python may still access external resources.
The case review binds the effective extension selection in the working
directory. Each child receives a fresh minimal pyproject.toml when the
selection is nonempty. It contains only normalized enabled and disabled
distribution names. Changing the effective selection requires a new review.
Both standalone and SUITE runs in `hug example` stage that selection and
recheck it before saving. Installed wheel contents remain an environment
dependency.
Use [disposable examples](docs/fixtures.md).

## One application, two interfaces

A trusted `hug web board.py` launch selects the module's registered
pages and asset mounts. It leaves unrelated HTTP handlers and standalone
forms out of the application. A bare file name opens the native
application when static discovery sees a page. Otherwise it selects a
function. Use `hug web file.py:name` for a specific browser form.
Both `--no-open` and `--preview` retain browser function selection
when no renderer is specified. A named ordinary function needs
neither registration nor a choice of renderer.

`hug ui --native board.py` opens a Flutter desktop window with a private pipe to Python.
It uses the same Python callables and Rust binding checks as the browser.
Flutter owns keyboard focus, dialogs, widget state and navigation. The desktop
has no browser session to inherit. Protected pages require an explicit
sign-in and fresh authorization on subsequent reads and actions. Keep
resource arguments bound to the action and out of editable controls.
See [destination identity](research/native-destinations.md) and
[concurrent edits](research/native-coexistence.md).

The optional hug studio wheel uses the same protocol tag as the launcher.
A [paired install](research/studio-pair26.md) can render static descriptions
without loading application code. Inert widgets have no live submission
handler. A trusted run is a separate decision. A package version alone
cannot establish protocol compatibility or identify the tested artifact.

## Authored pages

Explicit bindings live in the declaring Python module. The worker captures
a signature and result projection, leaving ordinary Python callers untouched.
A page factory can describe a different tree on each request. Python retains
callable identities and caches the adapters for component functions. Rust
constructs the current tree, checks the session and target, binds form data,
and renders HTML from projected values. Component forms still rebuild native
field descriptions with each tree. Avoid caching user-dependent state to
optimize this work.

A submission and its follow-up read are distinct requests. Successful
submissions redirect with 303. Per-form feedback stays in the server
session and expires after 60 seconds. Changed targets invalidate stale form
tokens. Progressive updates use the same submission path, request linked
tables by key, and replace only the affected regions. Server-side helpers
remain responsible for access rules. The demo does not supply authentication.

The optional Python store uses SQLite in the project interpreter to persist
typed dataclasses. Storage is independent of public projection. A private
field remains in the database even when excluded from public rows.

## Request providers and component actions

A registered GET, POST or template can bind private keyword parameters
with `provide={"_actor": identify}`. Each synchronous provider receives a
request with `authorization` set to the single Authorization header or
`None`. Duplicate headers fail. Hug validates public inputs before acquiring
providers in declaration order. A returned synchronous context manager
stays open through the handler, awaiting and result projection. Exit runs
in reverse order. Async handlers run on the worker loop, so avoid sharing
thread-bound resources between a provider and an async handler.
Raise PermissionError to deny access (HTTP 403). Each route owns its own
binding. Registering a second route requires its own policy.

A component page supports a single `_actor` identity provider returning
a stable, nonempty, nonsecret account ID string. The page factory receives
that name on every request, including table reads and direct submissions.
A module-level form action declaring `_actor` receives the fresh identity.
Table readers may close over it. Apply ownership checks inside each write
and select rows for the current account. Never return credentials from
the provider. Changing the account invalidates old form tokens and clears
pending feedback. A fresh action closure cannot identify the same target
across requests, so Hug requires stable Python functions for form actions.

The development worker holds identities and short-lived feedback in memory.
There is no login system, transport encryption or production session store.
Use disposable local credentials. Test revocation during each operation,
including writes that race account changes, before relying on an application
policy. The developer controls application logging and exception contents.

## Disconnect and callback lifetime

The native worker admits up to 16 ordinary Python callbacks and 16 stream
callbacks concurrently. In each pool, eight more can await permits for 5 ms.
Expiry wins when a delayed poll observes both a permit and the deadline.
A cancelled wait drops its place.
HTTP 503 for lack of capacity precedes dispatch. Asset reads use a
separate pool. These bounds cover callback admission only.

The blocking task keeps its admission permit through result projection
and provider cleanup. Dropping the HTTP future signals that task through
a per-request flag. The async bridge starts an event loop only when a
callback returns an awaitable. This covers synchronous decorators around
async functions. A pending awaitable checks for disconnect or shutdown
every 50 ms, requests cancellation once and waits for cleanup to finish.
The worker loop owns shutdown of async generators and its default executor.

A request provider graph follows dependency order. The first async step
starts a task that manages the remaining acquisitions and cleanup. While
waiting for that task, the original callback thread services its blocking
steps. This keeps synchronous resources on their owning thread and leaves
the event loop available to other requests. Cancellation waits for any
in-flight blocking step before unwinding resources in reverse order.

A callback can ignore cancellation. A synchronous write can still commit
after a client disconnects. A process killed during development reload may
lose cleanup. Verify the outcome before retrying a consequential operation.

### Request bodies and uploads

Registered POST, PUT and PATCH routes share one native body parser.
The route limits the full request before parsing, including multipart
framing and trailing bytes. ASGI also checks the selected route's limit
while receiving chunks. Buffering first allows the same limit on every
host even when a multipart parser stops at its last boundary.

For [typed uploads](docs/http-uploads.md), the normal plan checks field
presence, scalar types and sources. File bytes travel separately from
those fields. After binding succeeds, the Python callback opens a
seekable stream per upload and spools files larger than 32 KiB to disk.
One request-owned exit stack closes every stream after the callback and
its provider cleanup, including exceptional exits. A disconnected running
callback keeps its files until it exits.

### Response-local background work

A projected HTTP envelope may carry a separate scheduler bound to one
worker bridge. Rust keeps it out of JSON and calls it through bounded
blocking admission only after the request future accepts the result and
the 2xx response is built. Starting it in the Python handler would allow
a failed provider exit or a late result to launch work. Waiting for a
socket acknowledgement would exclude the in-process router.

The bridge reserves capacity before posting to its own loop in a fresh
context. It drains accepted work before application teardown. This avoids
a process-wide task registry and keeps independent clients isolated.
See [HTTP responses](docs/http-responses.md) for limits and failure behavior.

## Page plans and feedback retention

A page factory runs for each authorized request. Each factory keeps up to
256 form plans and 256 reader adapters for Python functions still bound
under their own name in module globals. A form plan holds an unbound
function. The current account is passed only when the action runs. A
callable instance, bound reader or local closure never enters this cache.
Replacing a function changes its identity. Reload the worker after changing
signatures or annotations in place.

Each route holds up to 512 local sessions per worker generation. A session
expires after 30 minutes. Each session retains at most four distinct form
success messages. The next matching render consumes one, and session
maintenance removes messages older than one minute. A displayed result
above 64 KiB is replaced with a confirmation. This bounds retained feedback,
while the application must still bound the cost of generating results.

### Worker protocol

Before importing an application, the CLI, Python adapter and PyO3 extension
must agree on both the release and the worker protocol. A partial reinstall
can leave files from different builds of the same alpha. The CLI passes
the protocol suffix on the version argument so older workers also reject
a mismatched launcher. On breaking boundary changes update WORKER_TAG in
hug-cli, _PROTOCOL in _worker.py and PROTOCOL in hug-python together. Keep
the adapter's _VERSION in sync with Cargo for each release. Exercise
tests/test_packaging.py against the installed wheel.

### Reader choices and file inputs

Protocol 15 added public choices and defaults to table descriptions.
The page factory consumes its own arguments and resolves the current
actor. Before executing a reader or action, the native worker checks
`filter.<placement>.<name>` and `cursor.<placement>` against that
request's layout. A reader receives only its own choices. The page
arguments still define the scope of a write. A table's selection cannot
change an action's arguments or grant access. See [table filters](docs/table-filters.md).

Protocol 16 adds one required file to a standalone local UI. Only the
application's explicit bytes annotation enables a multipart form. Axum
bounds the full body before parsing it. The extractor discards filenames
and keeps the file separate from text, session state and public errors.
Binding checks its length and scalar siblings. After CSRF and validation
succeed, PyO3 copies the selected bytes into the call's keyword map and
Python handles positional-only parameters as usual. Application code
is responsible for checking content and deciding what to return or store.
Automatic traceback printing is suppressed for this form because decoder
errors can quote file contents.

### Dataclass input paths

The worker walks public constructor fields, retains type conversion and
construction instructions in Python and sends ordinary scalar and list
descriptions to Rust. Dots unambiguously separate Python identifiers.
For example, `parcel.address.zip_code` names one field in the plan.
CLI and form inputs use these paths. JSON callers send objects and may
never supply a dotted key. The JSON visitor checks key uniqueness before
flattening. Every record object must be present, even when its children
have defaults. The schema and HTML fieldsets follow the same paths.
Only after all fields bind and request providers succeed does the adapter
construct records from the inside out. Constructors, private default
factories and post-init hooks are trusted Python application code.

### Development worker handoff

On Unix the dev supervisor keeps the loopback listener alive across edits.
The new interpreter receives a duplicate listener over a private socket
pair. The adapter moves control off stdin before importing the app.
Python stdin reads EOF. Only the worker can serve application responses.
After import and routing succeed, the worker sends readiness. The supervisor
rechecks the source, stops its temporary responder, and grants permission
to accept connections. Worker exit and control EOF signal termination.
An edit during startup cancels that generation.

During a restart, the supervisor can give new connections a local 503.
It processes at most 32 such connections at a time with a 500 ms deadline
and a 64 KiB body limit. No Python, forwarding, queuing for another generation
or automatic resubmission is involved. A worker draining old connections
closes admission before dispatching more user code. An interrupted call
can still have committed a change. The supervisor stops waiting for cleanup
after two seconds.

Windows uses a fresh local named pipe per development worker. The worker
opens it before importing the application, with stdin set to EOF. Once
import completes it requests permission to bind. The supervisor repeats
its source and pending-save checks before granting permission. A missing
or changed port after import aborts that launch. Closing the pipe revokes
the worker. Windows still releases and rebinds the TCP port, so a client
can see a refused connection or timeout in place of a 503. Another process
can claim the port in that interval. See the [Windows verification
plan](research/windows-reload.md) for what remains unverified.

### Incremental HTTP responses

Only an explicit [stream route](docs/streams.md) opts into NDJSON, SSE or bytes.
The application owns query policy, row selection and generator lifetime.
The adapter projects each annotated item before sending it to Rust. A
two-record channel separates Python production from HTTP body polling.
The 64 KiB record limit includes wire framing. Application objects,
projection temporaries, the first prefetched record and transport buffers
are separate from this queue.

The response waits for the first record or producer completion before
committing status. After that, errors interrupt the body. The disconnect
guard moves into the response body. The producer owns its permit until
it exits. Joining the producer and draining its queue are separate events.
Only a closed, drained receiver and a successful task imply clean EOF.

For typed SSE, the data passes through the ordinary item selection.
Event names, IDs and retry hints are explicit public metadata. The body
poller emits idle comments only after the first event, so a heartbeat
cannot commit success during an access check or queue extra producer work.
Binary streams publish exact byte chunks. A file response instead keeps
the existing whole-file size and result checks inside provider scope.
The router selects a single range from the checked bytes after cleanup.

Async providers, generators and cleanup run on the worker loop. The
producer attempts a nonblocking reservation before moving a saturated
send to an executor. Synchronous providers run on the callback thread
in dependency order. The request task marks the start of managed cleanup
before closing the generator and exiting providers. Disconnect handling
checks this phase on the event loop. User code inside a generator can
still be cancelled during any await, including an ordinary return through
a finally block. Use a provider for essential asynchronous teardown.

### Local import changes

The Rust development supervisor follows syntactic top-level imports,
including relative package imports, without running Python. It watches
bounded local candidate paths, including missing ones. The interpreter
still decides which modules it imports. This deliberately errs toward
an extra restart when the same import could name several local files.
Dynamic imports, imports inside conditionals and changes in installed
dependencies require a manual restart.

The supervisor polls metadata every 40 ms, verifies content at least
once per second during normal polling, and checks bytes again before
granting Unix worker readiness. A failed source scan backs off for half
a second. An unchanged graph retains its parsed import relationships.
Each snapshot is limited to 1,024 candidate paths and 16 MiB of source.

The Python worker uses a project-local source loader through
[FileFinder](https://docs.python.org/3/library/importlib.html#importlib.machinery.FileFinder).
Same-size saves can preserve the timestamp used to validate a bytecode
cache. The loader compiles local source directly while installed modules
and the standard library can use normal caches. Each worker generation
is a separate process.

## Private HTTPS trial

The experimental Unix `start` command reuses the registered application
router in one Rust worker. A same-account proxy terminates TLS. Only
the command selects the allowed authority and scheme. The router checks
both for pages, JSON and static assets, ignores forwarded identity, and
uses secure host-only session cookies. Startup and teardown use the same
lifespan hooks as development. The Python worker retains a Rust reservation from before application import
through resource teardown. Graceful shutdown checks socket identity
relative to the original directory before unlinking. This assumes trusted
ancestors and no concurrent path replacement by the same user.
See [the exercise and operating limits](docs/proxy.md).

## Private object interactions

A local explorer host owns a lazy Workspace. A private socket carries
bounded JSON between the host and one child interpreter. ObjectSession
alone resolves handles to values. Calls are serialized. Workspace stop
discards the child and all bindings. A timeout never queues a retry.
The host writes a reviewed source export only after checking the preview
digest and opening a new file exclusively in the launch folder.

The shared catalog describes declarations before import. The worker
checks the selected source and overload again at execution. A live
binding can supply additional method evidence. Attribute evaluation
requires an explicit call. The private renderer receives bounded snapshots.
Public HTTP and MCP handlers still require selected operations and a public
data projection. A live reference has no public record shape.

See [working draft decisions](docs/hope-reconciliation.md) and
[interactive use](docs/objects.md). The worker separates lifetime and
cancellation. Only run code trusted with the current user's permissions.

## Extension contracts

A wheel advertises its distribution name and package in the
`hug.extensions` entry point group. The package ships a RECORD-listed
`hug-extension.json`. Its inclusive API interval and typed hooks are
read without loading the entry point. The host supports API 1 and API 2.
Check the overlap before loading any target. A wheel using the runtime
call validator needs API 2. API 1 decorators still work without changes.
Run `hug extensions new meter`
to see the minimal layout. The generated package and decorator share a
name. Check both against reserved names and installed manifests before
creating files, including manifests disabled in the active project.
Use `hug extensions stubs` for editor imports.
Enable command groups explicitly under `[tool.hug.extensions]` in the
working directory with `enabled = ["hug-tasks"]`. A direct Python alias
selects one hook. The `disabled` list takes precedence. Explicit Python
imports remain ordinary trusted Python. Metadata is never a sandbox.

Use `hug extensions inspect DIST --source FILE` to locate literal decorator
calls and direct type annotations. This follows top-level import aliases and
reports field names and line numbers without evaluating defaults. Dynamic
expressions, quoted annotations, nested types and imports inside
`TYPE_CHECKING` blocks require separate inspection. The extension
index cannot infer runtime constraints from arbitrary Python. Exercise them
with explicit interface cases before relying on a named example.

Core owns source discovery, signatures, binding, validation, providers,
effects, progress and cancellation. HTTP, CLI, TUI and optional MCP stay
first-class consumers of those contracts. Commands, aliases, MCP tools, service backends, contract groups,
configuration validators, documentation and inspection notes have hosts.
Other hook kinds are available for explicit resolution. Studio and Flutter retain their build
roots and use the public rendering capability list. A renderer may
request data, never decide whether a protected operation should run.
Reject an explicit Flutter launch with `--preview` before starting Python.
Use the built-in web preview to inspect sample data.

Run `python -I tools/check_extension_boundaries.py` to check source
imports. Pass quoted patterns for the actual extension wheels and source
archives to include generated Python and typing stubs. Each pattern must
match. The checker reads member bytes without extraction or imports.
It flags private names in imports, simple aliases and literal dynamic
lookups. Computed names and arbitrary runtime behavior still need review.

The local [task distribution](extensions/tasks/README.md) owns queue
policy, SQLite, recurrence and worker commands. A task worker can be
offered through an application-owned Hug execution operation as in
`extensions/tasks/tests/test_socket.py`. There is no separate wire format.
Keep AWS as an optional execution adapter, AI as an independent consumer,
data contracts in core and browser automation as a test extra. Evaluate
hug-sites against the static-sites branch after a public export and asset
contract exists. Moving paths alone would leave private dependencies.

A task dashboard is an application of existing page and tool contracts.
Its [live table](extensions/tasks/examples/dashboard/live.py) uses periodic
reads. Queue state and the current attempt's latest fraction come from
one SQLite snapshot. An observer needs separate list, inspect and event
permissions on each read. Refreshing the view never renews a lease,
resumes a job or authorizes a retry. Use per-job event offsets for replay.

For extension commands, `hug.extensions.project_plan(command, name)`
reads named calls under `[tool.hug.commands.COMMAND.NAME]`. It returns
dependency order and the declared positional arguments. A static preview
uses only the call names, function names, argument counts and dependencies.
It cannot grant authority or bind runtime providers. The selected command
decides how to execute the plan. The queue combines plan edges with
decorator prerequisites before committing a single SQLite transaction.
Use `hug.extensions.validate_call` on every trusted call before enqueueing
the graph. It checks the shape of an invocation without running a loader
or granting permission. Values arriving from futures are checked later.

For a pending result in the same database, record the wait under the
current job lease. Check for cycles through queued dependencies and live
waits in the same transaction. A nested submission alone does not imply
a wait. A child may consume its parent's future after that parent returns.
Local sibling jobs share a pool at each active depth. A driver with no
claimable work yields its slot so ready siblings can run. Nested pools
are released when they have no remaining drivers.

Remote worker calls reuse the same Hug HTTP or Unix execution operation.
The application authenticates the caller, selects its private database,
registers handlers and authorizes one job ID. An operation can return a
claim indication without exposing arguments or results. A second claim
can only run work still eligible under the original queue policy.

Use `hug.extensions.bind_inputs` to bind ordered command inputs after
selecting a trusted application. Store expanded public loader fields by
name. Leave runtime directives for invocation. The worker invokes the
same plan through `hug.extensions.invoke`. Every step, including a blocking
step moved to an executor, checks the active cancellation signal before
entering application code. A running step must still cooperate. A checked
input or successful loader does not authorize a later step.

The [account example](extensions/tasks/examples/accounts.py) uses
`Queue.provision` once per private store. It links a closed, committed
SQLite file into place without replacing an existing store. Workers
supply the expected principal on reopen. Each transaction checks that
binding before reading jobs, writing events or processing outbox entries. The binding catches
routing errors. File permissions and application authorization remain
essential. An actor scopes idempotency inside a store.

Local futures, CLI followers and authorized HTTP streams read the same
per-job event history. A [named service](extensions/tasks/tests/test_remote.py)
can expose one page at a time through an ordinary typed Hug operation.
The service authenticates each request and checks access before releasing
a page. The observer validates every line before displaying the first.
Resume from the last complete event. Heartbeats leave that offset unchanged.
Stopping observation never authorizes job cancellation or another attempt.

A dashboard watch captures a job ID before reading events. A named
session holds one service client so configuration edits cannot redirect
a retained header. The typed client still checks the operation
contract and the service checks the caller's grant on each request.
When stdin carries authorization, only the controlling terminal can supply
dashboard commands. Discard pending input after a watch so a control
cannot run after the view changes.

The foreground scheduler stores the interval or cron fields and zone
together with the next instant and a revision. It checks every registered
rule, computes due targets outside the write lock and checks the rules
again inside one SQLite write transaction. Overlap checks, graph insertion
and timer advancement commit together. An obsolete update that changes
the instant without advancing the revision rolls back the whole transaction.
Previously committed occurrence keys survive worker identity changes.

Each job scheduled this way records the root task name and rule alongside
its own execution policy. Claims require the matching root registration
even for a prerequisite. A worker that lacks it leaves the job queued.
The rule cannot detect a change in the handler implementation. Stop all
pollers before an upgrade. The [timer review procedure](extensions/tasks/README.md#review-stored-timers)
covers older stores and deliberate schedule changes.

Use `hug mcp --extension DIST --preview` to review a distribution's MCP
hooks. A `mcp` target names a top-level function in a wheel-owned module.
The manifest limits the visible tools. The standard surface review must
select the definition too. The normal MCP server reconciles registration,
signature and policy and owns lifespans. The hook name is the client-facing
name. `--tool` narrows that set, and `--explicit` requires an authored
registration. Running the server deliberately trusts the selected package.
Disabling a distribution blocks the selection.

Use `hug extensions docs DIST` to read static function docstrings declared
by `docs` hooks. An `inspect` hook targets a decorator in its own manifest.
Its description accompanies matching declarations in
`hug extensions inspect DIST --source FILE` and command previews. Static
commands inspect data without importing extension code. See the executable
[community package](tools/check_community.py) and [service guide](docs/use.md).

### Renderer contributions

A page can place `hug.extensions.Widget("meter-demo", "meter_count",
"3 measured", {"total": 3})`. The application must authorize and project
the values and fallback text first. A live Flutter or terminal session
selects the corresponding `flutter` or `tui` hook by distribution and name.
The trusted function receives those keywords under the managed read guard.
It returns ordinary text, headings, rows or columns. Forms, links, images,
tables and nested extension requests are rejected. This is a presentation
constraint. Python code still runs with process privileges. Missing,
disabled or ambiguous hooks use the plain fallback. Other page hosts
use that fallback too. A broken selected function fails the render.

Studio offers read-only extension panels under File in the native editor
and under Layers in the browser editor (F8). A `studio` hook pairs with exactly one `docs` hook by target. The
dialog shows plain text and the names of related hooks, including any MCP
tool for that target. Opening it neither loads extension code nor reads
application or queue data. The native dialog refreshes on open. The
browser launcher passes a bounded JSON snapshot to its installed editor
on stdin. The protected editor API serves the snapshot to this session
only. Restart the browser editor after changing extensions. The snapshot
omits file paths, target references, diagnostic details and source bodies.
The separate Flutter Studio wheel asks its project host for a new snapshot
on each opening via the same `extensionpanels` operation. The native pipe
and authenticated browser path accept no arguments. The library browser
has no such operation. A catalog larger than 256 KiB produces a warning
and no panels. No host supplies editing controls or executes panel callbacks.

### Shell and editor completion

Generate an explicit project snapshot with `hug extensions completion bash`
or pass `zsh`, `fish` or `powershell`. For example, in Bash run
`source <(hug extensions completion bash)` after selecting the environment
and project. Regenerate it when changing projects, activation or wheels.
An old snapshot can still suggest a removed name. Dispatch always reads
current metadata. `hug extensions stubs` emits the lazy alias imports
separately for editors.

A command or group may add `completion` to its manifest entry. It uses
the same public choices consumed by the Hug shell engine.

```json
{
  "kind": "group",
  "name": "meter_report",
  "target": "meter_demo:report",
  "completion": {
    "flags": {"--brief": null, "--format": ["text", "json"], "--output": []},
    "positional": [["summary", "history"]]
  }
}
```

A null flag takes no value. Empty lists advertise no values. Only public
inert words belong in the snapshot. Never include a credential, private
path or example input. The enabled commands supplement ordinary core
suggestions. The shell sends tokens over stdin and never runs Python on
Tab. Only generating the snapshot needs the installed interpreter. That
step reads distribution metadata without importing the project or hooks.

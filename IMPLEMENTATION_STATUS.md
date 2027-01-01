# Implementation status

**Public descriptions.** The [shipping edit](docs/contract-prose.md) exercises
shared parameter, field and result text in installed Python 3.12 wheels.
[The interface test](packages/tests/test_prose.py) compares two sets of
words, checks invalid weight and protects selected results. The
[source tests](crates/hug-source/tests/prose.rs) also exercise compatible
stubs and ambiguous metadata without imports. Linux qualification covered
863 workspace Rust tests and seven Studio preview tests. Standalone core
measured 58,023 bytes with typed outputs. Physical clients and other platforms remain untested.

**Typed outputs, proposed.** The [guide and migration notes](docs/output-formats.md)
cover module and group converters, handler overrides, public contracts and
independent transports. The HOPE patch in `docs/output-formats.patch` targets
the separate proposals checkout at 30f647b. Typed image results use alternate
text in MCP and terminal forms. See [verification](research/output-formats.md).

**Optional NumPy output.** The [greenhouse example](extensions/numpy/README.md)
uses explicit group and handler formats. Installed tests on Linux CPython 3.12
covered NumPy 1.26.4 and 2.6.0, CLI, HTTP schemas, MCP and UI projection.
The terminal form also ran in a pseudo-terminal. Desktop and web checks
cover the projected value only.

**Shared core, Stage 0.** The [evidence](research/shared-core.md) for
[one core shared by every interface](SHARED_CORE_GOAL.md) is complete on
Linux x86-64. `tests/corpus` holds every interface to one set of declarations
and lists each difference. Integers and `--no-name` switches follow one rule in
both parsers. The native command parser and the package layout are prototypes in
`research/shared-core` and ship nowhere. A Python launcher with the same saved
plan started as fast as the native one. Rust does gain in serving HTTP, reading
source and answering help without Python. The core and the interfaces will be
Python, with Rust for reading source and serving HTTP.

**Shared core, Stage 1.** `packages/core` and `packages/cli` build a 26 KB
`hug` and an 18 KB `hug-cli`, both Python only. The [guide](docs/shared-core.md)
covers them and the [evidence](research/shared-core-stage-1.md) records each
gate. Every gate is met on Linux x86-64 with CPython 3.12. Other platforms,
CPython 3.13 and the new CI step have not run. Nothing is published. An
independent review found faults that are fixed since. The core has `hug.Group`,
with permission that every interface enforces.

**Shared core, Stage 2.** Today's full package is now `hug-dev`. It uses the
core and hug-cli and keeps no copy of what they have, so each name has one
owner. `hug check` reports an interface that a project uses and does not list.
The [evidence](research/shared-core-stage-2.md) covers the suites, offline
installs, the examples with only what they declare, and the way from Hug 2.7 and
back. All of it is from Linux x86-64. Independent reviews found faults that are
fixed since, and the eighth signed the stage off. A check belongs to the group
and not to the function.

**Shared core, Stage 3.** hug-http is complete on the core: several routes,
permission, OpenAPI, a test client and ASGI or WSGI in a 71,092-byte install. It gives the same
answers as hug-dev on 340 recorded requests. The [evidence](research/shared-core-stage-3.md)
lists the few differences. hug-mcp offers several tools without the SDK of MCP, and
its official client works with it. hug[tui] shows a function or a page
in a terminal, and hug[storage] keeps records without any interface. Both moved out
of hug-dev, which now depends on them, so each file has one owner. The older small
builds are removed. `hug.action` says that a function changes or deletes something,
and every interface can ask before it runs. `hug.MCP(requires=)` guards a server.
`hug.progress` is part of the core, a dataclass is an input of every small package, and `hug[tasks]` queues work with only the core. Headings,
text, images and links belong to the core. Undeclared top-level component results
default to plain text over HTTP. Explicit formats retain precedence.
The 50,364-byte core also declares bounded files, private invocation providers
and stream item types. The full host handles resource lifetimes and transport. The
review of `b627c6d63` found four more blockers. Follow-up fixes cover task
confirmation, record and datetime inputs, stream descriptions and public
content guarantees. A recheck of `6cc57df9` found additional differences in
task inputs and public result checks. Both task installations now reject
invalid records and file uploads, and the small HTTP, MCP and terminal hosts
check guarantees on their public results. The follow-up to `4cce71ed` also
rejects unsupported task record containers before submission and execution.
The JSON adapter also checks Python type aliases for records and file uploads.
A fresh Astra reviewer signed off on the alias and generic record fixes at
`43e96a04`. The subsequent end-to-end review found additional issues in consent,
permission, public output and validation. The [Stage 3 evidence](research/shared-core-stage-3.md)
records the fixes and remaining limitations. A fresh Astra reviewer signed off
on Stage 3 at `30be647b`.

**31 December 2026 · [Terminal composition](docs/terminal-composition.md).**
The curses host renders portable sessions with optional Textual embedding,
Rich output and explicitly bound widget wheels. The [acceptance record](docs/terminal-acceptance.md)
separates real PTY, tmux and SSH measurements from simulations and open gates.

**File launcher.** Tab after `hug run team.py ` offers statically
registered commands and their public flags without importing the file.
When static review confirms that a file has no commands, `hug run team.py -h`
and `--help` give guidance without importing it. The installed launcher
tests also check that trying to execute the empty file still fails.
`hug run FILE.py --group NAME` restricts selection to a public mounted
group and preserves the parent command's validation and setup.
A module command annotated `-> None` can print without a trailing `null`.
A command with only named options can use `show_extra="--name"` to identify
one misplaced public option and value after `--`. The default keeps
surplus words private.
For commands that print their own output, `result="stdout"` suppresses
the returned value and keeps the command’s writes on stdout.

**Repeated switches.** Paired switches on a boolean list preserve order
and duplicates, including combined short flags. Scalar pairs still reject
conflicting choices.

**Command groups.** [Named commands](docs/named-commands.md) support
invocation-local parent state, public result transformations and optional
case-insensitive command lookup. Tests can inspect the final public value
without parsing stdout. Construct a CLI from a list of named functions
and inspect its read-only command snapshot. Explicit registration still
rejects empty names.
Individual commands can disable their help switches without removing
parent help. The runner can capture rejected options as typed errors.
Declare setup with `@app.callback` before adding commands. A group can be
filled after it was included. Mounting closes it.

**Command inputs.** Positional and named numeric CLI inputs accept the
same endpoint names as `hug.Range`. Contradictory declarations fail
before dispatch. Two installed Zsh tutorial replays verified local
filename suggestions for an ordinary text argument. This requires
`suggest_files=True`. Help and the value passed to Python stay unchanged.
For fixed tuples, a missing item in the default now fails on omission,
so help and a complete replacement remain available. Other invalid
tuple declarations still fail during planning.
An invalid positional default inside `Argument` reports the parameter
name and `argument_default` without retaining the supplied value.

**Terminal output.** `hug.style` builds ANSI strings. `hug.echo` also
accepts indexed and RGB colors while respecting terminal detection.
Tests can opt in to capturing public text exits on one chosen stream.

**Atomic output checks.** A synchronous `check` on an atomic command
output receives the staged stream after authorization. An explicit
rejection discards the temporary file before repeating a prompted input.
Arguments and environment values fail without a retry.

**Filename suggestions.** A free-text option can use `suggest_stem` to
offer the stem of an explicitly supplied public file or path. Completion
uses only the argument spelling and runs no application hooks.

**Completion diagnostics.** An explicit `--completion SHELL --stdin`
query can invoke `on_suggest` for a matching public suggestion. The
native parser returns numeric coordinates. The hook receives a prefix
from the declared words. Tab stays native and cannot run the hook.
This does not provide arbitrary live Python candidate generation.

**Shell completion.** On POSIX, an explicit `--install-completion`
writes a completion file for Fish, Bash with bash-completion, Zsh or
PowerShell. The last two need the printed profile setup.
It never updates a profile or replaces an existing file. While waiting
for a positional value, suggestions offer options once you type a dash.

**Command guides.** `hug docs FILE.py --commands` writes Markdown to
stdout or a new `.md` file. It reads literal CLI declarations without
imports and accepts a console name and document title.

**Prompt output.** `hug.prompt(err=False)` keeps the question and retries on
stdout. Both default to stderr. Invalid choices stay out of retry messages.

**CLI help paragraphs.** Groups can opt into `reflow=True` for wrapped
source paragraphs. Plain descriptions and epilogs reflow before terminal
wrapping. Rich joins the opening paragraph. Existing line breaks remain
the default and Markdown markup keeps its own layout.

**CLI declaration conflicts.** The runner reports conflicting input
markers and factories through `ParameterConflict`. Tests can inspect
the parameter, code and marker classes without parsing stderr or retaining
a private default or a traceback. These declarations still exit with 2.

**Typed CLI arguments.** A positional list can precede a required fixed
tuple without changing the Python signature. The parser reserves trailing
words after processing switches. Environment fallbacks for collections
stay data and only fill omitted inputs. Missing required choices use their
public spellings. In tests, `CliRunner.invoke` accepts a POSIX-quoted string
or an exact argument list.

**Grouped CLI declarations.** `hug.commands(callback=prepare)` requires a
command unless a default action is given; the optional positional argument is
the group name, matching `hug.CLI("name")` and `hug.Group("name")`. `@hug.bounds` applies inclusive CLI limits
to named numeric parameters. `@hug.parse` shares a synchronous converter
across parameters. Static inspection reads these declarations without
executing the converter or setup. Direct calls keep Python defaults.

**CLI input decorators.** `@hug.option` and `@hug.argument` attach
settings without changing Python signatures or registering commands.
They share the existing parser, checks and error handling. Static group
inspection reads literal settings without running a handler. The top-level
prompt and confirmation helpers share the console's input policy.
An explicit argument decorator preserves keyword calls for defaulted
positionals. The optional progress bar loads Click only when called.

**CLI input types.** A fixed tuple of plain scalar defaults can supply
its own column types. Commands can opt in to Pydantic 2 datetime parsing
with `hug.PydanticDatetime`. Plain `datetime` retains local time rules.
Help does not require Pydantic or run a validator.

**CLI environment settings.** A command or group can opt in to an
environment prefix. A named option can override it with an ordered
tuple of names. Prompts and file streams require explicit names.

**CLI discovery.** A hidden command or mounted CLI stays callable by name
and keeps its checks. Help, suggestions and completion omit it. A subgroup
can supply a short summary and a local options placeholder. Individual
commands can set `short_help` for listings and completion while retaining
their detailed help. Named CLI
groups can also declare a help panel and mark the branch deprecated.
A warning follows valid child selection, including requests for leaf help.
Static inspection records group presentation separately from leaf settings.

**Repeated CLI values.** `@hug.count` declares a repeatable integer switch
with inclusive limits, an optional short flag and an optional environment
source. It uses the same CLI validation as annotated options. Counting switches can be required and use
`hug.Range` on the total. Group inspection records literal limits without
running the command. Numeric lists accept per-item clamp limits.
A synchronous check can reject a complete list of plain scalar values
before command setup. Direct Python calls keep their original arguments.

**Local desktop actions.** CLI handlers can explicitly open a trusted
URL or file with `hug.launch`, or reveal its location with `locate=True`.
Viewer tests isolate the OS calls. Real desktop behavior remains unverified.

**Required confirmation.** A boolean option with a prompt and no default
accepts either switch or a yes/no answer. With no answer or fallback it
stops before setup. Direct Python calls still require the argument.

**Constrained command inputs and output.** Pydantic 2 versioned UUID
and file, directory and new-path aliases validate before command setup.
Help describes them without running validators. `hug.echo` supports bold
and background colors. `color=True` captures Hug styles in runner tests
without making the streams interactive.

**Completion checks.** `--completion SHELL --stdin` queries the installed
native engine with the same public snapshot used by the shell. Repeated
text options can set `suggest_once=True` to omit previous selections
across aliases. Public options may trace earlier declared suggestions
to stderr while masking other values. Explicit duplicates still reach the handler. Interactive
Tab retains the static export and never calls application code.

**One-shot command tests.** `hug.test.invoke(main, "Ada Lovelace")`
passes each argument unchanged through the existing runner. It keeps
separate streams and exit status, including on failure. This removes
repeated runner setup in tests that supply a different command per case.

**Interactive commands.** Confirmation mismatches restart the question
before setup, and EOF stops dispatch. `console.confirm(abort=True)`
stops on refusal. An opt-in `echo_prompts=True` runner transcript records
visible Hug answers while leaving masked input out.

**Command order.** Live help retains registration order within a panel,
including aliases and nested commands. Help does not run setup.

**Local diagnostics.** `hug.debug(main)` explicitly requests script
tracebacks. It can show selected public scalar inputs, include dispatch
frames or defer to Python. The default `hug.run` behavior stays private.
Commands still execute once, and denials keep their short diagnostic.

**Exact switches.** A one-parameter function can declare
`@hug.option("--force")`, `@hug.option("--accept/--reject")` or
`@hug.option("/--demo", "/-d")`. Paired short flags such as `-f/-F`
expose only the declared spellings in live and static inspection.

**Negative-only switches.** Use `positive=False` with explicit negative
spellings on a defaulted boolean. Named and standalone commands preserve
the Python default and reject the generated positive switch. Static
inspection lists only the selected spellings.

**Positional collections and composable launcher.** Standalone scripts compose
explicit `argv=`, `positional_collections=True`, `public_choices=...` and
`markup="rich"|"markdown"` through `hug.run`, matching `CliRunner` and
`hug.test.invoke`. Explicit options and keyword-only inputs stay named.

**Public defaults.** `@hug.argument(env="AWESOME_NAME", help="{default}")`
requests a positional default label under the same redaction rules.
A final `{default}` in parameter help or an Args
description opts into displaying the declared Python default. Runtime
overrides, masked input and sensitive names stay out of that label.
Fixed positional tuples show a repeated slot and the exact count.

**Launcher help.** Native `hug --help` frames the command list in a
terminal. `HUG_HELP_PANELS` controls the presentation independently of
Python, project discovery and application markup. Redirected output stays
plain by default.

**Input diagnostics.** Named command binding errors can list public
environment fallback names. Checks can supply a public label, reject
a validated string Literal and signal a missing parameter before setup.
The runner retains the typed public reason separately from the formatted
diagnostic.

**Typed CLI help.** Command help describes collections, streams and date
formats. Boolean `show_choices` controls choice labels and automatic
suggestions. Explicit help can warn and describe inputs with incompatible
text defaults. Command execution and completion still require a valid plan.

**CLI numeric inputs.** Repeated numbers, typed tuple columns and custom
numeric parsers use the same scalar range rules. Optional parsers may
return `None`. Validation finishes before command setup.

**CLI context.** Named dispatch exposes the registered path through
`hug.console.command_name()`. A sole positional `list[str]` can accept
unrecognized flags with `hug.Argument(passthrough=True)`. Static command
inspection records this choice without running application code.

**CLI entry points.** Installed packages display the module invocation in
help when started with `python -m`. Root CLI groups can require a command,
disable shell completion and suppress command suggestions. Close matches
are listed without invoking them. An explicit `hug.CLI(default=welcome)`
runs a zero-argument root action when no command is given. Sharing the
function with `callback=` runs it once on either invocation path.

**CLI names.** [Named options](docs/named-commands.md) support explicit
spellings with `names=` in functions and groups. Help distinguishes required
arguments from optional ones. Missing inputs identify an argument or the
public option spelling. Direct Python calls keep their parameter names.

**Completion.** [Shell scripts](docs/named-commands.md#completion-without-imports-on-tab)
export static descriptions, tagged names, file suggestions and case-insensitive
choice matching without running application code on Tab. Bare
`--completion` on an application selects a script from the basename of
`SHELL`. Explicit names override this hint. Queries require the shell name
and export never edits a profile.

**Installed scripts.** [Synchronous Command](docs/named-commands.md#ship-one-installed-command)
supports sparse typed overrides, exact names, implicit values, exclusive
flags and help sections. It shares parameter metadata with the native
runner. Help panels work across both. Grouped command deprecation labels
appear in listings and detail help.

**Standalone commands.** [Script entry points](docs/first-class.md#write-a-standalone-script)
and the function-bound runner share command dispatch. Named groups preserve
their command names. [CLI groups](docs/first-class.md#add-a-second-command)
support guarded entry calls and bare command decorators with import-free
inspection. [Command help](docs/named-commands.md#write-help-for-the-command-line)
can use public descriptions, epilogs and optional Rich or Markdown rendering.
Formatted sections use borders when the rows fit without splitting labels.
Plain help wraps prose and usage at the terminal width or an explicit
`COLUMNS`, retaining preformatted examples and full option spellings.
[Typed command inputs](docs/named-commands.md#arguments-prompts-and-output)
include counting switches, explicit datetime patterns, durations, path checks and
selected Pydantic scalars. Explicit boolean values share a CLI parser across
arguments, environment variables, tuple columns and runner defaults.
A command can omit the negative switch or give it both long and short names.
Custom long forms replace the generated negative spelling in parsing as well as help.
Range help includes endpoint notation and errors identify the failed bound.
Commands can clamp numeric inputs, match string
choices without regard to case and customize help without changing direct
Python calls. Scripts support public completion suggestions,
synchronous scalar checks, parsers, default factories and an eager version label.
Public text options can opt in to checks in argument order before the
first version flag, after syntax validation. Typed input and
output streams support files and pipes. Commands can opt in to displaying
public parser inputs, file paths or the first surplus positional word in
escaped diagnostics. Text append streams can opt into opening after
authorization and before dispatch. File outputs support explicit atomic
replacement after successful command dispatch and exclusive text creation. `hug.config_dir` locates user
configuration without creating directories. Fixed tuples and repeated rows
validate each column before setup. Typed literal choices work in repeated
options and tuple columns. Ambiguous spellings fail during planning. The runner captures exact bytes and
accepts per-invocation defaults including borrowed streams, single numeric
list items and byte defaults decoded for text inputs. Live commands can
opt into empty positional words as false and skipping empty environment
variables independently. Boolean prompts
accept yes and no answers. Explicit prompt suffixes can display public
text choices or offer a declared scalar default on an empty line. Plain
boolean prompts still reject empty answers. Group help includes explicit child summaries. The
native binder accepts defaulted scalar positionals before Python's slash
and ordered environment fallbacks in the named command parser. Existing
defaulted positional-only parameters can use Option to retain a named flag.
See [the Typer comparison checkpoint](research/typer/CHECKPOINT.md) for the
recorded comparison methodology and boundaries.

**Family apps, first local trial.** The [chore board](examples/family_board/README.md)
uses the existing native form planner, Flutter draft editor and SQLite store.
Component trees with scalar forms or checkboxes use version 2. On Linux
the installed wheels passed 179 selected Python tests with nine skips.
After integration review, 100 selected installed tests passed with three
skips. Flutter analysis and 351 tests passed with one skip, including
390 logical pixels at double text scale, draft retention across row and
grid moves, and recovery after a denied submission. A version 1 client
was refused before opening a component page. A generated Flutter host passed analysis and its
smoke test. The Linux client accepted keyboard input and a checkbox edit.
Chromium at 390 pixels read those records, changed a checkbox, saved a
new item and reopened through the private launch link. A reload alone
requests that link again. Tests cover two-window conflict recovery, a
failed refresh after a write and backup verification. The optional owner
field exercise ran in a fresh folder. No newcomer timing, physical device,
remote sharing or release claim.

**Component views and Flutter interoperability.** The
[authoring guide](docs/ui-composition.md) covers the local Linux and web
clients, public session contract, Studio label edits, extension wheel
and editable Flutter host. See the [draft HOPE patch](docs/flutter-interop.patch).
These changes have no release receipt. The SDK wrapper experiment is
separate and unsuitable for general automatic SDK coverage.

**CLI integration.** The [function walkthrough](docs/first-class.md#start-with-a-function)
and [Cruft comparison](research/cli-consumer.md) apply HOPE 306 and the
Explicit API and Command Groups draft at inventory revision `30f647bc`.
Known incompatible status returns and unmatched wrappers fail registration.
Static checks report incomplete groups as unresolved. The installed
tests cover signed defaults, command clusters, public errors, denial,
subprocess streams and both console test orders. The workspace passed
772 Rust tests. All 24 installed requirements selected from these two
proposals passed across the optional dependency environments. The Linux
wheel passed offline installation. Release receipts still cover only
their original builds.

**Command policy preservation.** [Registration and defaults](docs/first-class.md#set-a-default-result-policy-for-a-cli)
now cover an existing command selected by name, in a batch or through
a decorator factory. Group requirements apply to CLI commands. Conflicting
providers and ambiguous declarations fail registration. CLI options can
supply a default distinct from Python and HTTP. Disk checks and inspection
share the same source contract for literal command settings and bounded
local re-exports. The [installed parity test](tests/test_static_cli.py)
compares that contract with live behavior, including overrides. Unknown
runtime types still need a live check. The workspace passed 770 Rust tests,
the CPython 3.12 wheel passed 167 focused tests including HTTP coverage,
and the offline wheel check passed. Cruft passed 218 tests with one existing
warning. All five help screens, direct signatures and 48 command parameters
matched the previous pass apart from added default provenance.

**Group result defaults.** The [CLI guide](docs/first-class.md#set-a-default-result-policy-for-a-cli)
covers plain function batches, explicit command overrides and inheritance
through included groups. A group copies the policy onto CLI registrations
only. An explicit output formatter wins over an inherited result policy.
The source reader reports the effective policy and its origin for literal
registrations under one root. Dynamic registration and shared child graphs
still need runtime review. The CPython 3.12 wheel passed 142 focused tests
in 13 suites and the offline installation check. The workspace passed 768
Rust tests. Cruft passed 217 tests with one existing warning. All five help
screens matched the previous experiment.

**Explicit command composition.** The [command guide](docs/first-class.md#declare-commands-beside-their-functions)
shows how to select independent `@hug.cli` functions with `app.include`.
The [composition tests](tests/test_command_composition.py) cover direct
calls, result policies, atomic inclusion and provider denial. A command
name alone works on slotted callable instances. For module-level CLI
policies on instances without weak reference support, register a Python
wrapper function. Group defaults can be set directly, but slotted
instances without a writable dictionary need a function or method for
`provide=` and `requires=`. The
[source tests](crates/hug-source/tests/commands.rs) exercise import-free
`hug inspect FILE.py --commands --json` and disk-based group checks.
Discovery follows explicit local imports and literal annotations for one
unnamed group. Dynamic bindings and mixed registration styles still need
live review. The Cruft experiment compares all five commands and 48 inputs
against Python signatures and live help. The CPython 3.12 wheel passed
137 focused tests across 13 suites. The active beta is unchanged.

**Existing Python functions as console commands.** The
[installed command guide](docs/first-class.md#adapt-an-existing-python-function-to-the-terminal)
covers registration-local options, exit statuses and inherited output.
[Console tests](tests/test_console.py) exercise JSON and path validation
before callbacks, option conflicts, terminal prompts and child output.
The CPython 3.12 wheel passed 134 focused tests across command, group,
composition, CLI documentation and static inspection suites. Cruft's five
commands use the existing Python functions directly. Runtime option maps
are for trusted command execution and live help. Static inspection does
not evaluate them. No change to the active beta.

**Local alpha integration.** The [qualification scope](docs/alpha.md) includes the shipping change. The source archive now supplies the Android runner, Dart sources, site fonts and shipping example. The human-first amendment remains a draft. Earlier receipts apply only to their recorded builds.

**Offline Python apps.** [Android setup and device results](research/mobile-offline.md)
cover ordinary files, selected tools, validation, exception recovery and
cold launch on AOSP 35 x86-64. [Selection tests](tests/test_mobile_build.py)
use the installed UI reader. The Python resource and embedded bridge have
Linux host coverage. No physical device, ARM or iOS binary was verified.

**Release qualification.** See the [proposed release boundaries](docs/hope-reconciliation.md#proposed-release-boundaries) for the shipping scope and open draft work. The [mixed project regression](tests/test_project_discovery.py) checks raw text, stub precedence, async calls, invalid input and recovery through an installed MCP client. The [proposal inventory](tools/hope/inventory.json) pins the reunited corpus. Older results below describe their own revisions.

**Native HTTP contracts.** [Regression tests](tests/test_native_http.py) cover
inherited group settings, guarded source failures, mixed service requests,
model projection, body limits, full integer tokens, middleware failures and
independent home and missing routes. One structured errors list serves
validation and built-in credential challenges. An explicit status controls
the HTTP code. The [quickstart](docs/http-quickstart.md) uses the same
TestClient response as one-shot requests. Module middleware registers
directly and bound methods register on groups. Module composition remains
available for context propagation and named command imports.

**Ordinary inputs.** [HTTP examples](docs/managed.md) and [regression tests](tests/test_everyday.py) cover unannotated HTTP inputs, POST examples, binary responses, positional CLI lists, loopback port selection and per-request timeouts. Returned functions are never implicitly executed.

**HTTP inputs.** [Request binding](docs/http-inputs.md) gathers named query and body arguments together, rejects duplicates and binds a lone record to the whole document. Routes can restrict individual sources and groups can select 422 validation. Slash redirects and text boolean parsing apply to HTTP routes by default. Explicit whole JSON bodies and strict header and cookie models enforce their declared source even in ordinary groups. [Regression tests](tests/test_http_parity.py) cover native dispatch, ASGI, OpenAPI, client forms, response projection and SQLite resource ownership. Exact error payloads, full schema equivalence and universal code-size parity remain unverified.

**Documentation visibility change.** When a module only mounts groups with
`docs=False`, `hug serve` now returns 404 for `/openapi.json`. To publish a
schema, enable documentation on a group containing the public operations.

**HTTP interoperability.** [Native HTTP tests](tests/test_native_http.py) exercise independent stream capacity, optional query contracts and error reporting. [Contract checks](tests/test_http_interop.py) cover structured JSON, model sources, bodyless actions, negotiated HEAD, POST streams and incremental ASGI ingestion. [Client checks](tools/check_openapi_clients.py) exercise multipart booleans, repeated parts and typed 400 replies. The Python client export keeps repeated headers callable using comma-separated strings. [Browser tests](browser_tests/test_application_docs.py) cover offline Swagger UI on the root and unresolved paths, alongside the existing explorer. [Trace tests](tests/test_http_telemetry.py) cover optional parent propagation, producers and detached work.

**HTTP contracts and mounted applications.** The [inventory importer](examples/inventory/mounted.py)
combines group authentication, a browser preflight, multipart requests,
a mounted schema and an explicit lifespan. [Integration tests](tests/test_http_contracts.py)
exercise successful and denied requests, validation before writes, upload limits,
custom headers, opt-in HEAD, response cookies, background tasks and
[public schema metadata](docs/application-openapi.md). [Typed inputs](docs/pydantic.md),
[provider planning](docs/providers.md), [uploads](docs/http-uploads.md) and
[observability](docs/telemetry.md) share the registered HTTP operations.
See [the host comparison](docs/asgi.md#mount-inventory-under-an-existing-app)
for deployment boundaries. OpenTelemetry, third-party model libraries,
remote MCP and the parent ASGI host remain optional.

**Combined local integration · under review.** The nine feature histories
share one core and separately installed providers. The aggregate extras
`all` and `everything` use the same requirements. The base wheel stays
independent. Static website export uses `--static` or `--hybrid`, while
`--platform web` packages a bespoke application. Desktop runs use Flutter.
The [protocol tests](tests/test_protocol_hooks.py) require the original
operation's adapter policy even for a partial. The [schema tests](tests/test_managed.py)
exercise invocation-local field ownership on Marshmallow 3.26 and 4.4.
Only 3.26 provides inferred fields. The [extension proposal](../HOPE/drafts/HOPE-9999--Hug-Extensions.md)
remains a draft at `2ae7dcdc3ec5dca382e55a27a27082f69788fae1`.
Prior feature measurements below describe their own revisions.

**GraphQL · experimental local implementation.** The
[interface draft](../HOPE/drafts/HOPE-9999--GraphQL-Interface.md) at
`35f1df2c5a57e1b0cfa157b64b1abbf9bd78ec4c` remains under review. See the
[build and migration guide](extensions/graphql/README.md), [inventory SDL](extensions/graphql/examples/inventory.graphql)
and [synthetic BenefitPredict SDL](extensions/graphql/examples/benefit.graphql).
Use the matching development core wheel. Older builds with the same version
lack the protocol and transport hooks.

The [loopback tests](extensions/graphql/tests/test_protocol.py) check one
authenticated batch over 100 parents per user, cancelled subscription
cleanup and typed module and stub calls. The [schema tests](extensions/graphql/tests/test_schema.py)
cover denial, masked partial errors, composition, managed effects, limits
and sibling cancellation. The [command tests](extensions/graphql/tests/test_cli.py)
run file, project and package discovery, REST coexistence and an opt-in
headless Chromium keyboard trial. Build from a copy and run tests outside
the checkout with `python -I -m unittest discover -s tests -v` from the
extension source. Run `mypy --strict client/client.py` there for the stub.

For parity run `python -I tools/check_protocol.py` and
`python -I tools/check_community.py --base-only` in a disposable installed
environment. The former builds, installs and removes an independent line
protocol. The latter checks the existing community extension with core
adapters. Run `python -I tools/check_extension_boundaries.py` and
`cargo test --locked --workspace` in the checkout. The
[public hook tests](tests/test_protocol_hooks.py) exercise isolated provider
lifetimes, host checks, contract binding and projection without GraphQL.

Limits include conservative inference, source-only check diagnostics,
manual restart in protocol dev mode and cooperative timeouts. The editor
does not consume subscription streams. Streaming uses one POST per
subscription. No remote service, deployment or beta changes were tested.

**Human-first authoring · draft, local trials.** See the
[guide](docs/authoring.md), [proposal](../HOPE/drafts/HOPE-9999--Human-First-AI-Assisted-Development.md)
at HOPE revision `c5dabbbd01579b61d0e175d2a6a7eb5556aebb66` and
[evaluation](ai/BENCHMARK.md). Check the installed wheel with
`python -I -m unittest discover -s tests -p test_authoring.py` and the
optional MCP SDK. The [provider rehearsal](extensions/review/README.md)
uses a copied extension wheel and a fake. Test with
`python -I -m unittest discover -s extensions/review/tests`.
Run `python tools/hope_status.py --verify --requirement 301-authoring --wheel WHEEL`
to associate the evidence with the installed package. [Local completions](ai/evidence/README.md)
include cross-model handoffs with guide revision 2. The independent review
of `d9f90868` prompted changes to file handling, confirmation, checks and
trial design. Autonomous agent and human comprehension studies remain open.

**Extensions and managed tasks · partial, local review.** The
[extension boundary](ARCHITECTURE.md) and [queue guide](extensions/tasks/README.md)
track [Hug Extensions](../HOPE/drafts/HOPE-9999--Hug-Extensions.md)
and [Managed Tasks and Workflows](../HOPE/drafts/HOPE-9999--Managed-Tasks-and-Workflows.md)
at HOPE revision `3169ced93cc56eb858588e96a1b6491de588098b`. Both remain drafts.
The [API interval tests](tests/test_extensions.py) cover an API 1
community wheel and API 2 runtime binding. The [workflow tests](extensions/tasks/tests/test_queue.py)
reject incomplete calls before queueing any node, interrupt waits on
cancellation or lease loss and check that deferred continuations leave
room for runnable siblings. The [worker interruption tests](extensions/tasks/tests/test_wait_crash.py)
kill a process while it waits on another job. Only the explicitly
repeatable waiter can recover by retrying. The [composition tests](extensions/tasks/tests/test_composed_jobs.py)
defer value checks until a future resolves.

Start with the [installed extension guide](docs/extensions.md). Run
`python -I tools/check_community.py --studio --tasks` in a disposable
environment with build tools, core, tasks, Studio, Flutter, MCP and
Playwright Chromium. Run `python -I -m unittest discover -s extensions/tasks/tests`
for the queue. The [community wheel checks](tools/check_community.py)
build the guide's decorator outside the checkout. They verify a constrained
integer type and compare a returned progress summary in Python, CLI, HTTP,
HTML, native, TUI, Flutter, Flutter web and MCP. They repeat the adapter
checks with the extension disabled. This covers returned values. Live
progress is checked separately through a subscribed MCP client, a Python
execution callback and [two simultaneous jobs](tools/check_community_tasks.py)
in private queues. The jobs pause after their first partition. Cancel
one and release both. Only the other job may read the second partition.
The [iterator tests](tests/test_extensions.py) also cover cancellation
before delayed iteration, during a read and when a sized source signals
exhaustion. A blocked source must still cooperate. An independent CLI
worker records progress for replay.

Run `python -I tools/check_community.py --base-only --tasks --live DIR`
with an extracted task sdist as DIR and the SDK installed. The
[live check](tools/check_community_live.py) holds one community job at
27% and 63% until a Python follower, CLI logs, a terminal PTY, HTTP SSE
and MCP all observe it. The [event sample](extensions/tasks/examples/dashboard/events.py)
uses synthetic loopback identities. Revoke observer access while idle,
check that local ownership continues, then restore scope and test replay
and invalid offsets through both HTTP and MCP. A watch occupies the stdio
server until it ends. The MCP `history` tool returns one page using the same offset as HTTP,
including a heartbeat at the live edge. The dashboard limits projected
results to nonnegative row counts.
For local Linux rendering replace `--base-only` with
`--studio --desktop-python /usr/bin/python`. The [rendered trials](flutter/check_task_activity.py)
use separate jobs for HTML, Flutter web and isolated native Linux.
These three live rendering trials are outside the base CI run.

The [stream tests](tests/test_streams.py) cover sync and async teardown.
A provider failure during cleanup takes precedence over a generator's
public correction. A late correction interrupts the response without a
separate server diagnostic. Python converter failures on protected routes
can still produce a private 500 where a plain stream returns 400. Use a
native field bound for validation before provider acquisition.

The [import checker](tools/check_extension_boundaries.py) scans the
checkout and accepts wheel and sdist patterns. The [regressions](tests/test_extension_boundaries.py)
also run from the core source archive. Flutter and the alternate Studio
build check packaged Python before copying their wheels. The
[Flutter packaging tests](tests/test_flutter_wheel.py) verify that a
private import leaves the output directory without a wheel. The
[host regression](designer/flutter/test_web_host.py) overrides the
public `hug.rendering.MAX_ITEMS` to check repeatable text fields.

The static extension inspector identifies direct annotations.
Use explicit interface inputs to check the type's runtime constraints.
Named example planning cannot derive those constraints from wheel code.
The [case review](tests/test_fixture_case.py) binds the effective extension
selection. [Authoring](tests/test_save_example.py) checks for changes again
before saving. The [SDK fixture](tests/test_fixture_mcp.py) checks that the
disposable server sees only the extension settings from the project file.

The [interruption](extensions/tasks/examples/kill_write.py) and
[partition refresh](extensions/tasks/examples/refresh.py) exercise recovery
after process death. The refresh kills two independent POSIX workers and
checks four partitions before a single local publication. Regression tests cover denied stacked calls, lease loss
and scheduled dependencies with uncertain writes. An operator still needs
external evidence before reconciliation. The [report](extensions/tasks/examples/report.py)
checks projected output on seven interfaces. The [management example](extensions/tasks/examples/manage.py)
exercises cancellation, history and resume there with a new private queue
per call. Use `hug test manage --interfaces` from the examples directory.
Installed CLI tests cover project plans and job-specific Unix claims.
Loopback HTTP tests use synthetic identities. Queue tests also cover nested
dispatch after a lost acknowledgment, abandoned input leases and event-loop
refusal before claim. The [Flutter source build](extensions/flutter/README.md)
and [Studio archive](designer/tools/source.md) produce separate wheels
from unpacked sources. The [persistent dashboard](extensions/tasks/examples/dashboard/board.py)
shares a private queue across client processes. Run
`python flutter/check_task_board.py "$(command -v hug)"` in a prepared Linux
environment for a browser retry and a native resume. The [client suite](extensions/tasks/tests/test_dashboard.py)
checks HTTP observer denial and MCP recovery. The [service example](docs/use.md)
selects a backend, reviewed interface and configuration validator. Run
`hug extensions check` for static binding diagnostics. Re-exports still
require runtime verification. The [tool tests](extensions/tasks/tests/test_plans.py)
exercise `hug mcp --extension hug-tasks --preview` and SDK calls against
a named plan without disclosing arguments. The [observer page](extensions/tasks/examples/dashboard/overview.py)
uses a read-only widget in Flutter and the terminal. The [live page](extensions/tasks/examples/dashboard/live.py)
uses a one-second table refresh with separate permission checks for listing,
inspection and events. Run `python flutter/check_task_activity.py "$(command -v hug)" DIR`
with the unpacked task source as DIR. This exercises two Chromium clients.
Use the system AT-SPI Python with `--desktop` for isolated native Linux.
The [PTY test](tests/test_tui_pty.py) exercises the same revocation during
a live job. Native and browser Studio show
declared documentation in [F8 panels](designer/tests/test_extension_panels.py).
The [Flutter Studio rehearsal](designer/flutter/rehearse_panels.py) checks
the project dialog before and after extension removal on a separate build.
The [installed Studio driver](designer/tests/task_interfaces.py) reviews and
runs one workflow case through nine adapter selections. Flutter and terminal
session verdicts are separate from rendered UI checks. The [SQS tests](extensions/tasks/tests/test_sqs.py)
use a stub and a loopback emulator with an unsigned SDK. Four competing
pollers share a private SQLite database in the [scheduler test](extensions/tasks/tests/test_queue.py).
The [named service](extensions/tasks/tests/test_remote.py) checks two
competing claims, cancellation, lost responses and a write that remains
uncertain on a second claim. [Live events](extensions/tasks/tests/test_events.py)
exercise resumption, revoked access and 40 abandoned HTTP readers.
[Completion](extensions/tasks/tests/test_task_completion.py) runs Bash
without Python on Tab. The other three shells have generation checks only.
Install the matching development core before updating the task wheel.
[MCP notifications](docs/mcp.md#follow-a-tool-call) send increasing
fractions only to subscribers. The SDK test waits for the observer before
completing the job. The [cancellation regression](tests/test_mcp.py)
checks that a second call can run in the same session after the first
handler leaves its cleanup block. Successful calls also leave inherited
contexts usable without late notifications. The [account tests](extensions/tasks/tests/test_principals.py)
exercise two private stores behind one loopback service, reject misrouted
requests and abort timer advancement after enqueue. A replacement poller
must observe either the entire transaction or none of it. The [kill test](extensions/tasks/tests/test_scheduler_crash.py)
interrupts a scheduler with a dependency graph in flight and starts six
replacements. Each step runs once. The [recurrence tests](extensions/tasks/tests/test_recurrence.py)
cover an obsolete timer write, competing operator reviews, a zone change
and claims by workers with stale or incomplete registrations. A missing
or changed rule on a registered timer stops the whole foreground worker
before it drains the queue. [Review existing timers](extensions/tasks/README.md#review-stored-timers)
before upgrading. The [composed task tests](extensions/tasks/tests/test_composed_jobs.py)
stop dispatch between loaders on cancellation, timeout or lease loss and
still drain an independent job. The [CLI tests](extensions/tasks/tests/test_cli.py)
cover public loader inputs, runtime timers, Ctrl+C and EOF. The MCP suite
checks cancellation during a loader whose cleanup returns a value.
Cross-host scheduling and production tenant isolation remain unverified.
The live page samples progress.
Use event replay for full history. Dashboard lists are snapshots. In
`hug tasks --ui`, `watch N [OFFSET]` follows a job from the displayed
list. Named services take a full ID. The [local](extensions/tasks/tests/test_cli.py)
and [service tests](extensions/tasks/tests/test_remote.py) use a
[private terminal](extensions/tasks/tests/dashboard_pty.py) for interruption
and resumption. The POSIX session reads its header from a pipe and commands
from the terminal. A cancel typed during a watch must never run after the
job finishes. The optional service operation for
`hug tasks logs ID --follow --after COUNT` resumes across pages and
stops after a denial. Tests withhold an entire malformed page, revoke
access while a worker runs and cancel a remote follower via MCP without
cancelling the job. These changes have local evidence only.

**Signature composition · draft.** The [tutorial](docs/signature-composition.md) follows the [unnumbered proposal](../HOPE/drafts/HOPE-9999--Function-Signature-Composition.md). Tests in `tests/test_composition.py` and `tests/test_composition_interfaces.py` compare Python binding, static review, command dispatch, service contracts, HTTP and MCP. The terminal PTY and `flutter/check_composition.py` exercise the article form. The initial scope covers literal same-module loaders with concrete return classes.

**Bespoke applications · partial, experimental.** The [acceptance matrix](docs/unique-apps.md) separates the eight local trials, independent review findings, simulated phones and unverified platforms. The two HOPE-9999 proposals are drafts.
The [portable form trial](docs/unique-apps.md#nullable-inputs) distinguishes
omission, an explicit None and typed values for public scalar inputs and
choices, including [local dates and times](docs/temporal.md#compose-a-form). Projection stays import-free. The form needs an explicit route
before submission.
Both Studio hosts [move keyed components into existing or new groups](docs/unique-apps.md#moving-components-between-groups) and review stale placements without rewriting Python.
The [Linux terminal installer](docs/unique-apps.md#terminal-runtime-and-installer) packages Dispatch and Orbit with a supplied Python runtime and local wheels.
Ledger and Pulse can [bundle a private Python group](docs/unique-apps.md#private-linux-service) on Linux with explicit action and feed grants.
Linux builds include an [on-demand signed updater](docs/unique-apps.md#updating-from-a-signed-linux-directory).
It uses a local release directory and caches verified builds for offline rollback.
[Web releases](docs/unique-apps.md#web-release-consistency-and-rollback) verify the whole offline asset set before activation.

**Managed effects · experimental, local review.** Start with the
[checkout tutorial](docs/managed-effects.md). The implementation and
draft HOPE are candidates for review. Approval remains in trusted Python.
An effect rehearsal runs imports and ordinary I/O. It cannot roll back a
successful charge. See the [interface evidence](#managed-effects-evidence).

**Desktop renderer retirement.** Flutter owns desktop launches. The browser
editor remains available separately. The old `native` extra, widget modules
and renderer-specific drivers are removed. Prior Qt results below describe
historical builds. Use [Flutter installation](packaging/flutter.md) and
[Studio](designer/flutter/README.md) for current checks. Fixture, policy,
application binding and image-mount checks remain independent of widgets.
Project aliases retain their scoped catalog through the Flutter handoff.

**Managed calls.** [HTTP routes](docs/managed.md) use one request binder and response format. Invalid declarations fail during application planning. [Tests](tests/test_managed.py) exercise credential challenges, validation, middleware and cleanup. The [service
guide](docs/use.md) exercises an external scalar contract across local,
HTTP, Unix, MCP and an offline AWS adapter. Qualification requires installed
wheel tests, explicit policy and projection, an import-free stub, static
negative calls, drift refusal before submission, no write replay and
documented transport costs. Local, HTTP and named MCP also exercise closed
TypedDict records against public dataclass projections. Explicit Path
contracts round-trip native paths on these three transports. A description
alone keeps plain text. Route requirements gate native field errors.
The installed managed-call tests cover bound method predicates in Python,
CLI and HTTP, including denial before dispatch and a withheld result after
one invocation. Local guarantees see the supplied positional and keyword
values even when a default exists.
Managed Python calls convert annotated variadic items individually. The
local variadic differential records the Hug 2 positional failure and
unchanged keyword values. The HOPE 332 rule tests cover omitted positional
defaults and empty variadic groups in predicates and result guarantees.
Independent wire converters report all declared field corrections together.
The archived test for these messages passes on a fresh router. Raw exception
text stays private. Timed ASGI callbacks retain capacity until cleanup after HTTP 504.
Mounted versioned operations share their published paths with typed Local and
HTTP clients. Version diffs retain literal version-like path segments.
Local, HTTP and named MCP clients distinguish omitted keys from nulls,
including on defaulted record fields. They check nullable results against
the published schema before dispatch. An eleven-request differential checks
versioned exception handlers, exclusions and custom missing-route responses.
Two local oracle probes check ordinary contextual converters, Marshmallow
loading, structured field errors, output transforms and cleanup. Installed
tests exercise overlapping async calls, two threads validating a shared
lazy schema, validator identity and nested HTTP validators.
CORS preflight responds with 204 for allowed requests. Credentials require
explicit opt-in. ASGI concurrency is opt-in and bounded to eight calls.
Version selection now covers bare-only routes, numeric zero, version
injection and import-free path alias expansion. Eight additional calls
match the frozen oracle. Wildcard version lists require migration.
Homogeneous scalar tuples now share bounded array validation with lists.
Explicit Local, HTTP and named MCP client contracts reconstruct tuples.
Flutter and terminal editors submit repeated text for native item conversion.
PATCH body fields can preserve a Python omission sentinel independently
of nullability. The shared binder, OpenAPI, Local and HTTP clients keep
omission distinct from null, false, zero and empty arrays.
Typed clients compare string Literal and Enum choices before submission.
Local and HTTP accept explicit flat Pydantic inputs without dumping the
model. MCP advertises the allowed return choices. Client stubs use Literal
without importing the service. Model reconstruction remains unsupported.
Historical Hug 2 comparisons under `tools/hug2` describe an earlier revision.
They are not an acceptance test for the current HTTP API.

**Project discovery · local rehearsal.** [Selection and migration](docs/project-discovery.md) extend the proposed file rules per module. Installed checks in `tests/test_project_discovery.py` cover static boundaries, collisions, CLI, HTTP, reload and optional MCP. The shop returned 50.0 on an isolated native display, headless Chromium and a terminal PTY during development. Integration and beta activation remain separate.

**30 December 2026 · [Level Zero](docs/level-zero.md), local draft.**
The proposal at HOPE `ad6c18d` remains separate from the accepted inventory. The
[installed checks](tests/test_level_zero.py) exercise direct-file selection,
CLI isolation, HTTP and MCP stdio. Chromium, a private Linux Wayland display
and a terminal PTY returned the one-line greeting. The browser also disabled
Run while busy, withheld an exception and accepted another submission.

Script HTTP routes now use the normalized file stem. Swagger UI at the
root shows the module docstring without executing the operation.

The local Linux CPython 3.12 build at `5439fd0a1` passed 772 Rust tests,
formatting, Clippy, Ruff and extension boundaries. Building the wheel
from the sdist and running `tools/check_wheel.py --forms` verified a
146-file manual. The installed wheel passed 144 focused checks, 65
Flutter bridge tests and 24 additional docs, packaging and HOPE checks.
A broader run selected 244 tests. All seven skips passed separately
with hug-tasks, mypy or a base-only environment. Counts overlap.
Running test_first_class immediately before test_console in one interpreter
reproduces two failures with the base Python sources at `2586d8143` too.
The reverse order passes. Neither suite was modified.

Script cancellation tests covered HTTP disconnect, MCP cancellation,
terminal quit and POSIX host signals. The HTTP host stopped before a
delayed write under SIGINT, SIGTERM, SIGHUP and SIGKILL. An independent
recheck of `5439fd0a1` found that a terminal prompt could stop the watcher
and defeat the timeout. At `b26392683` the supervisor and script each
start in a separate POSIX session. A controlling PTY test observed EOF
from getpass. A stopped group timed out and its leader was reaped.
A group SIGTERM returned 143 and cleanup stopped a descendant that ignored
the signal. Closing a Flutter web tab can leave an accepted run in progress.

The rebuilt sdist and wheel passed the forms and installed-file checks,
146 focused tests and 65 Flutter bridge tests. Chromium, Linux native,
PTY, HTTP, MCP stdio, all four host signals and the 772 Rust tests passed
again. With three warmups and 20 paired launches on this shared machine,
median time was 13.2 ms for Python and 175.3 ms for hug run with warm
caches. The first installed batch measured 11.9 and 261.8 ms. Hug checks
source and project policy and starts a supervisor and a fresh interpreter.
No Windows, macOS, mobile or release qualification.

**Local candidate · [One file, six interfaces](docs/six-interfaces.md).**
File discovery uses independent registrations, an optional explicit pin and
source previews. The installed progression tests cover command dispatch,
HTTP, OpenAPI, MCP stdio and protected wrappers. Local Linux trials verified
desktop, browser and terminal input and results on plain, stacked and shared-core files.
These changes are proposed for review and leave the beta unchanged.

**29 December 2026 · [APIs and commands](docs/first-class.md).**
The task branch adds explicit HTTP methods, grouped registrations, response
contracts, native client tests, console entry points and interactive local
OpenAPI documentation. Inventory exercises loopback and in-process dispatch.
The CLI runner and installed script share command execution. HTTP and CLI
remain separate choices. Optional model integration and the local ASGI
bridge have additional dependency and transport limits. Qualification is
revision-specific. No change to the active beta.

The optional [MCP HTTP adapter](docs/mcp.md#opt-into-streamable-http-on-asgi)
serves named registrations through the ASGI protocol hook. The
[in-process client tests](tests/test_mcp_http.py) used SDK 1.30 on Linux
with CPython 3.12. They cover authorization on each POST, private fields,
unselected tools, invalid arguments, masked failures and module teardown.
This trial used stateless JSON without a listener or remote deployment.

Opt-in [OpenTelemetry HTTP traces](docs/telemetry.md) use the matched
native route and application-owned tracer. The installed Linux CPython
3.12 wheel passed [eight checks](tests/test_http_telemetry.py) with SDK
1.46.2 and its memory exporter. They cover loopback, ASGI, TestClient,
redaction, provider denial, failed cleanup, queue saturation, deadlines
and default dispatch without OpenTelemetry. Each request starts a fresh
trace. Remote export and instrumentation cost remain unverified.

Native [HTTP responses](docs/http-responses.md) accept one best-effort async
callback per successful result. Installed client and loopback checks in
`tests/test_http_background.py` cover projection, failure, bounded admission
and cancellation before application teardown. Delivery to the peer and
durable execution remain outside this contract.

Native [loopback WebSockets](docs/asgi.md#serve-the-same-text-callbacks-on-native-loopback)
use an explicit group. Both native and ASGI hosts accept fixed text
callbacks or opt-in [sessions](docs/asgi.md#send-updates-independently-of-incoming-messages).
Installed Linux wheel tests in `tests/test_native_websockets.py` and
`tests/test_asgi.py` used websockets 17.4 and Starlette 1.11.2. They cover
typed paths, denial before upgrade, binary and text push during a pending
read, limits and disconnect cleanup. Separate waiting-session trials on
both hosts closed with 1001 at 60 seconds. Application code owns access
and every outbound message. Native loopback requires no ASGI packages.
No native proxy, automatic discovery or public deployment support.

**28 December 2026 · [Float example guidance](docs/fixtures.md#when-a-whole-number-should-be-a-float).**
Saved example checks and interface plans flag explicit integers passed
to float parameters. Direct Python still receives the original literal.
With inline and adjacent annotations, an installed type-sensitive test
failed only the Python adapter for `10`. Writing `10.0` passed Python,
CLI, in-memory HTTP, TUI, Flutter and MCP. Flutter web requires loopback
and was excluded from this offline run.

**28 December 2026 · [Local object sessions](docs/objects.md).**
The development branch adds reviewed constructors, retained results,
method calls, bounded previews, explicit conversions and Python export.
Desktop, browser and terminal clients share a private worker. A reset
discards the current objects. Unreviewed inputs, unsupported call shapes
and ambiguous declarations can require a handwritten wrapper.
See [proposal status](docs/hope-verification.md) for verification steps.

**28 December 2026 · [Terminal explorer](docs/terminal-explorer.md).**
Typing filters module and declaration lists immediately. Reviewed standard
library calls run after an explicit Run action. Installed code still needs
approval, with a checked option to remember it for this callable, origin
and revision until forgotten or the explorer exits. The updated local
preview passed 73 installed checks, including Linux pseudo-terminal runs
for dotted search, input correction, one-time approval and revocation.
The graphical clients and active beta were unchanged.

**28 December 2026 · [Explorer docstrings](docs/explore-python.md).**
Source and stub prose takes precedence over selected offline CPython 3.12
docstrings. Only existing standard library declarations receive fallback
text. Installed package discovery stays import-free. In a separate local
installation, 66 Python checks and 29 Flutter explorer widget tests passed.
Linux and Chromium showed, hid and restored help for `math.sqrt`,
`statistics.mean` and `idna.encode`. Expanding the mean examples in
Chromium sent no execution request. Example recognition uses common
headings, fences and doctest prompts. Custom documentation formats may
still mix examples with prose.

**28 December 2026 · [Python ecosystem milestone](ECOSYSTEM.md).**
The installed-library explorer, form catalog, terminal and Flutter hosts
share static descriptions. Try `hug library statistics.mean --only`
or [review input and result conversions](docs/adapt.md) with
`hug adapt idna.encode --guide`. The [TypedDict input contract](docs/typed-dict-inputs.md)
includes object schemas for explicitly selected HTTP and MCP operations.
The [public interface runner](docs/fixtures.md)
can replay selected return assertions. The local beta upgrade has been
rehearsed in isolation. See the milestone for the tested build scope.

The [library input examples](docs/explore-python.md#omit-a-default-or-pass-an-empty-value)
distinguish omitted inputs, empty text and explicit null. A disposable
CPython 3.12 wheel passed 80 focused tests including CLI, loopback HTTP,
MCP and terminal checks. All 27 shared Flutter explorer widget tests
passed. Native and browser hosts were not launched for this change.

**28 December 2026 · [Local integration trial](MILESTONE.md).**
The [standard library explorer](docs/explore-python.md) shares the
interpreter catalog and [offline stub reader](docs/type-stubs.md) across
terminal, native Flutter and browser. Only selected operations can run.
Try [local MCP](docs/mcp.md), [reviewed example authoring](docs/save-example.md)
and [source bundles](docs/application-sharing.md) in a clean environment.
The [optional editor](docs/studio-trial.md) remains separately pinned.
Existing beta installations remain unchanged.

**28 December 2026 · [First-class terminal applications](docs/terminal.md).**
The development wheel includes the shared Python session adapter for Linux
curses. Tests exercise the fictional SQLite journal, reference selection,
revision-bound correction, linked refresh, guarded access and stale review.
The [joint checklist](docs/terminal-acceptance.md) tracks incomplete parity.
This is separate from the installed beta and private Household Clock client.

**27 December 2026 · [Local terminal apps](docs/terminal.md).**
Clickable site tabs, actions and modal prompts work alongside keyboard
shortcuts. A terminal rehearsal switched between Quote and Packing guide
and preserved a draft. A fictional journal exercised wrapping tabs,
masked sign-in and a confirmed timer start. Eight installed tests passed.
The experimental Linux curses host shares application sessions with
Flutter. A display-free terminal exercised a named function and a public
page. A draft survived a resize, one submit cleared its field and the
reader ran once more. Installed tests cover pre-import nonterminal refusal,
cancellation, invalid input and failed-read recovery. This is a separate
development installation. Target-specific graphic layouts remain with
the graphical clients.

**27 December 2026 · [Reviewed numeric focus](flutter/NAVIGATION.md#focus-a-reviewed-numeric-page-location).**
Isolated core bba07a58 and renderer 9865ae1c passed 13 contextual launches
each on Linux and Chromium, including heading, dotted input, submit button
and idle result on a numeric page. No form dispatched. The bridge suite
passed 26 checks, including pre-import refusal of opaque addresses and
post-import refusal of a replaced form key. The CLI passed 13 tests.

**27 December 2026 · [Nested heading focus](flutter/test_context_live.py).**
Isolated renderer 5b27a5ec with core wheel 68a87c6d passed nine contextual
launches each on Linux AT-SPI and Chromium. The selected History heading
inside Workshop received focus directly. No form submitted. Each automatic
module read once and page forms did not read. Flutter analysis and 193
application widget tests passed.

**27 December 2026 · [Flutter clear on success](flutter/test_clear_live.py).**
With core 68a87c6d, Chromium retained a stale accessible message on
d7db95e8. Renderer 43b136fb cleared the unfocused textbox without a click,
retained the email and issued one submit and one refresh. Flutter analysis
and 192 application widget tests passed. Isolated installation only.

**27 December 2026 · [Unique text](docs/unique.md).**
Development wheel 68a87c6d passed 152 installed Python tests including
12 focused uniqueness cases with network isolation. SQLite and Moto
DynamoDB were exercised. Chromium retained a duplicate draft and refreshed
only on accepted writes. The Rust source suite passed 357 tests. This
does not establish hosted AWS or device behavior. The owner kit is unchanged.

**27 December 2026 · [HOPE 335 linked journal](docs/linked-journal.md).**
The isolated installed core passed 124 Python checks across storage, references
and synchronization, including 20 linked cases split between SQLite and Moto.
Both studio hosts inspected the fictional records without opening the database.
Independent Linux and Chromium clients reopened the synchronized local cache.
Rust revision eedfbc9c passed 355 source tests, including recognition of
linked replicas using an unambiguous sibling model. No live service,
physical phones, personal data, beta or installer changes were involved.

**27 December 2026 · [QuickPython menu](PERSONAL_PLATFORM.md#quickpython-menu).**
The optional companion supplies an explicit command manifest, without
changing the core wheel or importing project code for discovery.
With the local plugin build and beta pair eee5a44b / 84c2656f, a disposable
function returned 42 and a registered command returned 125 through the menu.
Studio and the Flutter app presented frames on a virtual Wayland desktop.
This did not test interactive editing in Studio or change the pinned kit.

**27 December 2026 · [HOPE 334 development experiment](docs/portable-persistence.md).**
An isolated installed wheel passed 19 synchronization and 83 storage
checks with external networking disabled. The same fictional journal
produced identical output on SQLite and Moto DynamoDB. The gateway
tests simulated identity claims. Six Rust source tests passed separately.
No AWS deployment, physical phone trial or beta switch occurred.

**27 December 2026 · [Personal application platform](PERSONAL_PLATFORM.md).**
The [private Linux beta](PERSONAL_PLATFORM.md#responsive-linux-update) is active on
eee5a44b with renderer eb76f079 and studio 84c2656f. The prior pair was
d5181998 and 59d9bef1. A fresh download passed checksum verification,
QuickPython startup and the standalone browser resize test.
Read the [morning walkthrough and verification record](PERSONAL_PLATFORM.md#morning-handoff--27-december).
See the
[private proxy rehearsal](research/flutter-private-proxy.md),
[reviewed page launch checks](research/flutter-reviewed-launch.md) and
[restore guide](docs/workshop-backup.md) for separate checks on development
revisions. Existing shells keep their previously loaded packages.

The [Flutter-first checkpoint](FLUTTER_FIRST.md) uses core be2eac09 and
studio 81f678de. New beta terminals use Flutter for apps and studio.
Desktop apps and Studio now use Flutter. The Qt adapters and native dependency extras have been removed.

The current priority is [private beta 1](PRIVATE_BETA.md). Production gates remain open.

**26 December 2026 · [Foundation](FOUNDATION.md).** Linux core 5d325709
and studio b7a20553, protocol 28, Flutter 2d5062306556acc5. Rust workspace
588 tests, studio 163, installed selection 54, Flutter bridge 24 and two
studio bounds tests passed. Chromium at 375px retained a rejected draft,
saved, refreshed and corrected a row, then refused a stale correction.
WebKit reopened the same SQLite file with one row at revision 2.
Flutter Chromium refused negative shipping before invocation and accepted
zero. Desktop Flutter exercised greeting, shipping and a persistent board.
The paired update and rollback preserved a scratch edit and the SDK.
No phone, deployment, timed human or full Flutter journal claim.

**26 December 2026 · Independent execution.** Core ce4d314b, Studio
c04b15d5 and protocol 28. Start with the [guide](MORNING.md) or
[acceptance evidence](research/execution.md). Draft HOPE-9999 at
3b10d5da remains unaccepted. CLI, Qt, HTML and Flutter select a trusted
worker or private Lambda independently. A temporary live deployment was
verified and removed. The final numbered invocation path is SDK-tested
only. [Execution](EXECUTION.md) and [deployment](DEPLOYMENT.md) describe
limits and permissions. No public deployment or production claim.

**26 December 2026 · Overnight workshop.** See [the guide](examples/workshop/MORNING.md)
and [acceptance results](research/overnight.md). Core 82936ec9, Studio
c04b15d5 and Flutter source 32981305 retain protocol 28. The workshop
exercises revision-checked SQLite edits, two-writer refresh, local dates,
a private loopback trial, static layout explanations, source examples and
experimental boundary rules. Android emulator and on-device interpreter
checks are separate. iOS remains unbuilt. Earlier dated notes describe
their respective revisions.

Source of truth for the specifications is [HOPE at 46d8a47](https://github.com/hugapi/HOPE/tree/46d8a475c674bead3538405f52ce560e2213c906/all).
Read each numbered document for its complete contract. This table maps intended
owners to remaining gates. A path is a plan until evidence is recorded below.
The [owner walkthrough](research/usability/owner.md) supersedes earlier
plans for external participants across every milestone. No human outcomes
have been recorded. Code review and automated verification continue.

**Protocol 28 archive checks.** The same Linux wheel at `f3749662` ran on
[CPython 3.11–3.15](research/interpreters-f3749662.md). The [three-engine
replay](research/browser-f3749662.md) retains one expected WebKit keyboard
failure. The [fresh CLI comparison](benchmarks/beta-comparison.md) records
five runs and the host conditions needed to interpret them.

**Local launches, protocol 28.** Use `hug ui` and `hug web` for an
application and `hug design` and `hug design --web` for the editor.
[Command tests](tests/test_web_command.py) exercise both argument orders,
an inert preview, a protected fixed start without a home page and an API
that remains unavailable. The browser worker receives a start path as
well as a launch preference. Older workers must stop before import.
[Session measurements](benchmarks/page_sessions.md) and the
[capacity rehearsal](research/session-limit.md) distinguish read-only
visits from forms.

**Desktop default, protocol 26.** Both `hug ui` and `hug design` choose
native unless the caller requests the browser. The studio handoff now
always names the renderer. The Linux development wheel passed 115 of 118
desktop cases with three skips in the desktop suite, including a native
board alongside its browser version. [Public page startup](research/native-opening.md)
also covers cancellation while Python is busy. The [frozen pair](research/studio-pair26.md)
passed both preview checks. See [upgrade and rollback](research/protocol26.md)
for the development wheel. Platform checks and the owner walkthrough
remain separate release gates.

**Numeric input and review.** Browser forms now validate the original
text for integers and floats. A keyboard test exposed a comma being
discarded before submission. [Native and web checks](research/studio-pair26.md#numeric-correction-kit)
cover the local development pair. [WebKit](research/webkit-fragments.md)
still has a script-free fragment navigation limitation. The
[rejection trial](benchmarks/invalid_weight.md) independently counts
Python entries for JSON numbers and strings.

**Platform and fixture follow-up.** [Hosted checks](research/release-evidence.md#desktop-platform-rerun)
passed on Windows, Intel and Apple silicon Macs, and Linux for
`59914a06`. Later Linux builds cover explicit [nested field corrections](docs/fixtures.md#test-a-field-inside-a-record)
across four adapters, [table outcomes](docs/profile.md), Qt startup before
project import and [installed file verification](packaging/upgrade.md).
These checks do not replace a candidate run.

**Shared application behavior.** HOPEs 306 and 319 now cover
[CLI formatters](docs/commands.md#format-a-command-result) and review
of CLI output modes. HOPE 309 supports [paged adapters](docs/table-options.md#reuse-a-paged-reader)
with stored attributes and bounded rows. HOPEs 305 and 326 distinguish
blank choices and refuse [ambiguous web line endings](docs/enums.md).
HOPE 323 now includes [component action outcomes](docs/profile.md).
See [integrated evidence](research/release-evidence.md#from-a-fresh-install-to-a-working-board)
for platform scope and the builds used.

| HOPE | Gate and owner | Required evidence and documentation still owed |
| --- | --- | --- |
| 0, 1 | M0 process | Keep index and decisions in HOPE. Record substantive design changes before implementation. |
| 2 | M0 workspace | Inspect dependency graph for single workspace, modular Rust boundaries |
| 3 | M4 providers | Untrusted inputs cannot replace providers, cleanup and access tests plus guide |
| 4 | M2 adapters | Idiomatic name mapping, collisions and unsupported input diagnostics |
| 5 | M2 types | Python annotations, conversion and help match documentation |
| 6 | M2 binding | Omission, explicit null, zero and false cases in every adapter |
| 7 | M5 testing | Isolated examples only, no inferred permission to call |
| 8 | M0 contributors | Format, lint and contribution guide |
| 9 | M6 operations | Explicit deadline, unknown outcome and no implicit replay tests |
| 10 | M3 routing | Every final route inspectable, duplicate detection |
| 11 | M0 process | Contributor conduct reference and maintained reporting path |
| 20 | M7 product | Unaided first result, second edit and failure exercise |
| 257 | M7 docs | Browsable guides and runnable references generated statically |
| 300 | M0–7 roadmap | ROADMAP.md, complete acceptance audit with release evidence |
| 301 | M4/M7 review | Approval example and board review tasks with delayed edits, missed defects, reviewer data |
| 302 | M0/M1 runtime | Rust executable, in-worker server, trusted lifecycle, async, cancellation and isolation tests, architecture guide |
| 303 | M1 source | Static resolver corpus, ambiguity, private exports, invalid syntax, import marker and package tests |
| 304 | M2 core | Plan compiled once, binding parity, output policy, generation invalidation and counters |
| 305 | M2 core | Matrix of scalar, compound, metadata and unsupported conversions with examples |
| 306 | M3 CLI | Subprocess transcripts, streams, status, offline help and live registry |
| 307 | M1 browser | Shipping form, keyboard, narrow screen, invalid POST, CSRF and session isolation |
| 308 | M4 web | Page, template, asset and routing acceptance walk |
| 309 | M4 components | Board, repeated keyed forms, bounded public paging and independent cursors |
| 310 | M4 updates | No-script lifecycle, stale results, lost writes, separate browsers |
| 311 | M1/M4 design | Responsive and keyboard tests, reading order, screen reader and custom controls |
| 312 | M4 storage | Memory + SQLite adapter tests, insertion during paging, restart, serialization and failure guide |
| 313 | M5 design | Ship optional hug studio with safe previews and explicit saves. Gate capabilities on evidence. |
| 314 | M3/M7 docs | Guides plus deterministic search/export, rollback on bad edits, build Hug site |
| 315 | M0/M6 performance | BENCHMARKS.md, per-workload traces, raw comparison samples and correctness assertions |
| 316 | M4/M7 board | Timed local and authorized deployment exercises, follow-up changes and control comparisons |
| 317 | M2/M4 public data | Private fields and exports, recursive projection and audience-specific tests |
| 318 | M3 checks | Origin, severity, locations, stable IDs, JSON parity and runtime boundaries |
| 319 | M3/M5 diff | Deterministic redacted snapshots, negative cases, strict CI |
| 320 | M5 tests | Fixture permission, isolated adapter parity, property tests, lost responses and accessible tree |
| 321 | M0 packaging | Version handshake, environment selection, compiler-free matrix and size comparison |
| 322 | M3 scripts | Inline metadata parsing, missing/offline requirements, no implicit installs |
| 323 | M5/M6 telemetry | Stage measurements, overload refusal and privacy tests, instrumentation cost |
| 324 | M5 editor | Unsaved buffers, stale versions, Unicode offsets, CLI parity, language server evidence |
| 325 | M5 applications | Two-way page creation, registration, connection review, trusted local run, management and recovery |
| 326 | M4–7 native and web | Prove shared descriptions, validation, authorization, editing, desktop accessibility, launch and packaging for applications and studio. |
| 327 | M2–5 [examples](#327--first-class-examples) | Reuse reviewed cases in forms, documentation and tests. Verify recovery when signatures and results change. |
| 328 | M1–5 [libraries](#328--using-existing-python-libraries) | Browse a project, dependency or standard library without importing it. Recheck the selected origin and inputs before use. |
| 329 | M1–5 [adaptive layout](#329--adaptive-application-discovery-and-layout) | Preserve named selection and automatic eligibility separately. |
| 330 | M4–7 [Flutter](#330--flutter-application-rendering) | Check each application and studio host independently. |
| 331 | M1–7 progressive complexity | Verify the next useful change and the reverse path, starting with the untyped greeting. |
| 332 | M2–7 first-class invariants | Trace actual enforcement from declaration through validation, result and commit. |
| 333 | M1–7 [visual application authoring](STUDIO_GOAL.md) | Open. Automatic result rendering alone does not verify editable target variants, scoped Run or a round trip from a blank canvas. |

## Website publication · local development

[Static and hybrid websites](docs/static-sites.md) extend HOPE 308 with
a [draft publication contract](https://github.com/hugapi/HOPE/blob/1e9621d01b78f756ce75d52ea30ae79bcde0ec93/drafts/HOPE-9999--Static-and-Hybrid-Websites.md).
Use the installed sites extra and the matching Studio wheel. The three
static-sites requirements in tools/hope/requirements.json map to
tests/test_static_sites.py and browser_tests/test_static_sites.py.
On Linux, the wheel exported Low Tide, finite Markdown posts and website/
with the offline manual. Chromium exercised narrow and desktop layouts,
keyboard navigation, search without networking, mixed HTTP and local
Studio export. Guarded account access and POST dispatch are exercised
separately from static rendering. Inert analysis cannot establish the
purity of arbitrary Python. Keep the local server off public networks.
The Flutter Studio wheel includes a native publication workflow. Run
designer/flutter/rehearse_publication_native.py on a private Linux display
to exercise the installed editor. Windows atomic replacement remains open.

## Evidence log

### 31 December 2026 · MCP applications and client

`hug.MCP` groups tools, resources and prompts in one server. `hug.MCPClient`
connects in memory, to a local command or over HTTP. The [guide](docs/mcp-apps.md)
covers use, a FastMCP mapping and what is left out. [Its test](tests/test_mcp_docs.py)
runs every Python example. [Hosting tests](tests/test_mcp_hosting.py) use a real
loopback server for credentials, caller identity and the application lifespan.

[Twelve paired programs](research/fastmcp/compare.py) print the same output with
FastMCP 4.2.12 and Hug. Hug uses the same number of lines or fewer in eleven and
one more for elicitation. Two pairs need FastMCP's legacy protocol mode. This is
a sample of common tasks, not full compatibility.

Checked on Linux with Python 3.12 only. Hug uses MCP SDK 1, handles calls
one at a time and keeps no session over HTTP. Remote identity providers,
other clients over HTTP and load were not tested.

### 26 December 2026 · Offline artwork and studio

Core `9ab7782c` and studio `c04b15d5` use protocol 28 with Flutter
`flutter-351a5bc98dc4d7b6`. The installed manual resolves three embedded
images without a checkout. The banner fit at 360 and 1280 pixels offline
in Chromium. The [manual test](tests/test_manual.py) compares each asset
with its source. The [paired trial](flutter/test_pair.py) checked that
the edited shipping application kept its own presentation in Flutter
and HTML. In a disposable home the updater restored both the greeting
pair and its matching renderer, then switched forward with an edit intact.

### 26 December 2026 · Named text inputs (HOPE 331)

The [private beta](PRIVATE_BETA.md#try-a-function-without-annotations)
pairs core `de808743` with studio `41bf69fa` and Flutter
`flutter-9496e208db188509`. This closes the untyped greeting launch
and preview gap below for explicit local selection. The canonical type
remains unknown. Named inspection lists `selected_text` separately.
The worker checks the source location, name and parameter list before
using text in its local signature. Direct Python and automatic module
eligibility stay unchanged. Trusted imports still execute project code.

- Linux CPython 3.12 passed native (`7d29a570:tests/test_desktop_greeting.py`)
  and [browser](tests/test_web_command.py) checks for empty input,
  spaces and leading zeroes. Missing input and conditional replacement
  were refused in web tests. The [source tests](crates/hug-source/tests/selected_text.rs)
  cover unresolved annotations, private inputs and library exclusion.
- The [Flutter Linux exercise](flutter/native_smoke.py) and
  [Chromium studio round trip](flutter/test_pair.py) returned Hello 007.
  Studio also verified a keyboard label save in the native Flutter host
  without importing the file. The preview retains its narrower module,
  visibility and literal-default limits.
- A disposable installation switched from the previous grouped build,
  rolled back and restored this pair with a matching preview each time.
  The scratch edit survived both switches. No mobile or other desktop
  platform result is claimed.

### 26 December 2026 · Foundations review before the greeting update

In a disposable project the protocol 28 private beta found `greeting(name)`
with `hug inspect greeting --json`. Type and control were null. Source
checking passed, but `hug ui --preview greeting` refused an unresolved
control. Adding `name: str` produced a text control and an inert HTTP 200
preview. Studio independently found the same missing control. A label
reset there left an empty settings file. These are open HOPE 331 gaps.

Existing validation and example checks provide partial evidence only.
The shared rule description, per-interface enforcement report, output
and transaction guarantees and isolated counterexample workflow in
HOPE 332 remain unverified as a whole. The design revision changes
neither the installed beta nor the paused implementation schedule.


### 25 December 2026 · Desktop board and paired editing

HOPE 306, 310, 313, 325 and 326. At `36f9d8ac` the installed Linux
wheel passed 129 desktop checks with one base-only skip, including two
concurrent web and native board tests. Each of the three browser engines
passed all seven fixture tests. All 20 CLI runtime checks passed, including
short help for plain and registered writers. The [board rehearsal](research/native-board.md)
covers corrections during typing. Failed desktop reads back off, and
hidden tables wait until redisplay. Two Qt versions reproduced the old
hidden-read defects and passed the updated invalidation suite.

The [paired editor check](research/studio-pair26.md#installed-editor-rehearsal)
includes conflicts, grouped repairs, clipboard changes, undo and managed
launches. Owner review, screen-reader speech and cross-platform parity
remain separate gates.

### 25 December 2026 · Native interface fixtures and CLI arguments

HOPE 320 and 326. The [fixture guide](docs/fixtures.md) exercises the
same shipping function through Python, CLI, HTTP, browser and opt-in
offscreen Qt. The installed Linux CPython 3.12 wheel at this checkpoint
passed seven fixture tests per engine on Chromium, Firefox and WebKit.
The combined fixture suite ran 22 tests with one skip and the desktop
suite ran 123 with three skips. Manual and documentation checks passed.
Both UI adapters use the same bounded presentation snapshot. Missing
requested engines fail before importing the application. Tests exercise
field focus, label, hint, correction code and result text. This covers
standalone scalar forms. Files, repeated controls, full pages and
screen-reader speech remain outside this fixture adapter.

HOPE 306. A missing named argument could consume a following switch
and call a writer with the wrong defaults. Installed tests check the
writer stays untouched, and that explicit literal values still work.
The [previous full platform run](https://github.com/hugapi/hug/actions/runs/51852843430)
covers the desktop filter fix. It predates these fixture and CLI changes.

### Desktop and web · 25 December 2026

- M4–7/313/321/325/326. The [protocol 25 owner kit](research/studio-pair.md)
  pairs `c36c5871` with hug studio `60406956`. Its [release record](research/release-evidence.md)
  identifies both wheels. The embedded manual matches all 76 exported files.
  The studio team reported 103 Linux offscreen and pipe checks including
  board round trip, conflict and recovery. The owner exercise remains open.
- M1/311/326. [Native focus tests](research/native-accessibility.md) cover
  layout changes on submission, including a 320 × 190 viewport. The input
  stays in place in a tall window. Keyboard focus reveals the result when
  space is limited.
- M4–7/313/325/326. An earlier [offline owner kit](research/studio-pair.md)
  pairs the Linux x86-64 source build at `06c5737c` with hug studio.
  The exact wheels opened the inert shipping project on the web and in
  Qt Widgets without importing its Python. Qt is supplied separately.
  Base CPython 3.12 ran 913 tests with 97 skips and passed the private
  proxy interruption checks. Each browser ran 101 cases with one skip
  in Chromium, four in Firefox and three in WebKit, plus the known WebKit
  expected failure. The kit predates typed links and mounted Qt images.
- M4/309–311/326. [Page navigation](research/native-destinations.md),
  [mounted images](tests/test_desktop_image.py) and
  guarded bindings (`7d29a570:tests/test_desktop_bound.py`) passed installed Linux
  checks on a subsequent development build. Qt offscreen on CPython
  3.15.2 and PySide6 6.11.2 ran 97 desktop cases with three skips.
  Protected navigation (`7d29a570:tests/test_desktop_protected_navigation.py`)
  rechecks authorization before showing retained drafts. The tests
  include revocation on Back, updated labels and a changed record ID.
- M4–7/326. The [shipping](research/native-shipping.md) and
  [board](research/native-board.md) exercises use optional PySide6 Widgets,
  a shared Rust form plan and the existing page descriptions. Protocol 24
  forwards an explicit native choice to hug studio. Qt offscreen tests
  exercise actual widget events. Screen reader speech and physical desktop
  behavior remain open. This trial preceded the native default in protocol 26.
- Rebuilt Linux x86-64 revision `f8a794a9` through its source archive.
  Wheel SHA-256 `335105266217c7dc4157bfa060a1c0c3e6a6b9695c30165bced0d239a115680e`.
  CPython 3.12 discovered 901 tests with 91 skips and no failures.
  The reverse proxy interruption exercise preserved both acknowledged
  posts. Chromium, Firefox and WebKit each ran 101 browser tests with
  one, four and three skips respectively and one
  [expected WebKit failure](research/webkit-fragments.md).
- M4–7/326. The [shared board](research/native-coexistence.md) exercised
  simultaneous writes and independent updates on desktop and web.
  Unix interrupt tests (`7d29a570:tests/test_desktop_stop.py`) cover idle shutdown,
  sign-in cancellation and one completed in-flight write on Linux with
  Qt 6.11.2. Repeat with the exact paired artifacts. The
  [upgrade and rollback run](https://github.com/hugapi/hug/actions/runs/51842890871)
  passed on Linux, Windows and both Mac architectures. A separate macOS
  wheel run found duplicated option prefixes on Tab. Verify the Readline
  correction on both Mac platforms.
- M4–7/326. The [native accessibility review](research/native-accessibility.md)
  and [fresh launch timings](benchmarks/native_startup.md) cover shipping
  and keyboard use. See `tests/test_desktop_signin.py` for a session changing
  account during use. The tests exercise a masked prompt and the application
  provider. A Qt offscreen event is insufficient evidence of spoken feedback.
- M6/315. See [the fixed-rate trial](benchmarks/release-review.md) for
  shipping and [the reload review](research/reload-availability.md) for
  availability gaps. The subsequent [irregular save trial](benchmarks/reload_edits.md)
  covers the shipping and board projects on a desktop-enabled build.

- Foundation began from Hug 2 develop at f7a119f3 on a dedicated branch.
  Development history and release maintenance remain on develop.

### First working slice · 24 December 2026

- M0/302/321. Cargo workspace, PyO3 worker, setuptools-rust combined wheel,
  CI definition, project guidance and ADR 001 exist. Installed a Linux
  cp311-abi3 release wheel under Python 3.12.16. The wheel test exercises
  native help without a usable Python home and checks matching versions.
  macOS and Windows hosted results and full lifecycle checks are outstanding.
- M1/303/304/305. 18 Rust tests across discovery, binding and rendering
  pass, including AST comparison, private exports, false defaults and
  invalid numbers. Rustfmt and clippy pass. Primitive sync and coroutine
  calls are wired. Full type support, dependency plans and reload remain.
- M1/306/307/311. 17 installed-wheel tests pass on Linux including duplicate
  definitions, imports, stale bytecode, async invocation, invalid input,
  cross-session token rejection and two local listeners. Chromium exercised
  320 and 960 px keyboard flows without scripts, including errors and
  recovery. Manual assistive-technology validation remains open.
- Independent review reproduced stale bytecode, shared cookie names,
  rebound functions and unsupported async calls. Added regression coverage
  and fixes. Simple secret-name detection is not a data policy. Keep the
  current UI limited to non-sensitive inputs on trusted machines.
- M6/315. BENCHMARKS.md links one raw 100-launch workstation sample.
  The remaining batches, external comparisons and overload tests are open.
- Next up are the shipping JSON endpoint, full signature parity, reload
  and diagnostics. None of the seven gates after foundation is complete.

### One signature edit across adapters

- M2/304–307. Installed Linux wheel passed all eight runtime tests in
  tests/test_runtime.py. The express example changes static docs, inspection,
  CLI help, form controls and OpenAPI. A quote of 53.0 agrees across CLI,
  browser POST and JSON POST. The HTTP test counts invocations across
  duplicate keys, malformed input, invalid types, media type, method,
  size, foreign origin, wrong host, private arguments and a raised exception.
  Responses currently support scalar values only. Output schemas, complex
  inputs, structured diagnostics and public application hosting remain open.
- M0/321. See [packaging experiment](packaging/README.md) for the choice
  of a combined wheel and Linux checks across four Python versions.

### Offline checks and narrow-screen recovery

- M3/303/306/318. Six installed command tests in tests/test_checks.py
  cover source diagnostics, unresolved exports, duplicate routes, selections,
  form fields and listing. README documents the limits of static evidence.
- M1/307/311. Browser testing caught an offscreen result at 320 × 568.
  The first fix moved focus. The later revision below preserves focus. Both Chromium
  tests passed with scripting disabled. Reload is still a manual restart.
- Across this revision, 25 installed-wheel tests, 18 Rust tests, Clippy,
  rustfmt, Ruff and both browser tests passed locally on Linux.
- M6/315. benchmarks/README.md records 1,500 successful timed CLI launches
  across Hug, Typer and a script. A dedicated reference run remains open.

### Python parameter kinds and hosted builds

- M2/304/305. Required keyword-only and positional-only arguments now
  bind on the live plan. Field failures carry stable codes and JSON sends
  field, code and message entries under errors. Added CLI collision checks
  and tests for credential-like Literal values leaking through help.
  Name filtering cannot identify arbitrary sensitive text.
- M0/321. [First hosted HTTP build](https://github.com/hugapi/hug/actions/runs/51737116838)
  passed native, Linux 3.11/3.12/3.14 and macOS 3.12. Windows installed
  the wheel and passed packaging tests but reset a rejected POST. Drain
  small denied bodies with a size and time limit before returning 403.
  Windows verification pending. Include shipping examples in the sdist.

### Result contracts

- M2/317. python/_hug_dev/_projection.py compiles the declared shape in the
  Python worker. It accepts plain dataclasses, homogeneous sequences, string
  dictionaries, supported scalars and optional results. The native bridge
  converts the filtered tree for each adapter. tests/test_projection.py
  covers private annotations, cycles, shared objects, getters and unsupported
  shapes. tests/test_runtime.py checks a narrower return type across CLI,
  HTML and JSON. All 40 installed tests and both Chromium tests passed
  locally on Linux. The README includes a directory example.
- Remaining work includes output schemas, per-registration selection,
  aliases, authorized rows and tests for authored apps. Re-measure cold
  start after integration. Earlier timings predate result compilation.

### Explicit examples

- M3/7/306. tests/test_examples.py passed against the installed Linux wheel.
  The selected docstring runs both shipping examples, reports a deliberate
  failure and avoids invoking siblings or a function with all defaults.
  Authorized interface fixtures are separate work under HOPE 320.
- Windows passed the [bounded-drain rerun](https://github.com/hugapi/hug/actions/runs/51737587856)
  alongside native and Linux. macOS was still queued at this check.

### Independent shipping review and portable scripts

- M1/307/311. Five unchanged CPython 3.12 utilities were tried on Linux.
  tomllib._parser.is_unicode_scalar_value and skip_comment returned correct
  form responses. parse_hex_char needs a heterogeneous tuple result.
  textwrap.dedent and html.escape need annotated inputs. This is a limited
  compatibility sample, not a developer trial. A malformed number such as
  1e can reach the server as an empty string due to browser sanitization.
- Errors now retain editable values after handler failure, hide exception
  details and advise checking the outcome before another submission.
  Invalid sessions offer a fresh form. POSIX Ctrl+C is covered. A successful
  result appears above the form without stealing focus. Checked Chromium
  with CSS and scripting disabled at 320 × 568. True browser zoom and screen
  reader behavior remain unverified.
- M3/322. Rust reads inline metadata and checks requirements syntax.
  The optional scripts extra checks installed versions in the selected
  interpreter before import. tests/test_scripts.py, tests/test_requirements.py
  and crates/hug-source/tests/scripts.rs cover the boundary. The Linux
  wheel now measures 3,385,970 bytes. Native metadata dependencies brought
  in 45 additional locked packages. Review cost before stabilizing.
- Local Linux verification with packaging 26.4 and CPython 3.12 passed
  52 installed tests, 23 Rust tests and both browser tests. No sign-off
  yet on permanent APIs, artifact portability or production use.

### The registered timer and offline comparison

- M2/3/6/304/306. examples/timer/timer.py and tests/test_runtime.py cover
  explicit GET, form and CLI registration, an imported function, a CLI-only
  default, a JSON command, async handlers, hidden helpers, invalid queries
  and a narrower public result. Runtime inspection imports trusted code
  and reports bindings. Temporary adapters refuse to replace authored
  interfaces. Provider lifetimes, access rules, streaming, per-route schemas
  and reload are outstanding.
- M2/317. Top-level include selections, including empty lists, and fixed
  tuples now have projection tests. CPython 3.12 parse_hex_char can now
  project its typed tuple. This is not a repeat of the full utility trial.
- M3/319. tests/test_diff.py compares single-function source snapshots,
  ignores line moves and reports opaque values. Strict mode does not cover
  registered apps, nested output shapes or changes in permissions yet.
- Rebuilt Linux wheel passed 69 installed tests and both Chromium tests.
  Rust passed 26 tests, formatting and clippy. Ruff passed locally.

### Native documentation and reload

- All six [hosted jobs for 73077fcf](https://github.com/hugapi/hug/actions/runs/51738930861)
  passed. That revision predates reload and the documentation site.
- M3/302/306. tests/test_reload.py passed five Linux tests using a
  supervised worker, including same-size edits, syntax recovery, refusing
  symlink replacement, graceful completion of a write and forced shutdown
  without replay. Polls selected file content every 40 ms. Imported files,
  independent readiness channel and a reserved socket across reloads remain
  open. Stdin carries the supervisor disconnect signal in dev.
- M3/257/314. Hug built its own README, guides and selected examples into
  an 11-file site. tests/test_docs.py, tests/test_preview.py and
  browser_tests/test_docs.py cover offline export, search, broken links,
  symlink exclusions, keyboard, narrow screens, Python API and recovery.
  Preview rebuilds on HTML requests. Automatic notifications and incremental
  rebuilds remain open. Exports refuse existing destinations.
- 82 installed-wheel tests, 26 Rust tests and three Chromium tests passed on
  Linux. New server behavior requires cross-platform CI.

### Board and application components

- M4/305/308–312/316/317. examples/board/board.py is the reference board.
  docs/2.-message-board.md covers a second edit. The installed app tests
  exercise 21 records and restart, privacy, server errors, nullable text,
  repeated forms, changed targets, directed refreshes and two independent
  tables. Storage tests include commit failure and concurrent inserts.
- The browser tests use a one-second poll and a one-record page to exercise
  two sessions quickly. The unmodified example uses 30 seconds and 20 rows.
  JavaScript-disabled submission, focus, validation, pagination and recovery
  from a read failure passed. The second-edit HTTP test uses ten rows and
  a nonempty multiline control.
- Linux CPython 3.12 passed 30 Rust tests and six browser tests. The full
  local discovery run passed 116 tests with two optional image checks skipped.
  These include work on the utility examples. Neither unaided timing nor
  deployment has been evaluated. Access revocation, a lost write response,
  human review trials, screen readers, full website support and production
  isolation are open. The message board is local and unauthenticated.

### Websites and utilities

- Development wheel, Linux x86-64, [opt-in home-screen installation](docs/site-authoring.md#offer-installation-on-the-home-screen)
  for composed HTML pages. The installed website, asset and PWA suites
  passed 13 tests. Chromium reported no manifest or installability errors.
  Chromium, Firefox and WebKit passed a disconnected root launch, recovery,
  one failed POST without replay, empty Cache Storage and JS-off rendering
  in `browser_tests/test_pwa.py`. No phone installation, production proxy,
  live AWS deployment, offline records or background alarm claims.

- All six [hosted jobs for the board](https://github.com/hugapi/hug/actions/runs/51740670142)
  passed. That revision predates optional templates and asset mounts.
- M4/308. examples/blog, tests/test_blog.py, tests/test_website.py and
  tests/test_assets.py exercise navigation, inheritance, mapping projection,
  query parameters, escaped and trusted output, missing variables, file
  edits, module-relative paths, request guards, asset limits and exclusions.
  Jinja is an optional extra. Windows path checks need separate review from
  Unix descriptor-relative opening. Revisit template caching and startup cost.
- M2/305 and M3/322. CSV and PNG examples have executable docs and seven
  utility tests. Source inference now covers email, nonempty text,
  multiline controls and nullable text. The source diff still misses
  changes confined to explanatory strings.
- Installed Linux wheel passed 134 tests with packaging, Jinja2 3.1.6
  and Pillow 13.0.0, plus six Chromium tests. Rust tests and lint passed.

### Access checks and review tasks

- M4/301. examples/expenses and tests/test_expenses.py cover the inclusive
  manager limit, finance approval, teams, self-approval and concurrent writes.
  Account selection is simulated. Human comprehension trials remain open.
- M4/317. examples/issues and tests/test_issues.py exercise explicit
  authorization and owner-specific read/write paths with local test tokens.
  The store lasts one worker generation. No external identity integration.
- M4/309–310. tests/test_providers.py covers cleanup, permission changes,
  equal readers belonging to different accounts, feedback after an account
  switch, duplicate headers and direct table/action access. Removed caching
  of callable objects after reproducing incorrect cross-account reuse.
  See ARCHITECTURE.md for the limited component identity contract.
  Review session memory bounds, async provider lifetimes, concurrent
  account changes and production deployment separately.
- Installed Linux CPython 3.12 wheel passed 154 tests and seven Chromium
  tests including browser_tests/test_revocation.py. Polling after revocation
  removed restricted rows and stopped future requests.

### Diagnostics and disposable fixtures

- M3/318. tests/test_runtime_checks.py covers import failures, secret
  suppression, an empty registry, reserved options, unavailable providers
  and a marker that distinguishes import from dispatch. Runtime findings
  point to the decorator line. Detailed source spans, native stdout isolation
  during imports and validation of a complete route and asset graph remain open.
- M5/320. The shipping sidecar exercises independent Python, CLI and HTTP
  inputs and rendered doc text. HTTP runs against the same native router
  with an in-memory request. Browser fixture support, automatic no-call
  counters and write fault injection remain open.
- M5/324. docs/editor.md and tests/test_lsp.py cover unsaved source input
  with no imports and parity with saved diagnostics. A separate Cargo
  feature exercises versioned editor messages. It remains experimental
  pending demand. Navigation, suggestions and project invalidation
  are open.
- M6/323. tests/test_capacity.py holds 16 active calls, checks refusal
  before execution, static file access, recovery and a disconnected write.
  Linux ran 170 installed tests with the two experimental protocol tests
  skipped, plus seven browser tests. The four editor tests passed separately
  on an experimental build. Unbounded load and memory still need study.

### Browser fixtures and local profiling

- M5/320. docs/fixtures.md and browser_tests/test_fixtures.py exercise the
  optional Chromium adapter through the in-memory router. The browser
  verifies keyboard focus, labels, displayed answers and field codes.
  Use Python or HTTP cases to distinguish JSON types with identical text.
- M5/323. docs/profile.md and tests/test_profile.py cover local startup
  phases and bounded per-route summaries. Overload now gives a JSON
  explanation before callback execution. The Linux wheel passed 169
  installed tests with two feature-gated skips and ten Chromium tests.
  Four recorder tests also run directly with rustc. Timing coverage gaps,
  disconnected write telemetry, export and overhead comparisons remain open.

### Type mapping and presentation

- M2/305. docs/enums.md and tests/test_enum.py cover string Enum and
  StrEnum inputs, aliases, defaults, invalid inputs, schema and restoration
  to members. Static discovery, template parameters and typed enum output
  remain open. Other outstanding inputs include temporal values, general
  nullable types, repeated strings and nested dataclasses.
- M5/313. docs/presentation.md and tests/test_presentation.py demonstrate
  hand-authored sibling TOML for temporary forms. Reopening, removal,
  escaped labels, accessible hints and unchanged CLI, Python and JSON
  behavior passed locally. Live submission executes Python.
  Static inspection with `--presentation` reports each setting's source.
  tests/test_preview.py and browser_tests/test_shipping.py check synthetic
  previews without Python, recovery after edits, and keyboard interaction
  without a submission. Evidence of repeated layout work on larger pages
  remains open. See the updated hug studio scope below.

### Reviewable runtime changes

- M5/319. tests/test_snapshot.py and tests/test_runtime_diff.py exercise
  trusted registry exports and offline comparisons with Python unavailable.
  An additional public field changed one route's bytes while narrower
  selections stayed unchanged. Strict mode requires review for expansions,
  changes in provider count, matching nonzero counts and incomplete comparisons. A provider count cannot
  establish what policy ran. Dynamic outputs, per-field result types,
  CLI positional binding changes and rendered pages need further work.
- Hosted checks for [6de0b0e6](https://github.com/hugapi/hug/actions/runs/51743426615)
  passed on Linux, macOS and Windows. This predates runtime snapshots,
  Enum input and sibling presentation settings.

### Temporal inputs and CI expansion

- M2/305. tests/test_temporal.py and docs/temporal.md exercise date,
  local time and local datetime inputs, including defaults, fractional
  seconds, leap years, typed Python arguments and correction after errors.
  No time zone is inferred. The HTML boundary uses up to milliseconds.
  Native browser date picker behavior remains to be checked.
- The Linux release-mode wheel passed 194 installed tests with two
  experimental skips, ten Chromium tests and 32 Rust tests. The workflow
  adds Python style, recorder, experimental protocol and Chromium checks.

### Repeated inputs and request lifetimes

- M2/305 and M4/310. docs/string-lists.md, tests/test_string_lists.py
  and browser_tests/test_lists.py cover ordered repeated values, commas,
  empty strings and empty lists, size limits and edits without dispatch.
  Enhanced forms retain sibling drafts. The no-script round trip only
  carries the submitted form. Mutable list defaults remain unsupported.
- M0/302, M2/304 and M6/323. tests/test_callback_scope.py covers decorated
  coroutines, conflicting JSON/query input before provider acquisition,
  application timeouts, cooperative disconnect cleanup, isolation from a
  still-running sibling and synchronous write completion. See ARCHITECTURE.md.
  More tests are needed for reload, cancellation suppression and shutdown.
- M0/321. benchmarks/packaging.md compares the combined and split builds
  over 12 offline installs. The combined package has simpler removal.
- Linux passed 207 installed tests with two experimental skips and twelve
  browser tests. The local documentation build produced 20 files. Hosted
  verification of this specific revision is pending.

### Component lifetime and accessibility

- M4/304. tests/test_page_plans.py counts reflection and native compilation
  alongside fresh provider calls, actions and table reads. A second account
  shares the plan and receives its own identity. Feedback has count and
  result limits. The limits and cache scope are in ARCHITECTURE.md.
- M4/311. browser_tests/test_accessibility.py catches duplicate region names
  and checks skip links. An independent Chromium sweep with axe-core 4.10.3
  covered 13 page states at 320 and 1180 pixels. After fixing the board
  region label, axe reported zero violations. Obscured docs content left
  some contrast checks incomplete. Manual assistive technology review,
  other engines and support for user preferences remain open.
- [Hosted CI for d05bc8b0](https://github.com/hugapi/hug/actions/runs/51745006102)
  passed the expanded Linux browser, editor, recorder and platform checks.

### Nullable inputs

- M2/305. [Nullable inputs](docs/nullable.md) and tests/test_nullable.py
  distinguish required parameters, defaults and explicit null across
  scalar, temporal, choice and string list inputs. The same compiled
  field drives CLI flags, form controls and the JSON schema. General
  unions and nested record inputs remain open.

- M1/M4/M7, HOPEs 300, 301 and 316. research/usability contains the offline
  trial protocol and blank score sheet. research/review and
  tests/test_review_kit.py reproduce three paired changes, verify each
  seeded fault through HTTP and check controls. Participant observations,
  conventional comparisons and deployment timings remain unmeasured.

### Worker and input consistency

- M0/321. tests/test_packaging.py exercises matching installations and
  mixed worker versions and protocols. Mismatch cases stop before import.
- M2/305. Eleven tests in tests/test_nullable.py cover private inputs,
  static quoted hints, runtime snapshots, negative flags shadowed by
  positional names and unchecked empty dropdowns. Missing choices in
  forms cannot silently select null.

- M3/307/319. [Command reference](docs/commands.md) and
  [troubleshooting](docs/troubleshooting.md) have installed examples
  and offline export checks in tests/test_command_docs.py.

### Structured inputs

- M2/304/305/317. [Dataclass inputs](docs/records.md), tests/test_record_inputs.py,
  tests/test_record_docs.py and browser_tests/test_records.py cover grouped
  fields, dotted flags, typed construction, nested schema, duplicate and
  private input rejection, runtime inspection and keyboard interaction.
  Local wheel suite ran 240 tests with two opt-in skips and 16 Chromium
  tests. Static inspection still lacks member resolution. Record defaults,
  public factories, nullable records and recursive types are unsupported.
- [Hosted CI for 0a592ab8](https://github.com/hugapi/hug/actions/runs/51746260256)
  passed all six jobs including macOS and Windows. This precedes records.

### Runtime plan review

- M2/305/317. Private slot aliases now fail before reading their value.
  tests/test_projection.py covers projections with and without selections.
  tests/test_record_inputs.py checks bounded expansion, constructor shape,
  rejected invalid defaults and repeated annotation reuse. tests/test_signatures.py
  covers private annotation names and public resolution. Python 3.14+
  deferred annotation code can still run during trusted runtime inspection.
- M4. tests/test_page_plans.py verifies repeated reset and focus options
  reuse the public parameter names of stable functions. The compiled
  action checks them again. Closures and bound objects remain uncached.
- M7. Windows reported a connection abort on the missing-route POST in
  test_json_denials_do_not_invoke in run 51746921657. Unknown routes now
  use the same bounded body drain as rejected origins. Local wheel suite
  ran 251 tests with three conditional skips and 16 Chromium tests passed.
  Windows confirmation pending.

### Reload handoff

- M3/302/306. Unix dev listener transfer in hug-reload and the CLI and
  extension control code uses a readiness gate and a temporary 503 responder.
  tests/test_reload.py covers two-second drain, slow write, broken import,
  no replay, private control channel and changed paths. All seven tests
  passed on Linux. Windows retains its rebind gap. Watching imported
  files, explicit application lifespan hooks and Windows handoff remain open.
- M6/315. BENCHMARKS.md records the before and after availability probes,
  100 keyboard trials and 400,000 successful local form submissions.
- M7. The Windows job in run 51747648708 passed after the 404 drain fix.
  Platform checks on the new handoff remain pending.

- M3/302/306. [Worker lifespans](docs/lifespan.md) and tests/test_lifespan.py
  exercise generator scopes, reverse-order cleanup, partial startup,
  same-task async resource ownership and isolation from non-server commands.
  Runtime snapshot comparisons cover lifespan counts, nullability and
  grouped input paths. A count does not reveal actual side effects.
- M7. Run 51748302278 found a missing Windows-only Stdio qualification in
  the supervisor deadline branch. Fixed with an explicit std::process path.

### Large-project discovery and archive checks

- M6/315. BENCHMARKS.md records five paired runs of 100 launches per
  binary. The median run p95 fell from 623.77 ms to 68.14 ms for the
  million-line generated project. See benchmarks/discovery.md for scope.
- M0/321. At 5da79b96 an isolated source distribution rebuilt to a Linux
  wheel that passed five packaging tests on CPython 3.11, 3.12, 3.14 and
  3.15. The host wheel required glibc 2.39. Portable builds remain open.

### Request scopes, editing, study fixtures and Linux portability

- M4/3/304. docs/providers.md, tests/test_providers.py and
  tests/test_callback_scope.py cover async JSON request providers, no
  acquisition on invalid inputs, partial denial, same-task cleanup and
  cancellation with another request active. tests/test_http_dependencies.py
  adds mixed request graphs with thread-affine blocking acquisition,
  cancellation, client-local loader overrides and group and OAuth2 checks.
  Page identity stays synchronous. Static inspection covers direct literal
  checks only, with fixtures in crates/hug-source/tests/authored_surfaces.rs.
- M5/324. Seven opt-in language server tests passed. Parameter hover uses
  the same parse as diagnostics, tracks UTF-16 ranges in the latest buffer
  and omits literal choices and private parameters. See docs/editor.md.
- M6/301. research/usability/comparison.md adds conventional and Hug
  shipping fixtures for paired CLI, HTTP and form rehearsals. Both ran
  locally. Follow-up edits and repairs still need owner feedback.
- M0/321. packaging/README.md records one portable Linux x86-64 wheel
  installed, reinstalled and removed offline on five CPython versions
  from 3.11 to 3.15 in the pinned manylinux image. No public upload.

### HTTP request bodies

[Upload tests](tests/test_http_uploads.py) cover typed and compatibility
multipart requests through `hug serve`, ASGI and `hug.TestClient` on Linux
with CPython 3.12. They cover 3-byte and 52,000-byte files, repeated
fields, per-route limits, byte bodies, denial, failure and cancellation.
[Client generation](tools/check_openapi_clients.py) exercised a fresh
Python SDK against the native listener, including a 413 response.
The [body parser](docs/http-uploads.md) buffers a bounded request before
spooling large file parts. This check did not measure peak memory under
concurrent uploads or test other operating systems.

### Streaming responses

- M4/302/317. [Stream examples](docs/streams.md) run against an installed
  native worker. Native HTTP and ASGI tests exercise named SSE events,
  IDs, retry hints, idle comments, binary chunks and single byte ranges.
  TestClient checks metadata rejection, file authorization, whole-file
  guarantees and strong ETag matching. Runtime diff flags changes to
  stream format, SSE metadata and heartbeat. The installed Linux wheel
  passed 113 selected HTTP, OpenAPI and runtime diff tests. A separate
  transfer check verified all 257 chunks of 64 KiB on both hosts.
  [File downloads](docs/http-responses.md) still buffer the checked file
  up to 16 MiB. Large binary streams are sequential. Replay and browser
  reconnect behavior remain application concerns.

- M4/302/317. Explicit `format="sse"` on standalone and grouped streams
  sends one projected JSON value per event. NDJSON remains the default.
  Native loopback tests cover denial, the 64 KiB limit including framing,
  cancellation, provider cleanup and an interrupted body on late failure.
  The in-process client checks OpenAPI and escaping of embedded newlines.
  Runtime inspection records the format and strict diff flags changes.
  See docs/streams.md and evidence mapping `317-stream-items`. Browser
  reconnect behavior and replay are outside these tests.

- M4/302/317. docs/streams.md and ARCHITECTURE.md describe explicit
  GET generators, the two-record channel, item projection and cancellation.
  tests/test_streams.py and tests/test_stream_diff.py passed 17 cases.
  Both generator styles delivered 10,000 ordered records. Regression tests
  cover disconnect during provider exit, late failure, slow readers,
  authorization and method conflicts. Before fixing the teardown phase,
  disconnect interrupted an async provider's exit. Application-level
  awaits inside a generator can still be cancelled. Per-record conversion
  does not limit allocations made by application code.
- M0/321. [Hosted portable build](https://github.com/hugapi/hug/actions/runs/51750606610)
  succeeded at f54e0d28. Windows and Linux wheel jobs passed. Ruff found
  spacing in two study sheets, fixed in 0bde1bac. macOS runner queueing
  has delayed reload verification. Group checks by platform to let macOS
  finish independently under [job concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).

### Callback budgets and dependency review

- M6/9/323. Registered JSON routes support an explicit timeout_ms.
  docs/deadlines.md, tests/test_deadlines.py and tests/test_deadline_diff.py
  cover per-method scope, validation, 504, cancellation during cleanup,
  admission held until a timed-out synchronous write commits once, and
  review of every budget change. No automatic retry. Upload, streaming,
  whole-request timeouts and production transport policy remain separate.
- M7/321. packaging/dependencies.md records two RustSec advisories in the
  original PyO3 pin. The updated lock with PyO3 0.29.3 passed cargo audit
  with warnings denied. Rebuild wheels when changing native dependencies.
  Python extras and browser advisory reviews are still needed.

### Pressure and interruption measurements

- M6/323. docs/profile.md tracks outstanding and peak calls, interrupted
  responses, timeouts, possible lost POST outcomes and time to readmission
  per registered method. The two lifetimes are tested separately in the
  standalone Rust recorder and together in tests/test_profile.py. See
  benchmarks/profile.md and BENCHMARKS.md for two sets of 12 paired runs.
  The shared machine gives inconclusive cost evidence. Export remains open.
- M7. packaging/python-audit.md covers CI and optional package metadata.
  Playwright 1.66.1 with matching Chromium passed all 17 browser tests.
  The Pillow ImageMath advisory remains open. The PNG example uses PIL.Image
  only. Pillow is separate from the core wheel and all extras.

### Unpublished 3.0.0a2 upgrade exercise

- M0/321. packaging/upgrade.md and tools/check_upgrade.py verify the
  in-place upgrade from a protocol 6 alpha 1 wheel with PyO3 0.29.3 on
  CPython 3.11 through 3.15. Both versions use the same private protocol.
  The older executable rejected the new interpreter package before
  application import. The upgraded CLI read existing SQLite data correctly
  and pip uninstall restored the previous inventory. No artifact published.
- The Linux alpha 2 host wheel passed 295 installed checks with seven
  environment-specific skips and 17 Chromium checks. The
  [patched alpha 1 portable build](https://github.com/hugapi/hug/actions/runs/51751703048)
  passed separately. Alpha 2 changes six workspace versions in Cargo.lock.
  The same offline RustSec database returned zero findings and warnings.

### Presentation intent and independent runtime checks

- M4/311. docs/actions.md, tests/test_components.py, tests/test_page_cases.py
  and browser_tests/test_intent.py cover explicit destructive buttons,
  stale warning rejection, native heading levels, forced colors, theme
  overrides and keyboard operation with and without scripts. This cue
  does not impose confirmation or authorize any operation.
- M0/321. packaging/freethreaded.md records a separate CPython 3.14t
  feasibility build on Linux. GIL checks and 285 installed tests passed
  with 17 skips. The ordinary stable ABI wheel remains separate.
- M6/315. The first full HTTP protocol run passed all correctness checks
  but missed the scheduled latency goal on one Hug trial. See BENCHMARKS.md
  for all three stacks and the limits imposed by client scheduling.

### Local reload and static checking

- M3/302/306. tests/test_reload.py checks transitive top-level imports,
  relative package imports and initializers, recovery after syntax errors
  and recreation, same-size atomic edits, unrelated files and Unix link
  replacement. See ARCHITECTURE.md and docs/troubleshooting.md for bounds.
  Windows listener handoff and dynamic imports remain outside this coverage.
- M3/318/324. tests/test_route_checks.py compares editor and CLI diagnostics
  for registered GET, POST, page and stream conflicts and public selections.
  Computed selections remain unresolved until trusted registration checks.
- M3/317. tests/test_runtime_diff.py covers changes to declared types at
  nested public output paths, incomplete evidence and key-like default
  suppression across text and JSON. See docs/runtime-diff.md. Opaque
  return annotations still require manual review and response tests.

### Authored pages

- M4/308. Component, text and template pages share typed query conversion.
  tests/test_page_query.py, tests/test_website.py and browser_tests/test_page_query.py
  cover filters, provider ordering, pagination, feedback isolation and redirects.
  See docs/commands.md. Dynamic route segments remain outside this work.
- M4/309. tests/test_table_columns.py checks developer feedback for missing
  table fields, including typed empty results and reader denial. A dynamic
  empty result has no schema to check. See docs/2.-message-board.md.
- M2/304/317. Registered and standalone OpenAPI responses describe typed
  string-keyed dictionaries, positional and variable-length tuples and
  public string choices. Runtime diff keeps its existing field vocabulary.
  Installed-wheel tests in tests/test_openapi_outputs.py and
  tests/test_openapi_example.py compare native responses and schemas,
  including omitted fields, redirects, errors and inert examples. The
  inventory Python and TypeScript clients passed on loopback. Their
  inventory operations do not exercise positional tuple generation.
- M2/304/317. Local OpenAPI export for registered JSON operations shares
  the query and body plans and the public result shape used by inspection.
  tests/test_openapi.py compares field selections to served bytes and
  tests/test_command_docs.py exercises edits to the timer default. See
  docs/commands.md. Dynamic responses, security policy and stream schemas
  need separate review. Single-function serving still has an opaque result.

### Repeated workload and upgrade checks

- M6/315. All five Hug shipping trials with separate CPU masks met the
  scheduled p99 target. BENCHMARKS.md links raw samples, platform versions
  and the client delay caveat. Current release artifacts need fresh runs.
- M5/323. tests/test_profile.py checks routing and rendering aggregation,
  count parity and privacy. docs/profile.md distinguishes nested timings.
  The 12-pair run includes the new routing stage. Export is still open.
- M7/321. Protocol 6 to 8 upgrades passed from CPython 3.11 through 3.15
  on local Linux x86-64. See packaging/upgrade.md. CI now checks macOS
  wheel tags against both native binaries. Confirm on the final artifacts.

### Local help and discovery

- M3/306. tests/test_static_cli.py runs every advertised command's help
  without a working Python and checks Bash completion in a clean shell.
  Static option suggestions and generated references agree on named lists
  and nullable inputs. Dynamic commands require live inspection. No shell
  configuration is modified. See docs/commands.md.
- M2/304. tests/test_runtime.py and tests/test_stream_diff.py cover grouped
  registrations, command overrides and per-item public field inspection.
  Application access and arbitrary dynamic return values remain unknown.
- M7/321. [Portable build at 49ab5cbc](https://github.com/hugapi/hug/actions/runs/51755053994)
  passed the offline Linux wheel checks for standard CPython 3.11–3.15.
- M4/300/307. The registered shipping form accepts route-specific titles
  and button labels. tests/test_registered_ui.py exercises the exact guide
  in docs/presentation.md, including HTML escaping and validation recovery.
- M6/323. benchmarks/overload.md records five rounds of slot starvation,
  asset and callback checks, write audit and recovery. All passed. Track
  the increase in worker resident memory on a longer run.
- M7/307/311/320. browser_tests/README.md records compatibility on three
  headless engines. WebKit loses immediate typing after fragment activation.
  Keep the minimal expected failure alongside the keyboard recovery tests.
  No manual screen reader or Safari review is implied by these results.
- M2/304/317. Single-function HTTP now includes declared result schemas
  from the shared field projection. CLI help shows requiredness and safe
  numeric defaults. tests/test_openapi.py checks the generated record,
  actual response bytes and redaction of key defaults.
- M4/310/316. With scripts off, polling tables offer a separate-tab GET
  that leaves drafts in place. browser_tests/test_board.py verifies the
  read sends no draft, sees a second user's post and leaves the original
  form usable. All three engines passed. Same-tab navigation can still
  discard edits. See docs/2.-message-board.md and browser_tests/README.md.

### Native worker and deployment rehearsal

- M7/316. The [Unix proxy exercise](docs/proxy.md) and
  tools/check_proxy.py verified two applications on Linux through Caddy
  2.11.9 over local HTTPS. The timer produced 125 twice. The board
  preserved a post across restart and rejected the prior session.
  tests/test_start.py covers denied requests, hidden errors, occupied
  names, teardown and a disconnected write during SIGTERM. Keep the
  single-worker trial private. External hosting, access revocation,
  bounded shutdown and recovery need separate verification.
- M7/321. packaging/upgrade.md records the protocol 6 to 11 upgrade
  and removal checks on five CPython versions.
- M3/300/301. research/usability/score.py computes paired results from
  the five-person offline protocol. tests/test_usability_scores.py uses
  synthetic cases. The first human sessions remain unmeasured.
- M6/323. The shared admission pool allows 16 active callbacks and
  eight waits up to 5 ms. tests/test_queue.py and test_capacity.py
  verify refusal before writes and subsequent recovery. Rust tests use
  paused time for simultaneous permit and expiry. docs/profile.md covers
  queue depth, delay, cancellations and expirations. benchmarks/bursts.md
  compares old and new policies. Export and sustained memory remain open.
- M7/321. [CI at 1badb91f](https://github.com/hugapi/hug/actions/runs/51756783486)
  passed all six jobs including macOS binary and wheel tag verification.
- M3/306. docs/editor.md and tests/test_lsp.py cover nullable choices
  and annotated controls including hover and completion without imports.
- M4/307. docs/records.md, tests/test_record_docs.py and
  tests/test_components.py cover clearing and focusing one nested input
  after success. Source-only checks defer exact member validation to
  the page plan. Private members and record groups cannot be targeted.

### Optional hug studio integration

- M5/313. [Launcher contract](docs/designer.md), tests/test_designer_launch.py
  and tests/test_designer_packaging.py cover isolated launch, public target
  selection, an absent installation and separation of distributions.
  The launcher test uses a mock module. Real editor integration remains open.
- The CLI and optional designer share the preview feature in hug-render.
  Candidate validation, inferred defaults and synthetic HTML use the same
  code as saved previews. tests/test_design_roundtrip.py and research/authoring
  verify reversible overrides on three examples. Page layout needs separate
  evidence. Designer development and release verification run in parallel.
- M7/314. tools/check_docs.py and tests/test_site.py verify bundled links,
  references and assets from an offline export. Missing local guides fail.
- M4/317. tests/test_issues.py verifies ownership, concurrent updates and
  in-process revocation before a held write. Restart drops all demo state.
- M5/323. Protocol 12 adds opt-in local JSONL aggregate export. Read
  docs/profile.md and benchmarks/profile.md. tests/test_profile_privacy.py
  checks export privacy and final delivery. No distributed traces yet.
- M6/323. benchmarks/retention.md records 60 saturation cycles. Worker RSS
  still increased with bounded application history. Verify longer runs.
  tests/test_async_admission.py covers a blocked provider returning after
  HTTP 504. The revised adapter skips new providers and handlers on
  observed cancellation and still unwinds resources.
- M5/313. HOPE 313 now permits narrowly scoped edits in an explicitly
  selected Python page after exact diff review and conflict detection.
  The normal generated form workflow still leaves Python untouched.
- M7/321. At [5935a8c7](https://github.com/hugapi/hug/actions/runs/51759547855)
  Windows and Linux upgrades passed. Repeat on release artifacts.
- M5/313. The [page sketch](docs/page-preview.md) uses the literal
  layout tree in hug-source and the optional preview renderer. Rust
  layout_safety and page_preview tests cover conservative boundaries,
  exact source spans, read-only nodes and the board. hug studio's team
  reports installed function launcher integration at Hug 9419e295 with
  designer b9f78362. File selection and page editing need fresh tests
  across the two branches.
- M3/318. tests/test_table_checks.py and tests/test_checks.py cover
  table options and adjacent imports. See docs/table-checks.md for
  evidence limits. Editor buffers never search disk for sibling modules.
- M5/313. Layout inspection now includes read-only reset and focus
  targets. Board tests retain original spans and reject invalid or
  private fields. [Editor integration](docs/designer.md) records
  the inspection contract. The optional editor is developed separately.
- M6/316. [HTTP shutdown](docs/drain.md) bounds connection drain after
  a stop signal. tests/test_drain.py covers partial uploads, stalled
  readers, admitted writes and nested cleanup. This does not bound
  arbitrary Python work or guarantee completion on forced termination.
- M7/314. [Offline installation](docs/installation.md) covers the base
  wheel and optional dependencies. Runtime checks identify missing
  template support without repeating application exceptions. Site
  tests execute the rendered shipping change and typed examples.

### Application authoring and review (HOPEs 301, 309, 313, 317, 325)

The [authoring guide](docs/application-authoring.md) links the Rust
planner, import checks, typed stubs, page management, projections and
signature review. The Linux installed-worker fixtures exercise generated
shipping and board pages, archive attachment and moves, guarded creation
and attachment, duplication, rename, removal and repeated actions. The
actor fixture checks spoofing, account changes, denial and revocation.
The repeated form fixture checks independent feedback and success links.
These are automated exercises with fictional data.

hug studio separately reported a browser exercise with the planner at
df46f06c. It created a board from two functions, saved and ran it, posted
a row, retained email, cleared and focused text, then undid and redid the
save. This does not establish first-use timing, human comprehension or
complete editor coverage. Guarded layout edits, multi-file recovery,
cross-platform installation and the owner walkthrough remain open.

### Second changes and reload recovery (HOPEs 306, 313, 325)

The generated-app fixtures exercised the original shipping function
unchanged, an express option, a broken annotation and repair while
keeping the entry file byte-identical. The tool-loan example exercised
a generated Literal selector, a renamed input and a new option through
Python, CLI, JSON and the page. The two-table example checked revocation
between a write and its follow-up read. All 14 generated-app and management
checks passed on the installed Linux wheel. These results cover the
framework side of the authoring contract. Editor and human trials remain
separate. See [the guarded projection](docs/guarded-layouts.md) and
[the tool loan walkthrough](docs/stub-roundtrip.md).

### Reopening a page (HOPEs 309, 310, 313, 318, 325)

The editor team reports 63 Rust tests and 84 installed checks for
hug studio 4ecc1e91 with Hug 3e292eb2. Framework integration tests
separately exercise [adding a form and a scoped table](docs/insert.md)
and [repairing stale field references](docs/repair.md) after a rename.
The stale page returned HTTP 500 and no form. Earlier sessions could
not submit. The repaired form retained the email, reset the new input
and preserved existing posts. The CLI now points to the sibling function
and both invalid options without importing the application.

Account-aware readers get the verified identity per request. Tests in
tests/test_scoped_readers.py include concurrent accounts and the actual
guide. [Control inspection](docs/guarded-layouts.md) distinguishes shared
and scoped readers. It cannot prove query or business rule correctness.
[Refresh hints](docs/connection-hints.md) use observed calls on one
collection and still require a decision. No handler runs during planning.

### Account boundaries and component removal (HOPEs 309, 313, 325)

The installed Linux authoring suite passed 17 generated application tests
and three management tests with the removal fixture enabled. Disconnecting
and removing a writer kept the remaining page usable. A prior session
received 403 and a valid new session presenting the removed key received
409. Neither changed the saved task. [Removal](docs/remove.md) leaves
whole groups, root replacement and ambiguous comments for direct editing.
The planner indexes each selected module once per draft. A regression
fixture selects 17 forms from a single 1 MiB source without counting
the source against the budget 17 times.

### Site navigation and theme (HOPEs 311, 313, 325)

[Site settings](docs/site-authoring.md) apply to registered composed
pages. Live pages and inert previews share validated theme tokens.
Navigation is opt-in and every link is visible to visitors. Moving or
deleting a linked route requires resolving the link first. Runtime
checks validate destinations. Static authoring accepts a narrower set
of literal declarations and stops on unresolved code.

The Linux protocol 13 wheel ran 480 installed tests with 34 skips.
Eight site integration checks passed, including rejection of invalid
settings in runtime checks and JSON inspection. The tutorial served
both pages with the expected active link. Chromium exercised keyboard
navigation at 320 pixels with and without scripting. Manual assistive
technology testing and the integrated designer workflow remain open.

### Repeated readers, navigation review and local HTTPS

The generator assigns keys to repeated tables in new layouts. Three
installed checks verified independent cursors, success refreshes and
account revocation. [Movement](docs/movement.md) preserves provider,
key and event bindings across sibling groups. The nine movement cases
include the guarded board. Reordering across namespaces is refused.

Full runtime exports now include explicit menu labels and paths.
Strict diff reports changes without printing label text. Function-only
exports omit the menu. The local [Caddy trial](docs/proxy.md) verified
that a link to a guarded page did not grant access to its rows. A
session cookie alone also failed to authorize a fragment refresh.

The protocol 13 browser run executed 34 cases per engine. Chromium and
Firefox each skipped the WebKit-only probe. WebKit reproduced the known
[fragment caret issue](research/webkit-fragments.md). The separate
keyboard recovery test preserved the draft on all three engines.
Linux local wheel upgrades from protocol 6 to 13 passed on CPython
3.11.15, 3.12.16, 3.13.18, 3.14.10 and 3.15.2. Hosted Windows on
c94d690d reported a denied test file replacement. The fixture now
retries transient Windows denials for up to 300 ms of added delay.

### SQLite comparison correction (HOPE 315)

The inherited descriptor in the original board driver changed asyncio
socket behavior. Discard that comparison. The [replacement and raw
samples](benchmarks/board.md) cover five alternating pairs on the
protocol 12 development build. All dispatched pages verified. One
scheduled Hug ticket in measurement and one in warmup never dispatched.
This evidence is limited to paginated reads at the offered rate.

### Shared sections and shipping rehearsal (HOPE 311, 313, 325)

At `d01b0a80`, the source catalog resolves literal display-only helpers
in the page module. The renderer expands verified references in inert
previews. Insertion and shared text edits preserve other controls. Five
installed checks cover both consumers of a same-length text edit, guarded
access and stale revisions. The clean Linux x86-64 source archive passed
259 Rust source, author and renderer checks. A wheel rebuilt from that
archive passed 467 installed tests with 27 skips. Reinstall, removal and
upgrade from the earlier protocol passed on CPython 3.11 through 3.15.

[Shipping site](docs/shipping-site.md) keeps the calculator intact and adds
two public pages in a sibling file. Three installed tests exercised both
rates, editing the shared note, adding express, rejecting an unknown speed
and recovering from a syntax error. Local Chromium showed 45.0 for a 10 kg
international parcel at widths 1100 with scripts and 320 without scripts.
[Facilitator notes](research/usability/existing-script.md) keep this exercise
separate from the original usability scores. No participant results yet.

[Batch repair](docs/repair-batch.md) requires explicit replacements for
every known stale use of a selected action. Six new Rust tests cover
multiple modules, distinct actions, conflicting choices and uncertain
bindings. Dynamic and protected uses still require manual review.

### Text tools and field corrections (HOPE 304, 307, 313, 321)

At `ebbfefe2` the CSV and PNG examples opt into
[display settings](docs/presentation.md). The old renderer lost a leading
blank line. Chromium, Firefox and WebKit now preserve blank rows, tabs,
quoting, literal markup and indentation with browser line endings. At
320 pixels the result scrolls with the keyboard and the viewport stays
within its width. Two installed checks for the offline dev and Python
help examples passed. A separate [CPython 3.14t experiment](packaging/free-threaded.md)
requires a different build and has no release support commitment.

Protocol 14 pairs the native callback with the Python
[input correction](docs/input-errors.md) contract. A recognized rejection
is distinct from a failure and a successful result. The CSV wrapper
translates only a known domain error. Protected JSON operations keep
provider, handler and cleanup exceptions private. Template responses
give a generic 400 for an explicit rejection. No automatic rollback.

### Protected HTML and browser validation (HOPE 305, 307, 311, 315)

The [HTML comparison](benchmarks/board_html.md) uses independent cookie
sessions and protected copies of the same board data. The correctness
run at 50 operations per second for two seconds per workload verified
100 full pages, 100 table fragments and 100 confirmed writes for each
candidate. Both read replays verified 200 responses each. No uncertain
or duplicate commits. These short checks do not establish relative speed.

At `91eab55b`, blank required browser numbers have a required-field
message. The shipping site passed local Chromium keyboard and axe checks
with the updated worker. Enhanced board feedback uses one status region.
The browser suite passed 39 cases with one WebKit-specific skip. Actual
spoken feedback and physical browser zoom remain unverified. A 4 KiB
pipe reproduced a CI timeout in the test server. Keeping diagnostic
streams writable passed the local regression. Recheck hosted Windows.

### Named display arguments (HOPE 313, 325)

[Reusable sections](docs/sections.md) can now take
[required keyword-only strings](docs/section-arguments.md). Inspection
distinguishes a name in a shared definition from a literal at one use.
The planner checks the selected provider before and after a proposed
change. Six installed tests include a protected and public placement,
an equal-length edit, denial, provider mismatch and stale layout checks.
A local source, authoring and preview run passed 280 tests. Computed
calls stay opaque. Integration into hug studio remains a separate check.

### Offline reference search (HOPE 314)

The two shipping references previously followed twelve incidental mentions
of `calculate_shipping`. Both now appear first, preserving navigation order
within a tie. A fresh local wheel passed six installed documentation tests
and two offline Chromium tests including keyboard selection by dotted name
and CLI path. This measures lookup behavior, not human task completion.

### Local HTTPS and recovery (M7)

The [proxy exercise](docs/proxy.md) passed on Linux with Caddy 2.11.9.
Revoking a grant while cookies and identity stayed the same denied the
page, fragment and write. Handler logs stayed unchanged. Restoring the
grant admitted one write. After a separate board restart, restoring the
earlier SQLite backup recovered only the first row and accepted a fresh
write. Five workers exited cleanly. This is local evidence. Proxy
credential rotation, off-site recovery and production deployment remain open.

### Saved controls and public data (HOPE 313, 317, 319, 320, 325)

[Form success](docs/form-success.md) and [table options](docs/table-options.md)
share the same guard and layout verification. Two installed board cases
exercise stale columns, correction, retained success links, cleared fields,
one-row paging and disabled polling. A focused installed test confirmed
that a record leaf can receive focus while its parent fails page planning.
The source picker now filters unresolved success targets without erasing
the original preview fields. Manual nested targets remain Python edits.

[Source comparison](docs/runtime-diff.md) now reports direct registration
kinds and changes to the summary line. A one-for-one provider replacement
left runtime snapshots identical while a manager's $500 approval changed
from refusal to success. Strict diff now flags this as providers_unknown. Keep direct authorization tests. [HTTP fixtures](docs/fixtures.md)
compare nested JSON responses exactly, including unexpected new fields.

Windows 3.12 at `8fea26e4` completed 535 tests with 80 skips, including
a pass for the output-pipe regression. The Linux 3.12 development wheel
identified in the [browser report](research/cross-engine.md) completed
549 installed checks with 14 skips. This wheel predates the record
picker correction. [The tracker](examples/issues/README.md) can open and
list issues in separate browser contexts. Status updates and revocation
are exercised through JSON. A denied refresh keeps the keyboard position
and preserves an unrelated draft. Desktop and assistive technology
trials remain open.

### Table choices and file selection (HOPE 305, 307, 309, 313, 315)

Protocol 15 isolates [reader choices](docs/table-filters.md) per placement.
The installed tests in tests/test_reader_filters.py exercise nested tables,
a rejected query before any read or write, preservation after a write and
revocation. Seven browser tests passed in each of Chromium, Firefox and
WebKit. The [five paired refresh runs](benchmarks/board_html.md#table-refresh-results)
use a frozen protocol 14 build. Each stack completed 15,000 measured
refreshes. No new control or page is covered by that timing.

Protocol 16 adds [one bounded file](docs/file-input.md) to an unregistered
local UI. Both 24,000-byte PNGs from the [transport trial](research/authoring/png-picker.md)
produced the same thumbnail. The larger 24,001-byte fixture failed validation.
An initial build printed a file-handler exception containing bytes. The
rebuilt Linux wheel passed the local stderr and HTTP regression and completed
586 installed tests with 15 skips on CPython 3.12. This run predates the
desktop launch and designer name changes. Direct file annotations are
visible in source inspection. Computed metadata and aliases remain unresolved.

Chromium with axe 4.10.3 checked the PNG example at widths of 320 and
1,280 pixels. Initial, invalid and success states had no incomplete checks
or violations. Keyboard tests passed across Chromium, Firefox and WebKit.
Manual assistive technology and human file-transfer comprehension still
need separate evidence.

### hug studio and browser launch (HOPE 306, 313, 321)

The user-facing editor name is now lowercase. The module, package and
recovery file names stay stable. A fresh offline CPython 3.12 environment
ran eight launcher checks with one skip, all 16 reload tests and all five
packaging tests. [Desktop handoff](docs/browser-launch.md) uses a shared
system launcher in the preview and live worker. Automated tests inspect
commands and opt-out behavior. Real desktop integration remains unverified.

### Filtered page generation and dependency review

The `repeated_tables --filtered` fixture composes two proposed filter
edits with a guarded page in memory. All four installed cases in
tests/test_generated_repeated_tables.py passed, including independent
success links, paging, an unknown choice and same-session revocation.
The tests exercise the shared planner and worker. Visual editor
interaction is a separate check. Invalid file declarations with computed
limits are excluded from proposals even when a reader has a default.

The [updated dependency check](packaging/dependencies.md) covers 182
locked packages including multipart. Cargo audit reported no advisories
or warnings. The optional [Python dependencies](packaging/python-audit.md)
retain an open Pillow ImageMath advisory. The example uses PIL.Image.

### Reviewing a shared change (HOPE 301, 313, 325)

The [display argument planner](docs/section-arguments.md) can lift a
literal into a required keyword, adding its original value to every known
call. The generated site fixture checks a public page and a provider-guarded
page before and after the lift. Editing one placement then changes only
that page. Reviewers still need to account for callers outside the supplied
workspace. [Section help](docs/section-help.md) is opt-in, plain text and
absent from live and preview HTML. Public docstrings can appear in docs.

The Linux protocol 16 wheel with the preview caption correction passed
612 installed cases with 18 skips and 67 Chromium cases with one skip
on CPython 3.12.16. These counts include skipped cases. Local HTTPS
proxy checks passed, including restored board writes and same-session
revocation. Workspace tests, 21 extension tests, Rustfmt and Clippy passed.
This run preceded the multiline and installed manual changes.

### Failure and recovery (HOPE 9, 315, 320)

[Reversed retention pairs](benchmarks/retention.md#reversed-pairs-with-disconnected-clients)
recorded one application commit per held ticket for 3,840 writes, half
without an HTTP confirmation. The verifier compares ticket ranges, worker
identities, final quiet audits, fixture metadata and route outcomes.
No production durability or memory bound follows from this fixture.

The board exercise exposed a difference between enhanced and native
textarea submissions. The new regression checks both request bodies and
Python CSV rows. Chromium reproduced the issue before the correction.
Chromium, Firefox and WebKit passed after aligning the enhanced submission
with native CRLF handling. This change applies only to composed forms.

### Installed manual (HOPE 306, 314, 321)

`hug docs --manual` renders embedded guides and four reference modules in
memory. No current project, interpreter or writable scratch directory is
needed to read it. The [Linux trial](packaging/manual.md) exported the same
74 files as the matching checkout, including all 70 pages and both search
indexes. The wheel was 5,544,723 bytes against 5,443,834 before the manual
and multiline edits. The difference includes other source changes.
The CPython 3.12 installed run completed 618 cases including 18 skips.
The byte comparison catches missing guide entries in the reviewed input
list. Keep the list in crates/hug-cli/src/docs/manual.rs in sync when
publishing a guide. No deployment or package publication took place.

### Follow-up release reviews (HOPEs 302–325)

The [core review](research/core-readiness.md) and [application review](research/application-readiness.md)
track reproducible gaps. Updates since the reviewed build follow.

- The installed Linux wheel with SHA-256
  `eac24cd2b8afa6b4137085aff60e0c58c8388feecb7e15428db0b35bf3465cb5`
  passed five [revocation checks](browser_tests/test_revocation.py) on each
  of Chromium, Firefox and WebKit. The client cancels pending sibling
  reads after a denial. An ignored board insert now retains the draft
  and fails instead of returning a success redirect.
- The same wheel passed nine launcher tests with one Windows skip and
  five packaging checks. The designer team paired core `f5100fe6` with
  designer `6121c27b` on CPython 3.12 and 3.15. It reported 137 checks on
  each and four refused mixed installations or launches across protocols
  14 and 16. The protocol checks compatibility, not artifact authenticity.
- [Source checks](docs/routes.md) reject invalid literal paths without an
  import. Query binding and typed path segments are supported.
  [Runtime diffs](docs/runtime-diff.md) compare whole-app asset mounts.
  Adding files under an existing mount still needs independent review.
- The [editor trial](benchmarks/editor_siblings.md) covered unsaved changes
  to an imported function. The [CPU trial](benchmarks/cpu.md) measured
  direct workers. Neither establishes a production limit.
- Rehearsed the [offline exercise](research/usability/README.md) using
  Linux unzip, a fresh CPython 3.12 environment and the quickstart.
  The trial archive now sets owner traversal on the empty project folder.
  No human outcomes recorded. The [transfer task](research/usability/transfer.md)
  stays separate from unaided first use.

### Accounts, address binding and recovery (HOPE 302, 304, 307–310, 319–321)

- [Registered forms](docs/providers.md#protect-a-standalone-form) recheck
  the account before display and submission. Browser tests cover a
  changed account, a stale tab and revocation with an invalid draft.
  The [Windows job](research/windows-reload.md) on a616f64d passed 16
  reload cases and skipped two symlink cases. Windows still rebinds.
- [Typed path parameters](docs/routes.md) work in pages, templates,
  JSON operations and streams. [OpenAPI checks](research/path-api.md)
  verify path inputs separately from query fields and JSON properties.
  [Page tests](tests/test_page_paths.py) cover redirects, receipts,
  paging, duplicate sources and revocation. See the [catalog matrix](research/parity-matrix.md)
  for the paged result schema and cross-interface recovery checks.
- Protocol 19 on Linux CPython 3.12 ran 684 installed cases with 27 skips.
  Each engine ran 77 cases. Chromium and Firefox skipped the WebKit probe,
  which still failed as expected on WebKit. These counts precede the
  additional [resource browser suite](browser_tests/test_page_paths.py).
  The [proxy crash trial](research/interruptions.md) confirmed different
  database outcomes behind the same HTTP 502. The [reload counters](research/reload-plans.md)
  confirmed fresh identity checks on every request in that fixture.
- The [fixed-resource trial](research/resource-edit/README.md) required
  one wrapper per book. Protocol 20 tests ordinary partials with copied
  private keyword-only integer and string identifiers. [Reader tests](tests/test_bound_reader.py)
  and [writer tests](tests/test_resource_partial.py) cover configuration
  failures, switched actors, changed targets and private error messages.
  This does not solve simultaneous edits to the same record.

### Page links and account changes

- HOPEs 308–311 and 325. [Local links](research/local-links.md) use fixed
  registered pages. The [installed checks](tests/test_page_links.py)
  distinguish route visibility from access, including after revocation.
  [Keyboard navigation](browser_tests/test_page_links.py) passed on Linux
  in Chromium, Firefox and WebKit with enhancement on and off. Static
  previews omit destinations. Review aliases and cross-module references
  manually before moving routes.
- Protocol 21 includes link nodes. The [account switch regression](research/resource-edit/README.md)
  demonstrated stale rows after a committed write and lost confirmation.
  Enhanced reads beside forms now verify scope before invoking a reader.
  Six isolated browser checks passed in each engine. Already delivered
  data can remain in browser memory. Navigate on account changes.
- Hosted run 51832921914 at 5efa9dfe passed Linux native, Linux wheels
  on 3.11, 3.12 and 3.14, and Windows 3.12. macOS was still queued.

### Mounted images and the solo exercise

Protocol 22 at 50bbe65e supports [local images](docs/routes.md#show-a-local-image)
and links to fixed template pages. The image placeholder in source preview
never loads the file. In an application the asset is public independently
of page access. An explicit text alternative or decorative choice is required.
The [blog example](examples/blog/README.md) caught a template destination
incorrectly excluded by the initial implementation.

The rebuilt Linux x86-64 wheel SHA-256 was
`bbf7498b7e2c278f84fbc4df10295dcc244d81bc37fc65054a8163306805271e`.
Installed discovery ran 730 tests with 27 skips. A separate check ran
three [kit tests](tests/test_trial_kit.py). Extracting the [solo
walkthrough](research/usability/owner.md) and installing offline into
a fresh CPython 3.12 environment returned 12.5 and 45.0 for the two CLI
quotes. This is a packaging rehearsal. Owner observations are pending.

### Scoped reader helpers and explicit refusal

[Shared table sections](research/table-sections.md) are opt-in for
authoring. Preview expands a checked helper into a title and inert
table. Editing its call preserves the definition. Review discloses the
reader, scoped key, selected fields, default filters and actor mapping.
The [runtime exercise](research/table-sections-runtime.md) checked five
installed cases and two in each browser engine. Key and actor failures
prevented reads. The earlier complete protocol 22 run exercised 90 cases
per engine. Chromium and Firefox skipped the isolated WPE probe. WebKit
retained its [known failure](research/webkit-fragments.md).

[Protocol 23](research/busy.md) distinguishes an application's explicit
capacity refusal from invalid input and unknown write outcomes. A
[real lock check](tests/test_busy_storage.py) received 503 before releasing
an exclusive SQLite transaction. The writer declined only after a failed
BEGIN. The draft was preserved, the read count stayed unchanged and a
deliberate retry stored one row. The application owns this promise.

[Actor declarations](research/actor-diff.md) add evidence to registration
comparisons. A same-count change from an actor to a resource now requires
review. Unchanged positive counts still require direct tests of access.
A legacy registration lacking evidence of its actor is unresolved.

The macOS Arm job on 5efa9dfe expired before a hosted runner was allocated.
Intel verification now runs separately. Do not infer platform results
from another architecture's wheel.

### Reviewable result fields and shared submissions

The [hosted protocol 23 run](https://github.com/hugapi/hug/actions/runs/51835752801)
at `33103e71` passed the native job, Linux wheels on CPython 3.11, 3.12
and 3.14, and CPython 3.12 wheels on Windows and both macOS runners.
Subsequent changes require their own verification.

The Linux x86-64 development wheel with SHA-256
`f6a556c8bea32dc4097fa23787c49f6ce05f6e81383a0391f99756be655647a9`
ran 765 installed tests with 28 skips and 94 browser tests per engine.
Chromium and Firefox skipped the WPE probe. WebKit retained the known
keyboard fragment failure. This includes the declared board output
comparison and exact CLI fixture fields. It predates the stale-column
check, adapter signature warnings and reusable form work.

- [Board field review](research/board-exposure.md) compares the declared
  row, the stored record, the JSON binding and the table independently.
  [Application audit](research/application-gates.md) tracks wider gaps.
- [Interface audit](research/interface-gates.md) records duplicate
  registration, numeric default and signature replacement cases.
- [Shared form](docs/form-sections.md) is a runnable guide used by the
  renderer and installed tests. The planner checks the writer and scoped
  placement. Policy inside the writer remains the application's decision.
- [Sustained overload](benchmarks/sustained.md) includes two history
  controls, supervisor observations and a separate SQLite round trip.
  It does not establish a memory ceiling or storage throughput guarantee.

### Paired development installs

At `743e187a`, [hug studio](research/studio-pair.md) installs separately
or through the `studio` extra. The [shared repair](docs/shared-repair.md)
proposes one edit to the form helper and identifies the affected pages.
The [worker upgrade rehearsal](research/runtime-upgrade.md) verified
protocol 22 to 23 and rollback on four Linux interpreters. The
[hosted matrix](https://github.com/hugapi/hug/actions/runs/51838520064)
also exercises Linux 3.13 and native Windows and Mac installations.

The later x86-64 Linux development build with SHA-256
`43d1462658fa73b99e677cf3444012e7bcabb8e415ebd281f0e0de1a2cf4affc`
ran 786 installed checks with 29 skips and 94 browser cases per engine.
Chromium and Firefox each skipped the WebKit-specific test. WebKit
retained one expected failure. The local TLS proxy and both interruption
cases passed. This build precedes the public class inventory, updated
dependency notices and access recovery page.

### Development checks after 121702ab

The Linux x86-64 CPython 3.12 archive with SHA-256
`d6de2795769d00141249e727af9a432f4448429d141a7dff5bf91d89e5a26ec3`
produced a wheel with SHA-256
`0599590a69f5b6c82b717e5a0bc4f22c1d2bbe96991749b5ad1a192ca442a800`.
It includes the class inventory (303), [access recovery](research/unstyled.md)
(309, 311) and [dependency notices](packaging/notices.md) (321). The
archive's own checker passed after the checkout gained a research note.
796 installed cases ran with 29 skips. 98 browser cases ran per engine,
with one WebKit-only skip each on Chromium and Firefox and one expected
failure on WebKit. The Caddy trial and both interruption outcomes passed.
The [typing check](packaging/sdk-typing.md) and experimental editor checks
ran separately. No human or production deployment results are implied.

- 301, 317, 319. [Legacy review](research/legacy-review.md) distinguishes
  a new output field from an unchanged declaration with changed behavior.
- 312, 320. [Issue recovery](research/issue-recovery.md) passed four
  installed checks plus a two-worker restart. The expense example now
  rejects ignored writes. These later examples were tested separately.
- 321. [Reproduction](packaging/reproducibility.md) and
  [platform upgrade records](research/runtime-upgrade.md) distinguish
  rebuilding a wheel from verifying a specific installer.
- 323. [Protected form accounting](research/profile-outcomes.md) was
  retested on a later development wheel after four completed POSTs were
  incorrectly reported as abandoned.

### Protocol 28 rehearsal

The [archive and installer checks](research/release-evidence.md#protocol-28-compiled-function-rehearsal)
at `2ab62503` include 1,141 installed passes, desktop previews and three
browser runs. [Keyboard evidence](research/webkit-keyboard.md) still
shows lost keystrokes after a no-script error link in Linux WebKit.
Later fixes below need a fresh paired build.

### 327 · First-class examples

The [type fidelity matrix](examples/fidelity/README.md) at `6582f551`
covers HOPEs 305, 317, 320 and 327. Keep direct Python arguments unchanged
unless the example explicitly uses a member or standard typed literal.
The static reader records type evidence separately from the wire value.
[Installed tests](tests/test_example_fidelity.py) check exact Decimal text,
scale, enum identity, optional inputs, wrong results and handler corrections.
The default interface suite still selects returns. Only
`--include-failures` adds qualified InputError cases. It excludes opaque
decorators and matches public evidence on each adapter. MCP preserves its
text and adds structured field corrections.

Linux x86-64, CPython 3.12.16, core wheel `cf13dc3057ca`, Flutter wheel
`7b55523f599d`, MCP 1.30.0. The matrix had 78 selected checks, including
70 on ten cases across all seven adapters. Explicit fixture reports also
listed 15 unselected checks. A separate counter saw no import on plan or
missing prerequisites, then one import and call per requested adapter and
case. No retries. A real HTTP listener verified the decimal response and
400 correction. The [rendered checks](flutter/check_fidelity.py) and
[terminal PTY](tests/test_tui_pty.py) preserved the 20-digit whole part
and cents. Chromium also loaded two examples without submitting and showed
the divisor correction. Session checks alone do not cover widget behavior.
The browser probe sent decimal strings. Large JavaScript numbers, time
zone conversion, arbitrary constructors and automatic record examples
remain outside this evidence.

The source [collector](crates/hug-source/src/examples.rs) and
[catalog](crates/hug-source/src/catalog.rs) parse literal cases and validate
version 1 companion inputs. [Source tests](crates/hug-source/tests/examples.rs)
and [companion tests](crates/hug-source/tests/example_catalog.rs) cover
stale, untrusted, conflicting and sensitive cases.
[Runtime tests](tests/test_named_examples.py) exercise the Python decorator.
[Installed examples](tests/test_example_inspect.py), [explicit checks](tests/test_selected_example.py),
[adapter cases](tests/test_example_fixtures.py), native (`7d29a570:tests/test_desktop_examples.py`)
and [web drafts](browser_tests/test_example_loading.py) check reuse.
[OpenAPI](tests/test_openapi_example.py) and [project references](tests/test_docs_examples.py)
require opt-in for generated examples. See [the guide](docs/fixtures.md).
The companion [edit planner](crates/hug-source/src/example_edits.rs) returns
a proposal. [Rename tests](tests/test_example_recovery.py) exercise stale
input repair. [The shipping walkthrough](examples/quotes/README.md) has
one [price regression test](tests/test_quotes.py) and a [browser replay](browser_tests/test_quotes.py).
[Positional examples](tests/test_selected_example.py) restore supplied
arguments before the slash. [Observed results](tests/test_observed_limits.py)
require explicit disclosure and reject unsupported numeric ranges.
The [shipping fixture](examples/shipping/file.calculate_shipping.hug.json)
selects seven adapters for three quotes and CLI and HTTP for invalid input.
[Installed checks](tests/test_fixtures.py) cover the plan, missing extras
and a narrower selection. With curses and the app and MCP extras, the run
passed 24 checks including documentation. Session checks do not render
clients. Adapter selection stays local to the fixture.

[Interface planning](tests/test_fixture_plan.py) reports adapters and
reset behavior before any project import. Verify both studio hosts through editing, stale repair, preview,
a deliberate mismatch and recovery. The first [composed state fixture](examples/board/board.home.hug.json)
checks a public board with one linked write and read. [Planning](tests/test_page_case.py)
covers stale approvals and invalid cases. [Qt](tests/test_native_page_fixture.py)
and [script-free browser](browser_tests/test_page_fixture.py) exercise the
actual controls. Guarded flows, multi-step states and studio editing of
page fixtures remain open.

### 328 · Using existing Python libraries

[Source](crates/hug-source/src/library.rs) inspects one level at a time.
[The SDK](docs/library-api.md) exposes the same data. Native (`7d29a570:tests/test_desktop_library_browser.py`)
and [web](browser_tests/test_library_browser.py) let a developer inspect a
function and select types before trusting the import. The [command tests](tests/test_library_command.py)
check origin changes and the [parcel ledger trial](research/library-acceptance.md)
covers a real installed re-export. [Revision tests](crates/hug-source/tests/library_freshness.rs)
cover changes to package initializers and same-size source edits. The revision
hint cannot authorize execution. Compiled extensions without stubs have no
verified static signature. [Trusted inspection](docs/library-inspection.md)
can request a live signature separately. The [planner](crates/hug-author/src/page/library.rs)
checks the [import path](crates/hug-author/tests/library_origin.rs) and writes
an ordinary Python import and reviewed scalar binding into the proposal.
[Generated application tests](tests/test_generated_app.py) run that source
on both surfaces. [Moving the generated application](research/library-relocation.md)
exposed a new optional field after a dependency update. The saved binding
now requires explicit types for every input. A reopened editor can call
`check_library_binding` with a fresh catalog and a reviewed signature for
a file-backed extension. Cancellation (`7d29a570:tests/test_desktop_library_browser.py`)
covers stalled native imports before a window becomes interactive.
Keyboard checks (`7d29a570:tests/test_library_keyboard.py`) and [browser checks](browser_tests/test_library_browser.py)
cover deliberate inspection of compiled functions and a separate launch.
Verify the reviewed selection and generated app in both studio hosts.
Broader stub coverage and authoring from built-in modules remain open.

### 329 · Adaptive application discovery and layout

The [source model](crates/hug-source/src/adaptive.rs) selects a layout
from public declarations. [Settings](crates/hug-source/src/adaptive/settings.rs)
preserve unmodified TOML and review order by project-relative identity.
Desktop (`7d29a570:tests/test_adaptive_desktop.py`) and [browser](browser_tests/test_adaptive.py)
check independent forms and narrow displays. See the [beta checklist](PRIVATE_BETA.md).
The native project browser (`7d29a570:tests/test_project_desktop.py`) and
[web project browser](browser_tests/test_project_browser.py) read one level
at a time. [Authority checks](tests/test_adaptive_authority.py) cover
authored pages and live registrations on implicit launches. Module launches
inherit project and package preferences. The [10,000-file measurement](benchmarks/adaptive_discovery.md)
covers static discovery and explicit search. [Paired checks](research/beta-adaptive.md)
cover the first nested project build. Both renderers now support explicit
project search and module grouping. [Native](research/adaptive-native.md)
and [browser](research/adaptive-web.md) exercises used 10,000 source files,
separate drafts and explicit trust. Project catalogs apply directory exclusions
when following re-exports. Search returns local aliases by their exported names.
See [static checks](crates/hug-source/tests/adaptive_browse.rs) and
[trusted alias tests](tests/test_library_alias.py). Direct registration filters and layout
explanations passed a local update rehearsal on dc3e680c with studio
d130b9e6. Desktop assistive checks and provider deployment remain open.

### 330 · Flutter application rendering

[Shared widgets](flutter/lib/controls.dart) render scalar inputs, choices,
status and validation. The [application](flutter/lib/application.dart) reflows
compact forms, retains drafts and refreshes linked recent rows. The
[preview bridge](flutter/runtime.py) uses the installed protocol 28 Python
worker primitives and Rust prepared forms. Desktop uses private pipes.
Web uses an ephemeral loopback origin. See the [build](flutter/BUILD.md),
[widget tests](flutter/test), [bridge tests](flutter/test_runtime.py)
and [trial](PRIVATE_BETA.md#flutter-preview).

The [desktop opening tests](tests/test_desktop_open.py) model an interactive
parent for Ctrl+C. Background shells can pass ignored SIGINT through exec,
letting the fixture time out with exit 2. With the installed b90f1445 and
dc9a121e wheel pairs and a fake Linux peer, public and protected openings
exit 130 and clean up. The runner's signal disposition is restored.

Keep the established Qt and HTML paths available. Full studio editing,
guarded pages, complex controls, navigation, offline mobile packaging,
physical devices, broader accessibility and release packaging remain open.

### Managed effects evidence

Local Linux rehearsal, 29 December 2026. See the draft
`HOPE-9999--Managed-Effects.md` in the HOPE repository at `9cf5db6`.
This adds a draft mapping and retains the human review requirement under
HOPE 301. The automated expense check is a separate fixture.

Use a disposable Python 3.12 environment and home-backed temporary directory.
Build a fresh core wheel with `uv build --python python3.12` and run
`python -IB tools/check_wheel.py DIST --receipt RECEIPT.json`. Use the
[Flutter build instructions](flutter/BUILD.md) for the paired renderer wheel.
Install both wheels with the scripts and MCP extras, uvicorn, playwright,
asgi-lifespan, Pillow, mypy, SQLAlchemy, Marshmallow, botocore and Jinja2.
Use the installed CLI beside that interpreter. Keep the isolated display
driver on the system Python with GI and AT-SPI.

| Interface | Reproduction and observation |
| --- | --- |
| Python | In `tests`, run `python -m unittest test_managed_effects`. The same checkout uses SQLite, fakes and real Local, ephemeral HTTP and stdio MCP clients. Cancellation, amount changes, stale grants, transport failures and abrupt process exit have separate assertions. |
| CLI | The same suite launches the installed executable. A dry run wrote audit events only. Recording then replaying used the fixture after removing the journal. Drift failed. A child process could not use a live default. |
| HTTP | The suite runs a native provider-protected POST and reads OpenAPI. The demo's inferred POST returned 403 for 501 cents and 200 for 125. Only checkout appeared in the schema. |
| MCP | The SDK listed checkout alone, verified approval metadata, received an error for 501 and a typed receipt for 70 over stdio. |
| Desktop | `/usr/bin/python3 flutter/check_managed_effects.py desktop PATH_TO_HUG` uses a private virtual KWin session, D-Bus and AT-SPI. An over-limit submission left the journal absent. Correction to 125 produced demo-1. |
| Web | `python flutter/check_managed_effects.py web PATH_TO_HUG` drove the installed Flutter web client in headless Chromium. Use the Playwright browser or set CHROMIUM to its executable. The same denial and correction produced one receipt. |
| Terminal | In `tests`, run `python -m unittest test_tui_pty.Terminal.test_managed_checkout`. Keyboard submission over a real PTY returned demo-1 and the terminal settings were restored. |

Verify mappings with `python tools/hope_status.py --hope 301 --hope managed-effects --verify --wheel WHEEL`.
The remaining human walkthrough, real financial settlement, multi-process
authorization and durable recovery are outside this evidence. No remote
service, real message delivery or beta activation is required.

## Fresh-start agent trials

[Maintenance results](ai/ribbon/MAINTENANCE.md) separate generation,
recovery and edits from passing snapshots on the merged development wheel.
One of 120 whole-file edits and none of 120 line-tool edits passed the
hidden arithmetic checks. Both numerically passing files across all phases
added a needless file read. No time or token saving is established.

## Ribbon World · historical campaign, 30 December 2026

[Site and verification](website/README.md) use site base 20e7dac9 and a
separately installed 938e8843 wheel. [Film sources](website/film/README.md)
describe offline assembly. The [draft amendment](../HOPE/drafts/HOPE-9999--Human-First-AI-Assisted-Development.md)
is at HOPE 19b84c2. [The separate study](ai/ribbon/RESULTS.md) retained
all nine pilot and 132 broader completions. No arm passed any maintenance
edit. No human outcome was measured. No runtime or beta change is proposed.

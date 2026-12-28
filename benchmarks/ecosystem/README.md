# Installed package audit

The [manifest](targets.json) froze 54 public calls from 20 distributions
before the resolver changes. Commit `68c99ad3` includes the original inputs.
Each array lists positional arguments. A nested array is one collection.
Run only with trusted wheels and dependencies. This benchmark imports real
packages and invokes their code with the current user's permissions.
It also grants local HTTP and MCP access for one named target at a time.
Use an isolated host where other local processes are trusted.

The `reachable` measurement starts from `hug library --installed --json`
and checks each visible import root and child entry before opening it.
The frozen target tells the probe which visible link to follow. A listed
symbol counts even if read-only. This measures navigation separately from
direct qualified lookup, search relevance and execution. Earlier reports
without the measurement remain comparable on the other columns.

## Repeat on Linux

Use one clean environment per build. Set `CORE` and `FLUTTER` to absolute
paths to the local wheels. Run from the project root with uv and the
system libraries needed by headless Chromium. No display is required.

```sh
suite=benchmarks/ecosystem
trial=$(mktemp -d)
uv venv --python 3.12 "$trial/env"
python="$trial/env/bin/python"
uv pip install --python "$python" "$CORE" "$FLUTTER" -r "$suite/requirements.txt"
"$python" -I -m playwright install chromium
"$python" -IB -m unittest discover -s tests -p test_ecosystem_audit.py
"$python" -IB "$suite/audit.py" "$trial/matrix.json"
```

Add `--direct-only` to skip the wrapper suite and both terminal probes.
The four direct transport checks still run. The default is three concurrent
targets. On a busy or memory-constrained host use `--jobs 1` to reduce
contention during timed imports. CLI subprocesses run in new temporary
directories. The output
records the selected Python and distribution versions, executable hash,
Hug installation records, manifest digest, aggregate counts and one row
per frozen call. Keep the full reports for both builds. Compare package
versions, target names and inputs before interpreting a difference.
A completed audit can contain failed calls. Inspect the rows for errors
and unexpected success without trust.

## What each probe establishes

- `library` requires a matching entry in `hug library TARGET --only --json`.
  `inspect` checks `hug inspect TARGET --json`. Discovery is their union.
  `inspect_types` also counts matching stub-only evidence from
  `hug inspect TARGET --types --json`. Signatures combine all three.
  `typed_input` looks for at least one parameter annotation other than
  `?` or bare `Any` in those signatures. It may be an optional parameter
  or a type alias. It does not establish correct conversion.
- `library_form` counts catalog entries with controls for every required
  field and no requirement for a custom interface. `form` requires a
  signature and a parameter list from plain inspect with controls for
  required inputs. `enabled` further requires no blocking reason. Neither
  projection establishes that submission works.
- The first `hug run TARGET ...` records unexpected success without trust.
  `trust_denial` means a rejection mentioned `--trust-library`. Other
  failures such as missing targets are recorded separately. A second
  invocation adds `--trust-library --json`. Strings are literal and other
  inputs use JSON. `cli` requires exit zero and a result with display text
  and a boolean truncation flag. Inspect the output for conversion errors.
  `result_match` compares the string form of the returned value, ignoring
  trailing whitespace, with the [reviewed expectations](expected.json).
  A different representation can be legitimate. For example, an image
  and a summary of its pixel values are different results.
  `needs_conversion` marks calls with at least one non-string input.
  `conversion_match` counts matching results in that subset. This is
  end-to-end evidence only. It cannot establish the exact internal
  Python argument types or distinguish conversion from output failures.
- `terminal` runs `hug tui TARGET` in a pseudo-terminal, enters the
  original arguments in order (one JSON array for a variadic field),
  checks for the target in the trust prompt
  and confirms the call. It counts a nonempty Result section. This tests
  the default signature only and does not check result equality. Look
  for navigation, launch and timeout failures separately.
- `generated` checks whether `hug adapt TARGET` emits Python containing a
  top-level function in the temporary directory or on stdout. The audit
  never runs generated code. `mcp_preview` checks selection only.
- Each row's `transports` contains four independent observations from the
  [transport worker](transports.py). `native_session` opens the Flutter
  explorer session directly in Python. `web_session` launches Hug's Flutter
  web host and POSTs to its loopback session endpoint with the session
  token and origin. Both open, describe and submit the selected default
  form with explicit trust. These measure session behavior only. They
  bypass CLI routing and do not test widgets, rendering or human input.
- `http` starts `hug serve`, verifies the single OpenAPI path and POSTs
  JSON to the listener. `mcp_call` starts `hug mcp` over stdio with the
  Python MCP SDK, checks the single advertised tool and reads its
  structured result. Both use `--expose-library --trust-library`. Each
  binds the original positions by the default form and packs variadic
  tails into one array. Only text fields receive JSON-encoded non-string
  values. The actual submitted inputs accompany each successful result.
  Unsupported selections remain in the denominator. No failed call is
  retried with a different argument or a wrapper.
- `success` requires an observed result. `result_match` applies the same
  text comparison as CLI. The separate `semantic_match` for CLI and
  transports excludes truncated replies and also accepts nested tuple
  projections as JSON arrays and the exact bytes representations of
  the reviewed IDNA ASCII and msgpack hex expectations. It does not
  parse opaque text, infer object properties or evaluate templates.
  A match describes the reviewed projection only. A missing result
  leaves both comparisons null. A worker timeout retains earlier
  replies and marks missing observations as failures.
- The comparison uses [reviewed Python wrappers](audit.py) with one
  argument per original input. Wrappers decode JSON collections and
  project outputs to stable text. Examples include materialized iterators,
  an image's mode, size and first pixel, and a rendered Jinja template.
  CLI and curses run the plain function. The terminal probe types into a
  pseudo-terminal, waits for completion and checks the displayed result.
  For the other checks the same function gets a named public example.
  `hug test file.py:probe --interfaces` exercises Python, the HTTP binder,
  the native Flutter session without a window, offline Chromium with
  intercepted requests, and MCP over SDK stdio. This does not test a live
  HTTP listener, Flutter web or native desktop rendering. Null means no
  result was observed, including when a fixture was rejected before use.

## Coverage

IDNA exercises annotated re-exports and bytes. Toolz supplies untyped
functions and variadic inputs. PyYAML, pandas and python-dateutil have
separately installed stub packages, including overloads for YAML output.
NumPy and msgpack exercise compiled operations. Pillow creates a tiny
in-memory image. Pandas, TOML and YAML cover structured data. More
Itertools covers lazy results. Babel uses explicit locales. Date and
time parsing uses fixed dates. The remaining cases include constructors,
a class method, unit conversion inputs, markup, URLs and version parsing.
No suggested distribution was substituted.

## Baseline on CPython 3.12.16

The [compressed JSON matrix](baseline.json.gz) records the previous Linux
core wheel from `42ee34ba` (SHA-256
`0a16f362e0dc462b53cbd6623ef73d3713ca2881554d2123598e79e21b8da65b`)
with the companion Flutter wheel (SHA-256
`4590138cfeafbc5b2feb00a2f4311ea90b1ff163737e2c7cb843e3d1b13c8435`).
Read it with `gzip -dc benchmarks/ecosystem/baseline.json.gz`.
This historical run predates the four transport checks and semantic
comparison. Absent metrics were unmeasured.

Of 54 targets, the focused library lookup found 24. Static signatures
were available for 26 across all probes, including stub-only information.
25 had some annotated input and 11 had a library projection with all
required controls. Plain inspect, direct CLI invocation, MCP preview,
terminal submission and wrapper generation all scored zero. The previous
CLI failed local lookup, so these failures provide no evidence of a trust
check.

Of the 54 calls, 22 required conversion of non-text inputs. All 54
plain wrappers passed CLI and terminal submission. Python, HTTP,
native, browser and MCP passed 52 each. For `rich.markup.escape` and
`pydantic.HttpUrl`, public example validation rejected the fixture before
running those five adapters. The original inputs remain in the denominator.

## Execute reviewed generated files separately

Use the trusted environment above. This additional benchmark runs local
Python with your account's permissions. It neither starts network adapters
nor edits generated source.

```sh
"$python" -IB -m unittest discover -s tests -p test_generated_ecosystem.py
"$python" -IB "$suite/generated.py" "$trial/generated.json"
```

[generated.py](generated.py) checks the same manifest digest as the audit.
For each case it calls `hug adapt TARGET` in an empty directory. A saved
file with the expected top-level function counts as generated. Only bytes
matching the reviewed SHA-256 for that target and flag set move into a
fresh directory for `hug run FILE:FUNCTION ...`. Even a docstring change
requires review. Inspect a newly saved file, its imports, defaults, argument
binding, effects and output before changing any digest. Pins cover source
only. Review installed dependencies separately.

Each row distinguishes three measurements.

- `default` keeps all 54 cases, including generation failures and drafts
  awaiting review. A null `cli` means no invocation. False means a failed
  invocation. True means exit zero.
- `selected` repeats generation for 19 deliberately chosen result conversions
  using `--bytes ascii`, `--field` or `--result text`. Other rows have null
  here. The choices reflect observed default limitations. This subset
  cannot predict success on arbitrary new functions.
- `manual` runs the audit's independent Python control for every case.
  Each row includes its source so the input conversions and additional
  result handling can be inspected. No manual code counts toward either
  generation score.

The report preserves inputs, adapt flags, local run arguments, stdout
(with one terminal newline removed) and bounded errors. Optional arguments
use named switches. The merge wrapper takes one JSON array of dictionaries.
The permutations input and Beautiful Soup parser name use JSON strings
where the generated functions call `json.loads`.

`match` compares stdout with the reviewed expectation, ignoring trailing
whitespace and accepting JSON collections via the audit's semantic
comparison and lowercase JSON booleans for the Boolean converter. Null
means no successful CLI output. Different date or byte encodings can fail
this test. Matching text cannot establish argument types, object behavior
or safe exposure. For example, a validator built with text "3" can print
like one built with integer 3. Use the other audit for interface coverage.

## Independent holdout

Commit `041e0e13` fixed 51 additional calls from 22 distributions and the
dependency lock. Use the same trusted environment and isolation as above.
Run `"$python" -IB benchmarks/ecosystem/holdout.py "$trial/holdout.json"`
with a fresh output path. The runner verifies both file digests and all
locked versions. Keep the first report when repeating after changes.

The Python control invokes each reviewed target and uses only the conversions
described in the manifest. CLI and transport scores require the complete
expected JSON value, preserving booleans, number types and whitespace.
A useful alternate rendering can therefore score zero. Read the raw results
before diagnosing a failure. Discovery, signature availability, typed input,
form eligibility, invocation, exact result and wrapper generation are separate.
Generation counts parseable drafts only. The PTY checks a displayed result.
Native and web sessions bypass rendering. HTTP and MCP are explicit local
grants as in the original audit. No result establishes a rendered GUI journey.

## Seven adapter regressions

Run `"$python" -IB benchmarks/ecosystem/seven.py "$trial/seven"` in the
same trusted installation. It creates a fresh report directory. Each case
uses an import-free plan, a successful call, a deliberate source regression
and a restoration. The verifier requires the original revision after
restoration and an explicit outcome from all seven adapters at every step.
The examples cover a local function, an explicit IDNA conversion, an
adjacent stub and a Pillow workflow with structured inputs and outputs.
The last example constructs and transforms the image inside ordinary Python.
Only JSON data crosses the adapter boundary. The terminal and Flutter checks
here use sessions. Browser evidence is the Flutter web loopback.

For the [postcard shop](../../examples/postcards/README.md), install
Hug with its app and MCP extras, Pillow and idna. Run the following from
the repository root with a new report directory.

```sh
"$python" -IB benchmarks/ecosystem/postcards.py "$trial/postcards"
"$python" -IB -m unittest discover -s tests -p test_postcards.py
```

The first command writes five independent JSON reports, leaving the
original audit and seven-adapter measurements alone. Each records the
selected plan, baseline, changed implementation, restoration and a separate
`--examples all` plan and execution. Check `verified` and the exit status.
A changed implementation must fail all seven checks, including an MCP
result mismatch. A transport failure with a diagnostic fails the drill.
The four scalar applications also pass all seven public-example checks.
The structured proof has no scalar assertions, so its separate example
selection must stop with exit 2 and no checks. The fixture itself must pass.

The installed tests repeat the drill, reject malformed lists before import
and run fresh `hug adapt` output for IDNA, a date instance method and a
JSON-to-sequence conversion. These HOPE 320 checks do not render clients.

## Terminal rendering

Run `"$python" -IB benchmarks/ecosystem/terminal_objects.py` for a real PTY
Pillow session. It accepts only the reviewed export syntax before checking
the pixels in a fresh Python process. Add a new output path as the sole
argument for separate standard-library keyboard journeys. Each opens one
reviewed callable, explicitly grants the initial and method calls, and
compares the visible second result. These supplemental cases leave the
existing standard-library benchmark unchanged.

## Explicit local composition

With a workspace-enabled wheel, run
`"$python" -IB benchmarks/ecosystem/composition.py "$trial/composition.json"`.
This separate control tries the original reviewed projections using approved
calls in a fresh local workspace per target. Only enabled top-level functions
and classes are selected. The sensitive case stays excluded. For example,
the Pillow projection reads mode and size and calls getpixel. The Jinja
projection calls render. Even converting a result to text requires a
separate approved operation. These results measure explicit composition,
and do not increase the direct, default or generated adaptation scores.

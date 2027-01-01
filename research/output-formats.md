# Typed output verification

The [guide](../docs/output-formats.md) describes the proposed contract.
The [HOPE patch](../docs/output-formats.patch) applies to the separate proposals
repository at 30f647b. No change to that repository or beta is required.

## Design evidence

The starting point is Stage 3 at 3087e5718. The first executable invoice checks
failed before implementation, including disclosure of an image source in typed
tool and terminal results. The regression uses a local path with a distinct
alternative label. Only the label may cross these interfaces.

Hug 2.7.3's JSON hook and Preconvert at 828a35998908 informed the design.
Preserve the multiple-type shorthand, neutral conversions and overrides for
specific serializers. Keep registrations atomic. Attach them to a defining
module, explicit group or handler so that importing another provider cannot
choose the output of an existing app. No Preconvert dependency or implicit
protocol probes. Project converter inputs and check outputs at the same
boundary as ordinary typed results. An explicitly trusted opaque provider
takes responsibility for the exact foreign value passed to it.

## Reproduction

Build the package wheels, install into an empty environment, change to a
temporary directory and run these checks with absolute paths. Repeat with
only the core and one interface installed, then with hug-dev installed.
The example scripts import each other, so keep them together.

```sh
python -IBm unittest discover -s "$root/packages/tests"
python -IB "$root/tests/corpus/run.py" --rounds 150
python -IB "$root/packages/tests/test_cli.py" Saved.test_it_starts_without_slow_modules
python "$root/examples/output_formats/invoice.py"
python "$root/examples/output_formats/shop.py"
```

The core-only and single-interface installations run the subset in
`packages/tests/test_formats.py`. For the complete host use one fresh
Python process per file in `tests/`, as in Stage 3. The MCP SDK can fail
when another test has already replaced standard streams in a shared process.

## Linux x86-64 observations

- CPython 3.12, split packages and full host, seed 0. The corpus completed
  10,800 and 14,400 calls respectively with no discrepancies.
- Ran the invoice CLI, HTTP clients and both MCP stdio servers. The tool
  returned structured total "19.90 USD" and human label "USD 19.90" without
  the margin. Both terminal forms accepted Tab and Enter and restored the PTY.
- Rendered the compiled Linux Flutter app under Xvfb and Flutter web in
  Chromium. Submitted Total in each client and saw "Desktop total 19.90 USD"
  and "Web total 19.90 USD" respectively. Fourteen Flutter form tests passed.
  Other desktop and mobile targets were not exercised.
- Rust workspace tests, formatting and Clippy passed. Extension boundary
  checks and the offline distribution check passed. Static discovery skips
  converter declarations without importing the application. Concrete output
  schemas are built for live contracts.
- A strict mypy example covering typed declarations, JSON shorthand and group scope
  passed. The separate SDK typing suite still reports a storage result inferred
  as Any and an unused ignore with mypy 2.5.0. The same two errors reproduce
  from the unchanged Stage 3 sources.

## Integration review and follow-up

An independent Astra review of 721ad0ea requested changes. The follow-up
at f2b1dad6 includes regression coverage for all five findings.

- A converter failure inside a collection union withholds the result. It
  cannot fall through to a broader branch that reveals additional fields.
- An image in HTTP JSON uses its alternative text, including nested and
  dynamically typed results. Nested ordinary text retains its JSON structure.
- A converter for a constrained scalar changes the published schema while
  the domain constraint still checks the original value. Both OpenAPI and
  MCP report the converter's declared output.
- Dynamic HTTP envelopes can choose a media type after invocation. Only then
  can the host reject a mismatch. Such a 406 does not imply no effect occurred.
- A known JSON-only result rejects incompatible requests before invocation.
  This includes an application's own root route. A browser offering a
  wildcard still receives JSON. A request accepting only HTML and XHTML
  receives 406. Bodyless responses do not negotiate a representation.

The native host reads only Accept when negotiation is the only reason for
request metadata. This preserves existing handling of unrelated repeated
headers. A shared planning cache keeps reused field annotations from being
evaluated repeatedly during live inspection.

Installed wheels measured 55,181 bytes for core, 23,573 for CLI, 21,669 for
HTTP, 13,447 for MCP and 41,793 for terminal. The Linux development host
measured 15,159,405 bytes. The 203 package cases ran with 10 expected skips
in split installs on CPython 3.11, 3.12 and 3.14, and 19 on the 3.12 full
host. All 852 Rust tests passed. The extension boundary scan covered the
239 extension, designer and Flutter sources. Its archive mode enforces
public APIs for third-party extensions and rejects the framework's own
private imports. Use the offline wheel checker for the framework itself.

All 469 top-level host test files ran in separate processes. The script
cancellation case exceeded its three-second deadline under six-way parallel
load. Its entire 14-test file passed on an isolated rerun. The optional
strict SDK typing check described above ran separately with mypy installed.

On the installed core plus CLI, median wall time across 31 fresh CPython
3.12 processes with bytecode writes disabled was 10.11 ms for an empty
process, 12.89 ms with import hug, 40.04 ms with Command access, 59.33 ms
with output_format access and 63.09 ms for loading and presenting the invoice.
These local timings include interpreter startup. The saved command import
regression test passed.

## Collection and negotiation re-review

The next independent review of ef0345484 found that bare pages bypassed
public item conversion and the full host skipped converters inside bare
collections. Both now use the dynamic plan. Sets whose item projection can
collapse distinct values retain both entries without promising uniqueness
in their JSON schema.

Standalone HTTP joins repeated Accept fields in wire order before selection
and ignores malformed quality on a bodyless response, as the native host
does. Full TestClient route and OpenAPI preparation share the public field
cache so one public annotation is evaluated once per plan. The expanded
formatter suite has 30 cases. The follow-up wheels measure 55,265 bytes
for core, 21,757 for HTTP and 15,159,424 for the Linux development host.

## MCP fallback and annotation re-review

Review of 83a6f1aac found that an unrelated label could replace the public
MCP fallback with a wider record. The two hosts now share the choice of
human projection. Tests cover an untyped record and a list, including an
assertion that the JSON converter runs once per call. Additional regressions
cover Python 3.12 collection aliases and TypedDict annotation reuse across
route and schema preparation. The 33 focused cases passed on the full host
and with three expected skips on the split host. The rebuilt core wheel was
55,705 bytes. Offline installation and distribution checks passed.

## Transparent return declarations

Review of 2a61bc9f found that HTTP lost a text representation through
Annotated and Python type aliases. Both hosts now select the top-level
offer through those wrappers while validating the original annotation.
The installed regression checks JSON, text and OpenAPI together, including
an alias of an Annotated type. All 34 focused cases passed on the full host
and three were skipped on the split host. Core measured 55,829 bytes.

## Dynamic MCP results

Review of 2c3ce5a0 identified a lost structured value when a label replaced
JSON text for unconstrained arrays. The installed regression now checks
bare lists, lists of Any, untyped scalars and an explicit text-only tool.
A second integration probe found duplicate JSON conversion through
Annotated[Any] and aliases of Any. The two adapters now use the unwrapped
type for fallback selection and the original annotation for projection.
The 35 focused cases passed on the full host with three expected skips
on the split installation. Core measured 55,927 bytes.

## Dynamic collection label selection

Review of 2bc10359 found that an unrelated label still triggered a second
JSON conversion inside list[Any]. An installed regression reproduced the
same issue through a tuple, a nested dictionary and a page. The label
check now follows the public projection plan without calling converters.
The 35 focused cases passed on both hosts with three split-host skips.
A separate list[Base] probe returned the declared label and excluded the
subclass field on both installations. Core measured 55,907 bytes.

## Dynamic HTTP declarations

Review of 9663fd91 found that HTTP still treated wrapped Any as a fixed
representation. The same dynamic check now drives the native host, standalone
route planning and MCP wrapping. The installed HTTP tests cover Annotated[Any],
an alias of Any, both wrappers together and an image result in an isolated
module without a JSON converter. Both hosts passed the 36 focused cases
with three expected split-host skips. Core measured 55,950 bytes.

## MCP collection contracts

Review of 114d6472 found that fallback schema rules could override explicit
dictionary and bare collection converters. The 37 focused cases now include
tools returning a dictionary, a list of dictionaries, a bare list, a tuple
and a set. Both hosts preserved converted strings, integer counts and an
explicit array of unconstrained items in the advertised schema and actual
structured reply. Three split-host cases were skipped. Core measured
56,010 bytes.

## Mapping, sequence and null contracts

The batch review of ca2912ef identified four MCP gaps. Both hosts now
project standard and backported TypedDict fields through the same converters,
accept only concrete lists and tuples for Sequence results, and keep explicit
human labels alongside a dynamic JSON null. Full MCP resolves annotations
within the same planning context for schema and projection. An isolated
core plus MCP install with typing_extensions passed the eight MCP probes.
The full host passed 41 focused cases with three expected skips on split.
Core measured 56,338 bytes. No new package dependency was added.

## Paired views and HTTP negotiation

The recheck of 5afaa6689 found missing inherited labels, bare Sequence
dispatch, wrapped text-only mappings, None conversion, bodyless HTTP
responses and missing Vary headers. Both hosts now resolve labels separately
and share converter results within a single MCP reply. The mapping tests
also cover backported ReadOnly when installed. Separate probes confirmed
both spellings of bare Sequence over HTTP, ordinary None converted to JSON
and an empty 204 with the same converter in scope.

The full host passed 47 focused cases. Four were skipped on split. Each
package run completed 225 cases including expected skips across split
3.11, 3.12 and 3.14 and full 3.12. The 150 full MCP cases, 852 Rust tests,
25,200 randomized corpus calls, both MCP stdio probes and offline wheel
checks passed. The core wheel measured 56,799 bytes.

The scoped recheck of 9c2e9608 exposed two adjacent MCP cases. Arrays
with dynamic items now retain their structured contract when only JSON
converters are present. The paired projection releases its cache on both
success and failure, including in copied contexts. A converter that saves
its execution context sees subsequent mutations on fresh presentation.
The updated wheels passed 49 focused cases on full and 45 on split with
four skips. All four package runs completed 227 cases including expected
skips. The full MCP and Rust suites, corpus, stdio and isolated wheel
checks passed again. Core measured 56,923 bytes.

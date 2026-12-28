# Review an application change before running it

Start in the application directory. Save a review **before** editing Python,
stubs, examples or presentation files. Keep the file local.

```sh
hug review . --json > before.json
# Edit the application.
hug review . --against before.json
hug review . --against before.json --json > after.json
```

Use the same target spelling on both sides. Choose `.` for the public
functions discovered by `hug list`, `parcel.py` for one module or
`parcel.py:quote` for a single function and its module context. Use a file
or project baseline to see a function disappear. Renames appear as removals
and additions. A removed function's location refers to the old file.
A single function also accepts a legacy `hug inspect TARGET --json` baseline
for the source comparison alone.

## Follow a change

Suppose `quote(weight: float)` gains a required keyword-only `rush: bool`.
Look for the new required input at the function's line. Check existing
callers, the proposed `--rush` argument and checkbox, and any HTTP or MCP
requests that omit the new field. Review [saved examples](save-example.md)
that no longer bind. A stale [form override](presentation.md) still leaves
the signature diff available. Inspect any pages using the function for
[stale focus and reset references](reconcile.md) before choosing a
[repair](repair.md). The command never applies a repair or runs an example.

Local version 2 reports include the current items, module context and,
with a baseline, `comparison.changes`. Read each change's evidence.

- **source** covers declarations. Hug compares captured source snapshots
  with `hug diff`, including supported validation, bindings and public
  result fields. It also checks stub signatures and origin, recognized
  examples, public stored fields from `inspect --data`, direct Hug decorator
  arguments including `provide` and `include`, page bodies and top-level
  `hug.site(...)` calls. A changed page body can be unrelated to layout.
- **projection** describes possible CLI, TUI, native and browser controls,
  request fields, form presentation and proposed layout. HTTP routes and
  MCP tools require separate registration or selection. Check the real
  schemas, keyboard order and rendered forms.
- **unknown** flags incomplete comparisons, including unresolved defaults
  or decorators. It can appear with identical files. Review current
  diagnostics too. No changes cannot establish runtime equivalence.

For an installed library, try `hug inspect math.sqrt --types`. Where
available, the shared explorer form supplies resolved types, alias origins,
choices and public structure sketches for inputs and results. Library and
stub-only selections have no local application baseline.

## Limits

The report contains public signatures, field metadata and diagnostics.
It fingerprints example cases, summaries, presentation and decorator
expressions for comparison. Fingerprints can reveal guesses about values.
Use fictional examples and protect the baseline like source. Compare with
the same Hug and Python versions on a stable checkout. Each function and
module is inspected separately.

Dynamic registration, indirect provider edits, imported helpers, database
contents and deployed permissions can change without a visible difference.
Review partial storage declarations against existing records. Check actual
response fields and exercise both allowed and denied requests in a trusted
test environment. Static review cannot establish authorization correctness.

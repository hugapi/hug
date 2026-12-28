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

For an [MCP collection](mcp.md), inspect the line for `__all__`. Newly
discovered functions can be existing definitions added to the export list.
Confirm the selected tools before restarting. Check HTTP registration lines
for changed route options, providers and response fields. For storage edits,
locate the field in the record class and plan how to read older rows.
Locations for removed fields refer to the baseline.

## Check saved examples and form settings

In `examples/data_explorer`, compare
`hug review explorer.py` before and after a change. The report separates
three places an edit can affect a user.

- In `explorer.report.examples.json`, a changed expected result affects the
  scalar example. Changing a stable ID can also break references from
  [interface fixtures](fixtures.md). Check the indicated companion case in
  `hug inspect explorer.py:report --examples`. The catalog can omit invalid
  cases. Decorators and doctests use their Python lines instead.
- In `explorer.selection.hug.json`, check the first changed case and the
  adapters it lists. Run `hug test explorer.py:selection --interfaces --plan`
  for a full static plan. Review fingerprints regular interface fixtures up
  to 1 MiB. An unreadable fixture leaves an unknown. Use
  the plan to check adapter bindings.
- In `explorer.hug.toml`, check the indicated function table and setting,
  such as `result_label` or `fields.minimum.label`. Verify the result and
  keyboard order in the rendered form.

In JSON, a companion finding has a `path` and no Python line. The
`target` still names the affected function.

## Trace a saved workflow

Review an [exported script](objects.md) by filename. A script with no public
definitions can be absent from project discovery.

```sh
hug review prices.py --json > original.json
# Edit the calculation or the result conversion.
hug review prices.py --against original.json
```

For example, edit the rounding step in this script.

```python
from decimal import Decimal
price = Decimal("12.56")
rounded = price.quantize(Decimal("1"))
print(rounded)
```

Changing the rounding precision on line 3 flags the use of `rounded` on
line 4. Read `dependent` as a prompt to check the later operation. The
JSON `operations.steps` array records source lines and zero-based
`depends_on` indices into that same array. Removing a direct
`raise SystemExit(...)` can let later calls run. Inspect their effects
before replay. Review itself never replays the script.

For a saved function, inspect its return line too. A return shown as
`list with 2 items` describes the outer Python expression. Check the
order and contents against your consumers and saved expectations. Changes
to the recorded Python version, distribution notes or adapter signature
in a generated header describe edits to comments. Check the current
installation separately.

Use a project comparison to find potential callers of an edited function.
Hug follows simple names and dotted calls, including direct import aliases,
among the reviewed definitions. It also follows references to same-file
helpers and simple assignments, including helpers outside `__all__`.
For example, changing the `examples/image_workshop`
export from exclusive creation to overwrite affects both `compare` and
`open_png`. A `helper` finding points to the edited statement or definition.
Each `dependency` points to a possible use in a public function. Check both
entry points, including denial and failure paths.

The analysis groups compound statements
and follows assignments in source order. Branches, shadowing, mutation,
dynamic dispatch and relative imports can cause misses or false matches.

## Check an adapted method

Save separate baselines for the library selection and the [Python
wrapper](adapt.md). For example, before updating a dependency, run
`hug review textwrap.TextWrapper.wrap --json > method.json`. Afterward,
run `hug review textwrap.TextWrapper.wrap --against method.json`.
Check the declaration source alongside its line. A typeshed line belongs
to the stub. A missing selection can mean the environment changed.
A stub-only comparison can flag changed defaults, decorators and async
binding even when the displayed arguments are identical. Check the
selected declaration before regenerating wrappers.
Review the constructor separately with `hug review textwrap.TextWrapper`.
For a wrapper, compare its file to check initialization, method arguments
and result conversions. Review does not resolve the wrapper's imports
against installed versions.

## Limits

The report contains public signatures, field metadata, call names and diagnostics.
It fingerprints example cases, interface fixtures, local definitions,
recorded environment notes, stub bindings, summaries, presentation and
decorator expressions for comparison. Fingerprints can reveal guesses about values.
Use fictional examples and protect the baseline like source. Compare with
the same Hug and Python versions on a stable checkout. Each function and
module is inspected separately. Save a fresh baseline after upgrading Hug.
Older reports lack evidence for some of these checks.

Dynamic registration, indirect provider edits, imported helpers, database
contents and deployed permissions can change without a visible difference.
Review partial storage declarations against existing records. Check actual
response fields and exercise both allowed and denied requests in a trusted
test environment. Static review cannot establish authorization correctness.

# Can we falsify a guarantee the author already wrote?

An optional development experiment for the installed Hug 3 toolkit.
No release gate, runtime changes, new dependencies or changes to ordinary
`hug test`. This directory can be removed independently.

The [coupon](discount.py) has a passing 100-cent example. An AI can write
a matching test or copy the same bug into a reference calculation. Instead,
we search for a contradiction of the author's independent rule
`0 <= result <= cents`. The rule cannot tell us the exact correct price.

## Try it

Use the matching installed development wheels in a disposable environment.
From a disposable copy of this directory run the first command to see
the unguarded calculation through Python, the installed CLI and the
in-memory HTTP router. All three give **−9** at one cent. The comparison
uses the observed public Python value only to measure agreement.

```sh
python -I test_probe.py Probe.test_agreement_alone
probe_price() {
    python -I probe.py discount.py:price --seed 2 --budget 12 --effects pure "$@"
}
probe_price --adapters python,cli,http --plan
```

Review the code, public examples, interpreter, selected adapters, budget
and effects. Copy the plan's revision into the following command only
after approval. Plans inspect the source without importing the app.
Changing inputs or options requires another plan.

```sh
probe_price --adapters python,cli,http --review REVISION
```

On CPython 3.12 the boundary trials at 0 and 100 passed all three checks.
Seed 2 reached 7. The existing `@hug.ensure(affordable)` failed. Shrinking
reached **1**, and replay reproduced it. Nine handler entries in total.
Python stops each failing trial before the other adapters. The protected
result stays withheld. The JSON report includes the rule, phase, first
and smallest failures found, adapter attempts, calls and replay evidence.
The disposable Python child observes the selected predicate once per
check. A nested guarantee failure or an input error after handler entry
leaves that check incomplete. Replay
must match both the failure category and the adapter that failed.

To try the reported `replay_values` alone, plan again and replace
`--plan` with `--review REVISION` after reading each new plan.

```sh
probe_price --adapters python,cli,http --values '{"cents":[1]}' --plan
probe_price --adapters cli,http --reject --plan
```

The second plan probes just outside each input bound. Both adapters
must report the right field and `outside_bounds` before handler entry.
Four attempts, zero calls. Direct Python would bypass adapter validation.

Now replace the body of `discounted` with `return max(0, cents - 10)`.
Review and rerun both the one-cent case and original search. Expect one
and four passing trials respectively. Run `python -I test_probe.py -v`
on the **original** files to exercise the full sequence in disposable
copies. No regression is written. Only the author can decide whether
to add an exact expected price to a reviewed example.

## Limits and interpretation

* Accept one synchronous multiline function with one public named
  `@hug.ensure` and optional public `@hug.example` returns. No applicable
  guarantee means no search. Use named int or bool parameters and an int
  or bool result. No adjacent stub, credentials, private values or records.
  Review synthetic inputs for disclosure. Names alone cannot classify data.
* Integer search starts at −100 through 100, respecting declared bounds
  and extending one-sided ranges. Try both corners, complete public return
  inputs and seeded samples. Optional JSON lists narrow individual domains
  and set shrink preference. Keep the environment fixed for seed replay.
  A finite search and greedy shrinking establish neither proof nor global
  minimality. This borrows annotation inference and individual overrides
  from [hypothesis-auto](https://github.com/timothycrosley/hypothesis-auto).
  A small explicit loop keeps budgeting visible without a test dependency.
* Python uses `hug.prepare` to check the declared guarantee. A successful
  result supplies a transient comparison value to the existing fixtures.
  Choose Python first and optionally CLI, HTTP, TUI, Flutter, Flutter web
  or MCP using the [suite names](../../docs/fixtures.md). No live app.
  The JSON separates rule failure, input rejection, transport mismatch
  and no counterexample within budget. Exit 0 for plan or completed sample,
  1 for findings or only rejected valid trials, 2 for denial or incomplete
  execution. Check per-adapter attempts for skipped work.
* Use trusted standalone code only, including imports and predicates.
  Isolation is not a sandbox. Never run external effects or depend on
  network, absolute paths, mutable dependencies or ambient authority.
  `--effects local --reset empty-dir` supports state confined to a fresh
  process and temporary working directory per adapter. No custom reset
  or multi-step journeys. The revision covers local source, examples,
  probe code and options. It cannot freeze installed packages.
* Each trial reserves room for every selected adapter. Each adapter
  attempted costs one unit, including shrinking and replay. A one-use
  file marker inserted at entry in each staged copy counts handler bodies
  reached. Use nonrecursive functions. Failure during isolation stops the
  search and retains earlier evidence. Only repeat a test after review.

This is useful for finding a concrete contradiction even when examples
and transports agree. The scope and process cost make it a research tool.
[HOPE 320](https://github.com/hugapi/HOPE/blob/30f647b/all/HOPE-320--Cross-Interface-Testing.md),
[327](https://github.com/hugapi/HOPE/blob/30f647b/all/HOPE-327--First-Class-Examples.md)
and [332](https://github.com/hugapi/HOPE/blob/30f647b/all/HOPE-332--First-Class-Invariants.md)
already describe the relevant boundaries.

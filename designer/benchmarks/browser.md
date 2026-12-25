# Time editing in Chromium

Run the [driver](browser.py) from the repository root in the environment
with [both installed wheels](../docs/runtime.md), Python 3.11 or newer,
Playwright and its matching Chromium headless shell. Install those before
disconnecting from the network. The workload uses only loopback.

```sh
python -m pip install playwright==1.66.1
python -m playwright install chromium --only-shell
python -IB designer/benchmarks/browser.py > browser-smoke.json
```

The default smoke check runs one trial each for 2, 100 and 1,000 fields.
Use `--fields 2 100` to select sizes. On a reserved runner, collect a full
batch with the following command.

```sh
python -IB designer/benchmarks/browser.py --samples 100 > browser.json
```

The driver starts one headless Chromium process per batch. Every trial
creates a fresh project, starts `hug design calculate_shipping --no-open`,
edits the form and saves once. It then stops the editor and reopens the
same files in another fresh process. Both launches use new browser contexts
and empty tabs at 1440 × 940. Multi-sample batches run one unreported
warm-up per size and reverse the order of sizes each round.

The [shipping fixture](../tests/test_runtime.py) has a number, a checkbox,
a private input and markers for accidental import and invocation. The
larger cases insert public text inputs between the first and last fields
in the same signature. This stresses a wide form. See the [startup
benchmark](startup.md) for many source files.

## What the clock includes

Each interval uses Python's external monotonic clock. Browser startup,
context creation, fixture creation and shutdown are outside the intervals.
Launch includes command dispatch, loopback navigation, asset loading,
JavaScript execution and layout. Every action includes Playwright
dispatch and waiting for observable state, including scroll and click
readiness. The driver checks the DOM on animation frames. These numbers
cannot isolate application CPU time or establish when pixels reached a
display.

| Key | Start to verified result |
| --- | --- |
| `launch` | Before spawning the command through an editable Weight property, matching selection in Layers and matching label visible inside the preview frame |
| `first_tab` | Press Tab through focus landing on the skip link |
| `select_last`, `select_first` | Click the endpoint in Layers through matching inspector, selection and visible preview label |
| `drag`, `undo_drag` | Drag Weight below the next field, then undo with Ctrl+Z, each through the expected order in the preview |
| `edit_preview` | Fill the label with `Weight (kg)` through the changed preview, including the editor's debounce |
| `undo`, `redo` | Press Ctrl+Z or Ctrl+Shift+Z through the expected inspector and preview label |
| `review` | Press Ctrl+S through a visible review dialog containing the exact label assignment |
| `save` | Click Save changes through a closed dialog and Saved status |
| `reopen` | Same boundaries as launch, requiring the persisted label |

After launch, drag, save and reopen, the driver checks every public input
in order and rejects a form or enabled submit button in the preview. The
review must leave disk untouched. After each process exits, the Python
file must match byte for byte and the only new file must parse as exactly
one label override. An unexpected request outside the local editor,
uncaught browser error or incorrect state fails the batch.

## Regression checks

Run the single-sample command on each wheel pair. Besides the behavior
checks, a complete trial must make two history lookups (one per launch),
two project requests, two opens, five
draft previews, one review and one save. This catches extra round trips,
even on a noisy machine. Periodic disk status checks depend on elapsed
time and are excluded. If an optimization changes expected work, verify
the changed request sequence before revising these counts.

Use [HOPE 315](https://github.com/hugapi/HOPE/blob/12a90f755eeb979f22dc08f6e6345125364540d2/all/HOPE-315--Performance.md)
for controlled comparisons. Keep identical harness, browser, viewport,
machine, CPU allocation and filesystem. Alternate baseline and candidate
for at least five batches each. Record build revisions, release wheel
hashes, compiler, hardware, quotas and every raw report. Compare each
size and operation separately. Estimate noise by repeating the baseline
under the same conditions. Investigate repeatable increases over 5%
that exceed this variation. Profile the affected operation before
changing the implementation.

Reports include installed executable and driver hashes, versions, load
and affinity where available, raw nanoseconds and nearest-rank
percentiles in milliseconds. Fewer than 100 samples per size marks the
run as a smoke check and reports only p50. A single smoke run establishes
neither a latency budget nor a relative performance claim.

## Smoke verification on 25 December 2026

One run on shared Fedora x86-64 with Python 3.12.16, Playwright 1.66.1
and Chromium 161.0.8219.4 passed all three sizes and all twelve intervals.
Hug 3.0.0a2 and hug-designer 0.1.0a1 were installed. Their executable
SHA-256 digests were `09d7557870e39649d40104c604fb39b36d712d0a909a2f4715669c4997091dcf`
and `9aaa5ce092df42669ab183434752ea165f84f6f37d4005a6972db5a8cb07b1ab`.

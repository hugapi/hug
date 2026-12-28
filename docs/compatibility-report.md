# Explore compatibility offline

For the [product compatibility report](product-compatibility.md), compare
frozen and holdout calls, wrappers, local object sessions and rendered journeys.

Use the package audit in `benchmarks/ecosystem/README.md` to capture
measurements separately. The report reads saved JSON with the Python
standard library. It never imports Hug, opens a server or runs targets.

From the repository root, point each option at a saved receipt. Repeat
options in comparison order. Use distinct build labels that identify the
environment you actually measured. The output directory must exist.

```sh
suite=benchmarks/ecosystem
gzip -dc "$suite/baseline.json.gz" > "$trial/baseline.json"
python -IB "$suite/report.py" --manifest "$suite/targets.json" \
  --matrix Baseline "$trial/baseline.json" --matrix Candidate "$trial/matrix.json" \
  --stdlib Baseline "$trial/stdlib-before.json" --stdlib Candidate "$trial/stdlib.json" \
  --rendered Baseline "$trial/windows-before.json" --rendered Scratch "$trial/windows.json" \
  "$trial/report.html"
```

Open the file directly. Type several words to require all of them in a
record, including its collapsed details. Select an evidence group and
use **First match**, then Enter to expand. **Clear** restores all rows.
Tables always show the full denominators. With scripting disabled, use
the section links and expand records manually.

## Add rendered package widgets

Optionally insert `--widgets Candidate "$trial/candidate"` before the
output path. Repeat with distinct labels for additional builds. Omit the
option for older runs. Each directory must contain both `external-native/`
and `external-web/` from the repository driver `flutter/check_external_matrix.py`.
Each host needs `build.json` and one `TARGET.json` per frozen call, including
refusals and errors. The reader checks host, manifest digest, filenames,
package, target and arguments. Both clients must report the same Hug
binary digest, Python version, projection digest and per-call expectations.

Select **Rendered package widgets** to search actual direct journeys by
target, host, status or outcome such as `incomplete preview yes`. A trust
prompt records a nonempty driver warning. Cancel checks that edits
survived dismissal without a visible reply. Confirmation records the
subsequent **Import and run** action. These observations alone cannot
prove that no code ran. A failed journey can still have reached a prompt.

Result views, exact matches and semantic matches each use all frozen
calls. Incomplete previews use only result views marked `truncated` in
the numerator and all result views in the denominator. A missing score
on a non-result stays unscored. The driver compares displayed values
against the reviewed projections. Session probes, reviewed wrappers and
standard-library journeys retain their own tables and denominators.

Widget records include outcome flags and receipt hashes. Raw warnings,
origins, screenshots, displays and diagnostics stay in the trial directory.
The report does not read or verify screenshots.

## What the file establishes

- Each matrix needs the exact manifest digest and one row per package
  target. Optional `--before PATH` reads the early target-keyed probe and
  retains only inspect and run exit codes. Optional repeated
  `--transport LABEL PATH` reads standalone transport sweeps with
  per-channel counts, manifest digest and target rows. Keep them separate
  from direct calls on other wheels. Check package versions in provenance.
- Direct result display, exact comparison, semantic comparison and PTY
  submission measure different outcomes. The reviewed wrappers may
  transform inputs and outputs. A generated wrapper has only been checked
  for Python structure. A session probe gives no evidence of visible UI.
- Standard-library inventory receipts contain module rows, source and
  stub totals, eligibility, definitions and reviewed execution examples.
  Located modules may fail to import. A typed signature can still need
  controls. A browse-only decision can be intentional. Execution series
  must agree on names, inputs and expectations in order.
- Rendered summaries need a shared `frozen_sha256` and native and web
  `rows` with module, symbol and status. Rows must agree in order across
  clients and runs. Inspect corrected expectations separately. Passing
  modules count distinct module names with at least one successful case.
  Rendered journeys and Python examples have different denominators.

Receipt hashes identify input bytes. They cannot establish build identity
or authenticate the measurements. The report uses supplied aggregate audit
counts and does not independently rescore outputs. Keep original receipts
for diagnosis. Use reviewed, non-sensitive fixtures only. The HTML escapes
receipt text and limits scripts and styles to the embedded code by hash,
but includes arguments, diagnostics and environment metadata. Treat it
as local evidence and review it before sharing.

## Compare executable drafts

Add `--generated Candidate "$trial/candidate/generated.json"` for a
receipt produced by `benchmarks/ecosystem/generated.py`. The generated
applications table counts matching CLI outputs for default drafts,
separately reviewed flags and independent hand-written controls.
The combined column counts a target once even when both drafts worked.
No hit is credited merely because a file compiled. Recheck the generated
source after a package or generator change before updating review hashes.

Recent matrix receipts also record whether `hug library TARGET --forms
--json` and `hug inspect TARGET --json` give the same public declaration,
including the reviewed file origin, signature alternatives and controls.
The library column tracks the same `--only` command across releases.
Older wheels used the file catalog for this lookup.

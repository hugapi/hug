# Explore compatibility offline

Use [the package audit](../benchmarks/ecosystem/README.md) to capture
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

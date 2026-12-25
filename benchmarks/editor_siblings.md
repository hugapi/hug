# How quickly does a rename reach every open form?

One open `actions.py` declares a writer. Each open board imports that
writer under an alias and names its `text` parameter twice, once to clear
the field after a successful write and once to return focus to it. This
[trial](editor_siblings.py) measures the opt-in sibling lookup in the
[experimental editor server](../docs/editor.md).

## Reproduce

Use a release build. The driver requires only the Python standard library.
Run from the checkout root on Linux. Choose two available CPUs for the
driver and the server it launches, or omit `taskset` and record the
different affinity.

```sh
cargo build --locked --release -p hug-cli --features experimental-lsp
export HUG_BIN="$PWD/target/release/hug"
HUG_TEST_LSP=1 python -IB -m unittest discover -s tests -p 'test_editor*benchmark.py'
taskset -c 2-3 python -IB benchmarks/editor_siblings.py --hug "$HUG_BIN" > siblings.json
```

For a smoke test, add `--warmup 1 --rounds 2`. Each workspace size
gets a fresh server and temporary root. The driver opens the writer
first, then 1, 8 or 32 boards with distinct routes and document versions.
Only the writer changes after initialization. Each cycle contains three
full replacements.

1. Rename `text` to `message`. Every board must report two
   `HUG-FORM-001` errors. Definition must return no stale link.
2. Replace the writer with an unfinished declaration. Expect one
   `HUG-SOURCE-001` there and two unresolved `HUG-FORM-002` findings per
   board. No board should retain a definition.
3. Restore the original signature. All diagnostics clear and each
   definition must reach the correct parameter in the open writer.
   This measures recovery by reverting the declaration. It excludes
   changing all the callers to adopt the new name.

Closing the writer must invalidate every board again. A valid saved
writer remains on disk with the declaration on a different line. This
catches fallback to that file. The driver also rejects duplicate or
missing publications, stale document versions, leaked synthetic private
defaults, unexpected project changes and a change to the executable or
driver files during the run.

## Interpret the timings

`diagnostics_ns` starts before sending the change. It ends after the
driver has read, decoded and checked the writer's publication and all
dependent replies. `definitions_ns` measures the next batch of sequential
definition lookups, one per board, including the checks of the replies.
Both include client work, pipe transport and scheduling. Each represents
the whole workspace at that size. The measurements exclude startup,
opening files, editor rendering, typing delays and disk indexing.

By default, each phase has 100 observations after eight warmup cycles.
The report includes raw samples, nearest-rank percentiles, affinity,
initial host load and SHA-256 digests. The five `worker_kib` snapshots
use the server's Linux procfs `VmRSS` and `VmHWM` observations where
available. They exclude the Python client. Closing buffers need not
return allocator pages to the OS immediately. The samples cannot
establish a leak or a long-term memory bound.

All boards are small and depend directly on the same action. The trial
uses fixed workspace and phase order, no concurrent edits, and no
unrelated modules. It cannot predict latency on larger or more diverse
projects. The [single-buffer trial](editor.md) uses different inputs and
includes more queries, so its timings are not directly comparable.

## Local trial

On 2026-12-25 at 18:21 UTC the default trial ran on Linux x86-64 with
CPython 3.12.16 and an optimized Hug executable. The shared Ryzen AI
Max+ 395 host had 32 logical CPUs and a one-minute load average of
9.79 at the start. Both processes were pinned to CPUs 2 and 3. The
executable SHA-256 was
`d8cef22e15f7dd02b50644ff2f65aa0603c37cb95311c9adb0c2ac7f169e4e01`.

The [raw report](results/linux-editor-siblings.json.gz) includes all
900 measured changes and the digests of both driver files.
The table shows median / p95 wall time in milliseconds for one change
through **all** diagnostics. The final column measures the additional
batch of definition requests after restoring the signature.

| Forms | Renamed | Broken | Restored | Restored definitions |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0.039 / 0.049 | 0.033 / 0.043 | 0.024 / 0.034 | 0.010 / 0.014 |
| 8 | 0.306 / 0.377 | 0.212 / 0.254 | 0.133 / 0.160 | 0.110 / 0.129 |
| 32 | 1.159 / 1.254 | 0.809 / 0.874 | 0.526 / 0.577 | 0.441 / 0.478 |

All 900 measured changes passed the semantic checks. With 32 forms,
a rename produced 64 findings across the boards. Restoring the
signature cleared all of them. The 32-form server reported 5,016 KiB
resident after initialization, 6,600 after opening the documents and
7,272 after warmup. The samples after measurement and immediately after
closing were both 7,272 KiB. The one- and eight-form servers ended at
6,876 and 6,856 KiB respectively. The small difference between these
last two samples illustrates why a single run cannot estimate memory
per open document.

# Unsaved board edits

How soon can a developer see and fix a stale form after renaming an
input? The [editor protocol](../docs/editor.md) has grown since the
original shipping timing. This driver compares the two native diagnostic
paths on identical dirty Python buffers. It also checks the suggestions
and links an editor needs for the next change.

## Run locally

Use a release build with the optional language server and a Python 3.12
driver. The driver needs only the standard library. If your Cargo target
directory differs, adjust the executable path.

```sh
cargo build --release --locked -p hug-cli --features experimental-lsp
export HUG_BIN="$PWD/target/release/hug"
HUG_TEST_LSP=1 python -I -m unittest discover -s tests -p test_editor_benchmark.py
python -I benchmarks/editor.py --hug "$HUG_BIN" > editor-results.json
```

For a quick smoke test, add `--documents 2 --helpers 5 --warmup 1 --rounds 3`.
The Ubuntu native job runs this small case through `test_editor_benchmark.py`
with the debug CLI built with `experimental-lsp`. It checks the responses
and sample counts. Use a release build for timing comparisons.

The default run opens eight independent boards. Each has 100 typed helper
functions plus a writer and a page factory. Change `--helpers` to vary
the size of the edited module and `--documents` to vary retained state.
Use the same settings, machine and build profile when comparing changes.

## What each round verifies

The driver edits one buffer at a time in rotation, alternating the message
parameter name each time it returns to a board. Each round sends three
full buffer replacements to both tools.

1. **Stale**. The Python parameter changes while clear and focus still name
   the old field. Both tools must flag both references. Completion must
   offer the new name at the correct UTF-16 position following an emoji.
   The stale name must have no definition.
2. **Broken**. An incomplete declaration must trigger a syntax diagnostic.
   Both hover and definition must clear their previous answers.
3. **Ready**. The repaired board has no findings. Definition must reach the
   declaration in this document. Hover must show the current name on both
   syntactically valid revisions.

The saved files deliberately contain different source. Both saved and
unsaved code would create a marker file before importing an unavailable
dependency. Child processes run with an empty search path and a missing
Python interpreter. The driver rejects changed project contents, leaked
synthetic private defaults, unexpected diagnostics, incorrect document
versions or stale navigation. These checks cover the fixture and cannot
prove safety for arbitrary user code.

## Reading the JSON

After eight warmup rounds, 100 measured rounds give 100 observations per
phase. The output contains each paired sample and nearest-rank p50, p95
and p99 times in nanoseconds. The order of the two diagnostic paths
alternates. Each timer includes submitting the buffer, decoding the reply
and checking the expected diagnostic codes.

- `cli_ns` includes starting and waiting for a fresh
  `hug check --stdin --json` process.
- `lsp_ns` measures one `didChange` through versioned diagnostics on an
  initialized server. Startup and opening documents are outside the timer.
- `links_ns` measures the additional sequential definition and hover checks
  on that server. The stale phase also includes a completion request.

On Linux, `worker_kib` samples the server's resident memory and high-water
mark from procfs before opening documents, after opening, after warmup,
after all edits and after closing. A missing procfs yields null. These
samples exclude the driver and the fresh CLI processes. Allocators can
retain memory after documents close. A single run cannot establish a leak.

Record machine load and CPU details with the binary, driver and edit
digests. This is a serial, single-document analysis workload with multiple
buffers open. It excludes browser rendering, cross-file edits, filesystem
watching and saving. It cannot establish interactive latency inside a
particular editor or the time people need to understand a correction.

## Local reference run

On 2026-12-25 at 10:11 UTC one optimized build processed all 300 paired
edits on a shared Linux x86-64 machine with a Ryzen AI Max+ 395, CPUs
8–15, one-minute load average 6.68 and CPython 3.12.16. The default
settings produced buffers of 7,377 to 7,402 bytes. The table gives
median and p95 wall times in milliseconds.

| Phase | Fresh CLI | Existing server | Additional link checks |
| --- | ---: | ---: | ---: |
| Stale | 0.883 / 1.032 | 0.380 / 0.496 | 0.069 / 0.112 |
| Broken | 0.783 / 1.301 | 0.176 / 0.232 | 0.036 / 0.069 |
| Ready | 0.844 / 1.255 | 0.339 / 0.447 | 0.050 / 0.101 |

The server's resident set in KiB went from 4,628 at initialization to
6,636 after opening, 6,860 after warmup and 7,040 after the edits. It
still measured 7,040 immediately after close. These numbers describe
one short local run. Recheck them under your own workload.

| Input | SHA-256 |
| --- | --- |
| Hug executable | `3bcf6e80444fb48cc7f3b21f763a9ef2553fed7faabfc05a446bd07f41266ad2` |
| Python driver | `c3be1edce742179175d6f0b1c4b1a4e5a08d4515ed36a27f9c7622d0ed0d3429` |
| Concatenated edits including warmup | `9f87d084665415331cf470062cd962b469168aef06b49a75f8b066e06974e070` |

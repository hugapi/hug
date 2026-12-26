# Fresh library catalog launches on Linux

The [library benchmark](../benchmarks/library.py) measures the installed
`hug library TARGET --json` command used by Python applications. The scope
ends when the CLI exits and the parent has read both pipes. This excludes
application-side JSON decoding, interface rendering, human review, trusted
imports and calls.

## Reproduce

Use a Linux CPython installation with a file-backed `math` extension, no
matching stub and a normal uncompressed standard library. Use an empty
virtual environment. Choose a quiet available CPU and record its SMT sibling.
The original run used logical CPU 6, sibling 22. Supply the path of one exact
wheel as `WHEEL`.

```sh
python3.12 -m venv .bench-library
py=.bench-library/bin/python
"$py" -m pip install --no-index --no-deps "$WHEEL"
taskset -c 6 "$py" -IB benchmarks/library.py --wheel "$WHEEL" --samples 3 > smoke.json
for n in 1 2 3 4 5
do
    taskset -c 6 "$py" -IB benchmarks/library.py --wheel "$WHEEL" --samples 100 > "library-$n.json"
done
```

Each report includes raw nanoseconds, byte counts, reviews, contributing
files, host observations and artifact digests. The driver checks that the
installed executable matches the one in the wheel. An untimed launch per
case warms filesystem caches and supplies the reference output. Every timed
launch uses a fresh process. The driver shuffles cases each round with seed
328. The child receives only the selected interpreter path in `HUG_PYTHON`.

The generated projects export aliases of functions in one or 16 nested
modules. The package initializer would create a marker if imported. The
driver checks for that marker after every launch, verifies origins and
suggestions, and requires byte-identical output for each case throughout
one run. Review IDs are specific to a project location and revision, so
the comparison restarts for each temporary tree.

## Host and artifacts

This was a shared Linux development machine with an AMD Ryzen AI Max+ 395,
CPython 3.12.16, kernel 7.3.8-300.fc45.x86_64 and tmpfs fixtures. Affinity
restricted the driver and children. It did not reserve a physical core,
control neighboring builds, fix CPU frequency or drop system caches.
No CPU quota was visible at the usual cgroup v2 location.

| Artifact | SHA-256 |
| --- | --- |
| desktop88 protocol 28 wheel | `cb2ce671cfecb04b83bbc7b3bbc565bb31826822b188c7218f52270f01582c53` |
| Installed CLI | `807c3ea7cdc5065cc0350761a11ff7900efa4e2361e65b319f04fbad9a41d43a` |
| Synthetic tree | `9a2e1e958f49f85f7a96bee4baec3d129e5c3152bf266ffd302ecad88658f5c8` |

## Results

All 10,500 measured launches completed with unchanged output and no import
marker. One-minute system load at run boundaries ranged from 4.91 to 6.13.
Each cell reports the median of five run-level statistics. Each run has 100
observations per case. P50 is the median and p95 uses nearest rank. The
range covers the five run-level p95 values.

| Target | Functions | Review hints | Bytes | p50 ms | p95 ms | p95 range ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `--version` control | — | — | 18 | 1.530 | 1.610 | 1.592–1.901 |
| `calendar` | 6 | 6 | 3,748 | 2.302 | 2.542 | 2.446–2.882 |
| `calendar.isleap` | 6 | 6 | 3,759 | 2.899 | 3.234 | 3.040–3.441 |
| `colorsys` | 6 | 6 | 7,275 | 1.865 | 2.050 | 1.976–2.363 |
| `colorsys.rgb_to_hsv` | 6 | 6 | 7,294 | 2.030 | 2.212 | 2.077–2.752 |
| `math.sqrt` | 1 | 1 | 467 | 1.692 | 1.879 | 1.758–2.521 |
| `lib0001a` | 1 | 1 | 1,113 | 1.723 | 1.877 | 1.818–2.674 |
| `lib0128a` | 128 | 128 | 63,220 | 2.665 | 3.123 | 2.954–4.656 |
| `lib0129a` | 129 | 0 | 60,097 | 2.343 | 2.638 | 2.431–4.642 |
| `lib0128b` | 128 | 128 | 65,139 | 3.487 | 3.848 | 3.701–4.790 |
| `lib0129b` | 129 | 0 | 62,016 | 2.625 | 3.172 | 3.017–4.089 |
| `lib1024b` | 1,024 | 0 | 474,628 | 8.901 | 10.126 | 9.415–11.819 |
| `lib1024b.quote0000` | 1,024 | 1 | 474,673 | 9.584 | 11.048 | 10.247–14.549 |
| `lib1024b.nested` | 0 | 0 | 1,425 | 1.736 | 1.888 | 1.815–2.222 |
| `lib1024b.nested.m00` | 64 | 64 | 31,709 | 2.189 | 2.407 | 2.356–4.131 |

`math.sqrt` represents an explicitly named, unverified compiled member with
no known fields. The worker would need a separate trust decision. The
`calendar` and `colorsys` checks verify integer and floating-point
suggestions respectively. Opening the nested package listed only its 16
immediate children, while the top-level package explicitly re-exported
all 1,024 functions.

## Estimate review work

The [JSON description](../crates/hug-cli/src/library.rs) attaches a review
hint to every callable through 128 entries. Above 128, only an explicitly
selected function receives one. The default text command skips this work.
For each run, estimate the threshold effect by subtracting the text
difference from the JSON difference, using that run's medians.

```text
(JSON128 − JSON129) − (text128 − text129)
```

| Nested source modules | Contributing files | Text p50 ms at 128 | Text p50 ms at 129 | Estimated cost of 128 hints, median ms | Range ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 | 2.082 | 2.090 | 0.330 | 0.320–0.447 |
| 16 | 18 | 2.344 | 2.343 | 0.862 | 0.860–0.916 |

The packages differ by one function. Text controls account approximately
for the extra declaration. The estimate includes JSON serialization and
transfer of the added hints. Its precision is limited by that extra
function, distinct package names and shared-host scheduling. It cannot
isolate hash time. Text mode also emits a different representation.

## Qualified lookup without siblings

Repeat the installation above in a new environment using the desktop91
wheel and add `--focused` to both driver commands. The additional flag pairs
each full qualified JSON lookup with `hug library TARGET --only --json`
on the **same executable**. The driver compares the selected function,
origin, evidence, fields and suggestions against the full response. It
requires zero sibling functions, child modules and review hints. Every
reported revision must also appear in the full catalog.

The wheel SHA-256 was
`04296e2e09af3859135eb62726e2c5508b2272f6dab1d6a13aff8cefe4b1ae68`
and the CLI SHA-256 was
`1e258472e2b792c7d861cf7bc46c23bea99b727238d2de31317424067eee59f9`.
The host, CPU, generated tree, round counts and aggregation match the first
trial. All 4,000 timed launches passed. System load ranged from 5.23 to
5.96 at run boundaries. Concurrent work included Rust tests on CPU 7.
Compare within this trial, since shared-host timing varied between builds.

| Target | JSON | Bytes | Files | p50 ms | p95 ms | p95 range ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `calendar.isleap` | Full | 3,759 | 1 | 3.242 | 4.903 | 3.610–5.455 |
| | Focused | 831 | 1 | 2.527 | 3.560 | 3.000–4.330 |
| `colorsys.rgb_to_hsv` | Full | 7,294 | 1 | 2.282 | 3.097 | 2.743–3.578 |
| | Focused | 1,372 | 1 | 2.052 | 2.978 | 2.389–3.387 |
| `math.sqrt` | Full | 467 | 1 | 1.888 | 2.687 | 2.197–3.039 |
| | Focused | 439 | 1 | 1.826 | 2.591 | 2.072–3.198 |
| `lib1024b.quote0000` | Full | 474,673 | 18 | 11.559 | 15.832 | 13.384–17.040 |
| | Focused | 1,051 | 3 | 2.649 | 3.648 | 3.503–4.239 |

The largest improvement came from the synthetic package. Focused lookup
parsed the top-level initializer and selected leaf, recorded the nested
initializer, and skipped the other 15 leaf modules. This saves both traversal
and transfer. The small difference for `math.sqrt` lies within the run-to-run
variation. Both responses describe one unverified member of a binary.

Use focused output to browse a known name. A launch review needs a fresh
full catalog, since imports can depend on other exports. The focused run
does not measure that workflow. The wheel predates a follow-up fix for
re-export chains returning to a previously visited module under another
name. None of these fixtures uses such a cycle.

## Reusing the enclosing catalog for a qualified selection

The next trial compares the same command on two installed wheels. The
[lookup change](../crates/hug-source/src/library.rs) in `61bfaffd` uses
the enclosing catalog's selected entry when available. Compiled members
without stubs and names beyond a partial listing still need a targeted
read. The earlier desktop88 run found that adding a qualified name to the
1,024-function listing cost 0.685 ms at the median of run differences.

Install the two Linux wheels into separate empty CPython 3.12 environments
as above. Set `OLD_CLI` to the first environment's installed `hug`, `OLD_WHEEL`
to its wheel, and `py` and `WHEEL` to the second environment's Python and
wheel. The selected interpreter, working directory and generated project
are identical for both CLIs within each run.

```sh
for n in 1 2 3 4 5
do
    taskset -c 6 "$py" -IB benchmarks/library.py --wheel "$WHEEL" --focused \
        --baseline "$OLD_CLI" "$OLD_WHEEL" --samples 100 > "compare-$n.json"
done
```

| Artifact | SHA-256 |
| --- | --- |
| desktop94 wheel | `b17c88fd25be33852a73063b573c803435e9848bcf5603c0755683a6485c3c85` |
| desktop94 CLI | `875cafa5e1c169d494bd437d2cd18ea70cddb9509ae49264cf7bc6923d0556c4` |
| desktop95 wheel | `f4c9c7c90a5a0df51b83e9b2f6c921ee75ee2f530653a3674f6d4ac024cdef04` |
| desktop95 CLI | `03239f23060bd1f14334103a586877f9ea3056ae3815aec5bbb8aa4c1a023e14` |

All 8,000 timed launches completed. The two CLIs returned byte-identical
output for each matched case, including review IDs. Host, synthetic tree
and summary statistics follow the first trial. The driver shuffled 16
commands per round. One-minute load ranged from 6.44 to 7.13 at run
boundaries. Another short correctness probe ran on CPU 7.

| Qualified target | Full p50 ms, 94 → 95 | Full p95 ms, 94 → 95 | Only p50 ms, 94 → 95 | Adjusted change ms, median (range) |
| --- | ---: | ---: | ---: | ---: |
| `calendar.isleap` | 3.536 → 2.822 | 5.034 → 3.646 | 2.808 → 2.746 | −0.633 (−0.652 to −0.574) |
| `colorsys.rgb_to_hsv` | 2.508 → 2.360 | 3.399 → 3.220 | 2.264 → 2.233 | −0.117 (−0.242 to −0.058) |
| `lib1024b.quote0000` | 12.127 → 11.251 | 15.722 → 15.302 | 2.889 → 2.845 | −0.762 (−1.066 to −0.697) |
| `math.sqrt` | 1.990 → 1.945 | 2.586 → 3.000 | 1.946 → 1.889 | −0.006 (−0.037 to +0.018) |

The unchanged `--only` path ran slightly faster on desktop95 throughout.
For each run, the last column subtracts the control change from the full
catalog change, using `(full95 − full94) − (only95 − only94)` on medians.
This estimate includes other wheel differences and shared-host noise.
The source-backed targets improved consistently. The compiled target
showed no clear median improvement and a higher p95. Its fallback still
has to request a member absent from the file listing.

### Partial results require separate correctness checks

A separate 40-module package exceeded the shared lookup budget. A
qualified late export on desktop95 included its defining source and stub
in the review. A same-size edit to that source changed the review ID on
desktop95 and left it unchanged on desktop94. These responses should differ,
so they are excluded from the byte-equality timing trial. A follow-up
[regression test](../crates/hug-source/tests/library_focused.rs) checks
that the resolved export's stub conflict replaces its stale lookup warning
while preserving unresolved sibling warnings. This correction follows
the timed wheels.

## Bulk review experiment

Keep the existing [review implementation](../crates/hug-source/src/library/review.rs).
An experimental CLI canonicalized the selected root once per listing,
counted duplicate names in one pass and reused a serialization buffer.
It still serialized revisions for every hint. Nothing persisted across
requests. We set a 5% median improvement threshold for keeping the extra
code. Neither 128-entry case met it.

To exercise the same comparison on two installed builds, use the candidate
interpreter and wheel above and supply the baseline executable and wheel.

```sh
for n in 1 2 3 4 5
do
    taskset -c 6 "$py" -IB benchmarks/library.py --bulk --samples 100 \
        --wheel "$WHEEL" --baseline "$BASELINE_CLI" "$BASELINE_WHEEL" > "bulk-$n.json"
done
```

On the shared Linux host with Python 3.12.16 and CPU 6, five runs of 100
samples per command covered 7,000 timed launches. Observed one-minute
load averages at the endpoints ranged from 3.61 to 4.58. Both CLIs produced
identical JSON bytes for every case in each run, including all review IDs.
The 129-entry controls omit hints altogether. The table gives medians of
the five per-run percentiles and the median of the five paired p50 savings
as a percentage of the baseline. Negative savings mean slower launches.

| Listing | p50 ms, baseline → trial | p95 ms, baseline → trial | Paired saving |
| --- | ---: | ---: | ---: |
| One export | 2.286 → 2.283 | 3.853 → 3.252 | −0.45% |
| `calendar` | 3.321 → 3.269 | 4.632 → 4.776 | 1.46% |
| `colorsys` | 2.573 → 2.564 | 3.664 → 3.956 | 0.77% |
| 128 exports, one leaf | 4.261 → 4.182 | 5.892 → 5.512 | 4.63% |
| 129 exports, one leaf | 3.739 → 3.852 | 4.819 → 5.232 | −1.60% |
| 128 exports, 16 leaves | 5.381 → 5.164 | 6.666 → 6.926 | 4.62% |
| 129 exports, 16 leaves | 4.306 → 4.228 | 5.559 → 5.816 | 1.81% |

The one-leaf 128-export savings ranged from −0.204 to 0.315 ms. The
16-leaf savings ranged from 0.056 to 0.839 ms, with a higher median p95.
The control variation and other build differences limit attribution.
We dropped the experimental code. The two local wheel SHA-256 digests
identify the historical trial. The command can evaluate future candidates.

- Baseline desktop100 `f5b906741296ebf307a082e045431074310a7798347ec76cd871faf068ff9ab0`
- Experimental desktop101 `c8df35d0a5e61cbffd5bd4bdfa87f12dfba66fccd1fb896a4040b651f30a1a47`

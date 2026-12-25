# Editing and rendering at scale

These tests cover ordinary functions with hundreds and thousands of
controls, plus replay of long edits to nested pages. They are designed
to keep the same automation and generated sources across installed builds.
Measure [fresh editor processes](browser.md) and [long sessions](session.md)
separately. Use the [installation checks](../tools/README.md) before timing.

## Repeat the comparison

On Linux, prepare separate CPython environments named `base` and `next`
under `$RUN`. Install the two local wheel pairs, the same Playwright and
the same matching Chromium. Use a fresh private directory on a local
filesystem. Choose idle CPUs and set `CPUS` accordingly. Keep both
environments, raw observations, command history, load levels and builder
information with the timing records. Start in a fixed checkout containing
the [session driver](session.py) and its fixtures.

```sh
set -eu
mkdir "$RUN/data"
for batch in 1 2 3 4 5; do
  case $batch in
    1|3|5) sizes="200 1000"; builds="base next" ;;
    *) sizes="1000 200"; builds="next base" ;;
  esac
  for fields in $sizes; do
    for variant in $builds; do
      venv="$RUN/$variant"
      PATH="$venv/bin:/usr/bin" VIRTUAL_ENV="$venv" \
        taskset -c "$CPUS" "$venv/bin/python" -IB designer/benchmarks/session.py \
        --files 100 --fields "$fields" --edits 20 --reloads 1 --every 10 \
        > "$RUN/data/$batch-$fields-$variant.json"
    done
  done
done
"$RUN/base/bin/python" -IB designer/benchmarks/scale.py "$RUN/data" > "$RUN/comparison.json"
for variant in base next; do
  venv="$RUN/$variant"
  PATH="$venv/bin:/usr/bin" VIRTUAL_ENV="$venv" \
    taskset -c "$CPUS" "$venv/bin/python" -IB designer/benchmarks/attribution.py \
    > "$RUN/$variant-attribution.jsonl"
done
```

Each session uses a new browser and installed `hug design .` process.
It finds one shipping form among 100 Python files, enters 20 distinct
labels, traverses all 20 undo and 20 redo states, then reviews and
saves. The harness checks Properties, Layers and the actual inert iframe
on every edit, then checks invalidation, repair and external reload.
The final TOML must contain exactly the expected override. Missing fields,
duplicate previews, script errors, unexpected network requests, imports or
writes fail the run. Session timings include automation, Tab, any debounce
and observing the selected visible preview. They exclude memory sampling.

The [analyzer](scale.py) checks matching workloads, project fingerprints,
drivers, system and browser details, stable artifacts within each variant,
action counts and memory sampling. It keeps run medians as well as pooled
nearest-rank p50/p95/p99 values for each phase with 100 actions across
five runs. Those 100 actions are correlated. A paired change divides
each candidate median by its corresponding baseline median and subtracts
one. The median of the five ratios can differ from the change in pooled
p50. Retain slow observations. Treat failures as failed runs and record
them separately.

## Shared runner on 25 December 2026

All runs below used Linux x86-64 on a shared Fedora 45 host, AMD Ryzen AI
Max+ 395, 32 logical CPUs, private Btrfs temporary directories, CPython
3.12.16, Playwright 1.66.1 and Chromium 161.0.8219.4 at 1440 × 940.
Affinity was 2,3,18,19, two pairs of hardware threads. The calling cgroup
reported no local CPU quota. The frequency governor was powersave.
Unrelated jobs used the same machine. These are development observations.
Repeat on a dedicated runner with longer sessions and test additional
platforms before establishing release budgets.

### Earlier builds

The first exercise compared the earlier [startup pair](../BENCHMARKS.md)
with the title and result guidance build. Both framework and editor changed.
Both ran the same session harness staged from `c7a5226a`. All 20 sessions
completed, with one-minute boundary loads of 4.03–8.31.

| Installed wheel | SHA-256 |
| --- | --- |
| Earlier Hug `957a232e` | `7a4e32822d20081fec2ecdd7645c5cab2ad9f7bfc5a3104d1f06b94cc6d5ec02` |
| Earlier editor | `da189d615682353fb0c5d9e1338b7d189485a8e66991b57355278ce6c68546b6` |
| Title Hug `7e9ca7d8` rebuilt from source | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| Title editor | `ae7d127eba97ae5cabdb1d9ee05952dc5a483d7770c2608c23fef78a6e9bd8da` |

Pooled action latency in milliseconds, given as p50 / p95 / p99.
The final column is the median paired change in per-session p50.

| Fields | Action | Earlier | Title | Paired change |
| ---: | --- | ---: | ---: | ---: |
| 200 | Edit | 118.7 / 134.7 / 147.0 | 118.3 / 132.5 / 133.7 | −0.4% |
| 200 | Undo | 47.4 / 53.6 / 55.1 | 49.3 / 64.3 / 70.3 | +4.2% |
| 200 | Redo | 47.7 / 51.4 / 55.2 | 48.3 / 55.3 / 65.1 | +1.5% |
| 1,000 | Edit | 179.9 / 201.8 / 224.7 | 181.8 / 202.6 / 205.1 | +0.5% |
| 1,000 | Undo | 148.8 / 182.9 / 190.2 | 145.1 / 175.3 / 194.9 | −2.4% |
| 1,000 | Redo | 143.2 / 177.0 / 187.3 | 136.6 / 195.7 / 210.4 | +5.2% |

At 1,000 fields the redo p50 changes by pair were −33.2%, +5.2%, +5.8%,
+8.2% and +2.0%. The spread and the higher tail warrant investigation.
The editor process tree's median final RSS rose from 15.5 to 20.1 MiB.
Chromium's highest sampled process tree RSS was 882.7 and 857.8 MiB
respectively. The ending renderer heap was 4.0 MiB in both. A separate
browser probe observed 1,003 new Layers buttons for one change.

### Reusing Layers buttons

For the second comparison the only installed source change was
[the ordinary form optimization](../static/editor.js) from `407e6044` to
`f5d80027`. Both builds used Fedora rustc 1.100.0 with the manifest's
release profile. Both used the same Hug executable and the session harness
from `407e6044`. The layout, editable controls and selected label still
had to pass the same checks. The implementation indexes field metadata
and reuses unchanged buttons for an unfiltered form with stable order.
Filtering, reordering and replacing the model still rebuild the list.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug `8fea26e4` | `521f23fea8e80aaaf664294feeaf2ba6581c635157328d044bc9e5e36ab65833` |
| Before `407e6044` | `ead1dabde65c590188f1563f5e9f6f42f16bed72d54dffe27a231019b70f6c67` |
| Reuse `f5d80027` | `7268e7ca6d228c49b7c1dc43fdc516dc6ddcbab1338a05b0c4bcb4c9546ec22b` |

The original five pairs ran from 17:17:00 to 17:19:32 UTC. Another
compiler shared these CPUs through approximately 17:18:10, affecting
batches 1–3. We retained those reports and repeated the entire first
three pairs at both sizes, including the unaffected fraction of batch 3.
Use `--batches 3` in the analyzer to summarize the repeats alone.
The repeat ran from 17:20:30 to 17:22:22. Its third batch had fresh CPU
contention. A separate retention process started in its final two seconds.
One-minute boundary loads across both runs were 5.15–10.13. All 32
sessions completed with the expected 60 previews, one review and one save
per session.

The original comparison below is descriptive. Milliseconds use the same
p50 / p95 / p99 convention. The final two columns show changes in paired medians
in the original and repeat sets. Values are in percent and keep batch order.

| Fields | Action | Before | Reuse | Original pairs 1–5 | Repeated pairs 1–3 |
| ---: | --- | ---: | ---: | --- | --- |
| 200 | Edit | 117.2 / 129.1 / 133.3 | 116.6 / 119.9 / 130.2 | +0.2, −0.4, −1.2, −0.6, −0.2 | −0.1, −3.2, +20.9 |
| 200 | Undo | 41.5 / 51.7 / 66.1 | 33.5 / 37.4 / 50.0 | −0.4, −25.6, −29.7, −7.2, −8.1 | −26.8, −29.4, +30.7 |
| 200 | Redo | 46.7 / 54.8 / 65.6 | 33.8 / 48.1 / 49.4 | −7.4, −28.1, −33.3, −28.5, −6.7 | −29.1, −27.4, +27.2 |
| 1,000 | Edit | 177.5 / 198.9 / 221.6 | 151.4 / 171.2 / 181.0 | −13.5, −12.4, −13.7, −17.0, −12.7 | −11.8, −15.8, −23.0 |
| 1,000 | Undo | 133.9 / 165.6 / 176.2 | 69.4 / 87.0 / 97.0 | −48.0, −40.6, −51.6, −55.1, −42.9 | −44.5, −50.3, −49.6 |
| 1,000 | Redo | 135.3 / 165.6 / 185.1 | 68.7 / 96.8 / 107.9 | −45.6, −37.6, −52.8, −50.8, −46.5 | −40.7, −47.4, −45.4 |

The contention in the repeat matters. In its third 1,000-field pair the
edit medians reached 299.1 and 230.2 ms. The smaller form's third repeat
included a reversal on all three actions. These effects rule out a
portable speed claim from the shared runner.

Memory observations in MiB use the median of the first and last samples
across sessions and the largest sample seen in any run. Each run took
12 snapshots. Endpoints request JavaScript garbage collection. Linux
process-tree RSS can double count shared pages, miss peaks and include
retained allocator capacity. The browser and editor are separate process
trees. Only the selected renderer contributes to the JavaScript heap
measurement. These samples cannot rule out long-session retention.

| Fields | Variant | Editor RSS, start / highest / end | Chromium RSS, start / highest / end | Heap, start / highest / end |
| ---: | --- | ---: | ---: | ---: |
| 200 | Before | 10.8 / 12.4 / 11.0 | 523.9 / 638.2 / 555.9 | 2.9 / 11.2 / 3.2 |
| 200 | Reuse | 10.9 / 12.4 / 11.2 | 525.2 / 594.2 / 549.6 | 2.9 / 9.3 / 3.3 |
| 1,000 | Before | 15.3 / 20.8 / 20.4 | 550.8 / 812.4 / 599.1 | 3.4 / 22.9 / 4.0 |
| 1,000 | Reuse | 15.3 / 16.0 / 15.6 | 549.8 / 747.1 / 597.0 | 3.4 / 19.2 / 3.9 |
| 200 | Before, repeats | 10.7 / 12.3 / 12.1 | 525.5 / 633.7 / 553.6 | 2.9 / 9.8 / 3.2 |
| 200 | Reuse, repeats | 11.0 / 12.4 / 11.1 | 523.9 / 599.1 / 556.5 | 2.9 / 9.5 / 3.3 |
| 1,000 | Before, repeats | 15.3 / 20.4 / 20.2 | 551.2 / 805.3 / 603.5 | 3.4 / 21.7 / 4.0 |
| 1,000 | Reuse, repeats | 15.3 / 20.4 / 15.8 | 545.0 / 742.9 / 599.1 | 3.4 / 19.6 / 4.1 |

At 1,000 fields the ending DOM count was 8,249 connected editor elements
and 3,020 preview elements in every session. The lower editor median at
the end of the reuse runs did not eliminate higher individual samples.
The [idle and retention exercise](retention.md) keeps one session alive
longer and returns to the same document after every cycle.

### Separating rendering and server time

Run [the attribution checks](attribution.py) separately. One warmup precedes
ten samples per case. The form uses a single source file with additional
required strings. The page contains nested columns, headings and text.
Both have a top-level import marker and must remain byte-identical after
the probe. A depth of zero measures a form preview. Positive depths ask
for one page preview after replaying a sequence of heading replacements.
Each page must return the new heading and all 200 or 1,000 addressable
nodes. Timing includes loopback, serialization and JSON decoding. No
browser renders those requests.

A separate Chromium pass observes Layers mutations, iframe `srcdoc`
assignment and iframe load relative to a captured input event. It counts
direct row additions and checks the label in all three surfaces. DevTools
renderer durations use cumulative metric differences across each action.
These can overlap with each other and with the preview debounce. They
include instrumentation overhead. All figures below are medians and
should be read as diagnostics.

| Fields | Variant | Direct child additions | Input to Layers mutation, ms | Layers to iframe source, ms | Source to frame load, ms | Renderer script, ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 200 | Before | 203 | 4.2 | 93.7 | 7.7 | 6.0 |
| 200 | Reuse | 0 | 0.3 | 93.6 | 7.6 | 2.2 |
| 1,000 | Before | 1,003 | 31.9 | 95.8 | 21.9 | 35.0 |
| 1,000 | Reuse | 0 | 0.7 | 95.7 | 23.6 | 4.1 |

| Nodes or fields | Variant | Form preview, ms | Page depth 1, ms | Page depth 8, ms | Page depth 32, ms |
| ---: | --- | ---: | ---: | ---: | ---: |
| 200 | Before | 0.71 | 1.63 | 2.31 | 5.32 |
| 200 | Reuse | 0.66 | 1.57 | 2.52 | 5.56 |
| 1,000 | Before | 1.95 | 7.22 | 12.32 | 25.71 |
| 1,000 | Reuse | 2.09 | 7.39 | 12.45 | 28.21 |

The ordinary label edit still deliberately waits 90 ms before requesting
a preview. Its 1,000-field preview returned 201,380 bytes of HTML. Frame
load and browser layout are still substantial. Page replay cost rose
with draft length even though the final 1,000-node HTML size remained
46,884 bytes. Both variants used the same Rust page logic. Do not infer
page regressions or gains from those ten samples. Profile realistic
mixed-operation drafts before changing replay or validation.

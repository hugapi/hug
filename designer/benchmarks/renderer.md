# Separating browser memory from editing work

The [two-hour session](retention.md) motivated these shorter Linux
diagnostics. They vary parsing, network traffic, iframe replacement and
browser automation one at a time. They use a fixed, synthetic 200-field
shipping example. No real application, source directory, browser profile
or session URL is an input.

Use the [installed pair](../tools/README.md) and [Chromium setup](browser.md).
Linux procfs must allow the test account to read `smaps_rollup` for its
own test processes. Choose a private directory for the reports.
For this experiment the executable and its children used `taskset -c 2,18`
on one physical core. Other work continued on the shared host.

```sh
python -IB designer/benchmarks/renderer.py --blocks 24 --repeats 5 > "$RUN/replay.jsonl"
python -IB designer/benchmarks/renderer.py --blocks 120 > "$RUN/long.jsonl"
python -IB designer/benchmarks/renderer.py --blocks 24 --repeats 5 \
    --modes fetch+paint --collect boundary > "$RUN/boundary.jsonl"
python -IB designer/benchmarks/renderer.py --blocks 24 --repeats 5 \
    --modes fetch+paint --network-mib 32 > "$RUN/instrument.jsonl"
python -IB designer/benchmarks/controller.py --blocks 24 --repeats 5 > "$RUN/attachment.jsonl"
python -IB designer/benchmarks/controller.py --blocks 120 > "$RUN/extended.jsonl"
```

Run one command at a time. Both drivers create one new Chromium process
per condition and repeat. They reverse the order on alternate repeats.
Within each process they take the first sample after five warmup cycles
and another after every five cycles. A complete report ends with
`{"complete": true}`. Check the sample and request counts too.

The measurement is the renderer's proportional share of anonymous pages,
in MiB. Each sample verifies the process tree and requires one renderer.
The change is the final value minus the first in that process. Tables of changes summarize those within-process differences. Process identity, command
lines, HTML and private links stay out of the reports.

## What the renderer does

[The replay](renderer.py) reads a private loopback editor's project and
captures four inert previews, alternating a label change and its removal,
then opens a one-field function and shipping again. The six replies
serialize to 298,021 bytes per cycle in this build. A fresh test page at
the editor origin contains only a sandboxed preview iframe. Each cycle
parses six JSON replies, checks each HTML string and optionally replaces
the iframe contents. The test checks field counts and rejects active forms,
scripts and enabled buttons. It verifies the number of requests and the
unchanged project fingerprint.

- **Parse** uses preloaded JSON and leaves the iframe untouched.
- **Fetch** gets the matching replies from the installed editor.
- **Paint** applies the preloaded HTML using `srcdoc` and checks layout.
- **Fetch and paint** does both.

This deliberately leaves out the editor shell, property inspector,
Layers, undo stack, disk watcher, idle waits and extra tabs. The default
asks the renderer to collect garbage at each checkpoint. The boundary
control requests collection only at the first and last checkpoints.
A second control attaches another Chromium Network observer with a
32 MiB total buffer limit. After the final sample, it detaches that
observer, requests collection again and samples once more.

## With and without a browser controller

[The controller comparison](controller.py) captures the same six replies
from the installed editor, closes it, and serves the synthetic data from a
new loopback fixture. Both branches run the same JavaScript, fetch every
reply and replace the preview iframe. Neither asks for garbage collection.
The server samples the renderer when the page confirms completion of
each block. It verifies the origin, expected request bodies and POST counts.
All successful responses specify `Cache-Control: no-store`. The launch
flags had no explicit `--disable-cache` or `--disable-application-cache`.
No cache clearing was requested between samples. The operating system's
page cache and browser inspector buffers are separate from HTTP caching.

The driver uses a newly launched test shell to obtain the installed
executable and its options. The standalone condition keeps the test
flags, removes the debugging transport and startup-window switches and
uses a fresh temporary profile. Chromium opens the fixture directly.
The attached condition launches a fresh Playwright browser and navigates
a new page to the same fixture. Both use automation mode and restrict
host resolution to loopback. The standalone case has no controller.
The attached case also differs in how the browser context and initial
navigation are created. Neither branch represents a normal interactive
desktop browser.

## Results on 25 December 2026

All observations used the earlier [retention pair](retention.md),
CPython 3.12.16 and Playwright 1.66.1 on Fedora 45 x86-64 with AMD Ryzen
AI Max+ 395. Chromium was the headless shell, build **1260**, version
**161.0.8219.4**. Both drivers used the same generated project hash
as the longer trial. The shorter replay used a fixed label for every
cycle. The longer trial numbered labels and used the actual editor.

### Replaying the six responses

The first batch ran 19:01:05–19:03:38 UTC. All 20 sessions finished.
The table gives changes after 120 cycles, five processes per condition.
The last column is an independent 600-cycle observation from one process
per condition, 19:03:44–19:05:55 UTC. Every endpoint had two documents,
1,834 nodes and one listener. The change in JavaScript heap usage was
below 0.05 MiB for every run.

| Mode | Lowest change | Median change | Highest change | 600 cycles |
| --- | ---: | ---: | ---: | ---: |
| Parse | −0.38 | −0.35 | −0.23 | +0.16 |
| Fetch | +38.81 | +38.88 | +38.93 | +190.70 |
| Paint | +31.97 | +32.14 | +32.32 | +155.20 |
| Fetch and paint | +73.14 | +73.63 | +73.84 | +241.40 |

In the combined 600-cycle run the renderer used 24.42 MiB after warmup,
243.01 after 360 cycles, 258.75 after 480 and 265.81 after 600. The
increase slowed. The fetch-only and paint-only cases continued to rise.

The collection control ran through 19:06:58 UTC. Five combined trials
with collection at the boundaries gave a median change of +75.38 MiB
(range +74.43 to +75.72). The extra observer control ran through
19:08:16 UTC. Its five trials gave +104.54 MiB (range +104.20 to +104.61).
Detaching it and collecting again reduced the observed value by a median
32.57 MiB (range 32.42 to 32.59). Observation itself can materially
change the measured memory.

### Testing the same shell with no debugging connection

From 19:08:12 to 19:10:07 UTC we ran five alternating pairs. The first
four seconds overlapped the extra-observer check on the same core. The
figures measure memory during the replay. Use the separate browser
benchmark for timing.
Changes across the individual 120-cycle trials overlapped. The fifth
standalone trial ended at 188.38 MiB, well above the other four. The
third and fourth columns are medians of memory levels.

| Controller | Median change | After warmup | After 120 cycles | Range of changes |
| --- | ---: | ---: | ---: | ---: |
| None | +31.77 | 92.22 | 123.98 | +30.13 to +96.84 |
| Playwright | +85.97 | 104.04 | 190.01 | +72.11 to +115.71 |

One more pair ran 19:10:07–19:11:51 UTC for 600 cycles. The standalone
case grew by 37.07 MiB, the attached case by 313.96 MiB. This is a
single extended observation per condition.

| Controller | After warmup | 60 cycles | 120 cycles | 300 cycles | 600 cycles |
| --- | ---: | ---: | ---: | ---: | ---: |
| None | 91.37 | 126.16 | 137.83 | 127.40 | 128.44 |
| Playwright | 102.22 | 215.29 | 246.11 | 320.97 | 416.18 |

The attached measurements show a material contribution from observation.
The standalone measurements also show variation and a startup increase.
The stripped page reproduced a substantial increase without editor UI
code. These experiments cannot identify an allocation in the editor,
exclude a separate product leak or establish typical memory in a user's
browser. Retain the actual long-session measurements separately. Repeat
with the intended release pair and a regular browser before making a
memory budget or stability claim.

### Reproduction details

Use the private pair and fixture helpers from the [retention run](retention.md)
and the role-aware sampler from `18e85470`. The initial four-condition
driver had a fixed collection schedule and one observer. Its SHA-256 was
`6f89def59c2f1cc04df152d44bf920cd6a86d97af07bdc14483c29f209623ea3`.
The current driver adds explicit controls for collection, observer size
and mode selection and includes the options in its header. Defaults
preserve the original schedule. A smoke check that initially counted a
viewport meta tag was fixed before the batches. The driver checks only
named members of the preview fields.

| Driver or private JSON Lines report | SHA-256 |
| --- | --- |
| Current replay driver | `5f5a4230836d2d27008bf0bfd112687c91826350ce43c1950da7458760631ffb` |
| Controller driver | `6e63eade34a4644b8a0642b6ad146ffb7ebd533c4928da69c0baf0acba8ca76b` |
| Replay | `a156d27867bb9ffe2c364610b45a141c1ad8dc3b6d3849daa5170d0bae304d80` |
| Long | `b8114f071a093817686a4d4d6f1f31447a0f80f6ac335e2be5be81774d6f0197` |
| Boundary | `9d1129573baa493ec3a55d4f9d3ce154839c788a16a1a6d87c40e933102d6ec1` |
| Instrument | `55704b35d20424619ac38154287cbbf4f42a84b15ec4d46bc336ae591e8b48fa` |
| Attachment | `138f6daf304aa91fe5f8dc8f5618e03f0b2d539361d80b2bb96515801ee5da85` |
| Extended | `87949784b252a59e8db94dc154438f62074b52cfb8333bf3ec1bfaca556b445a` |

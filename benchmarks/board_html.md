# A protected board over HTML

How long does a member wait for
a complete page of messages? Compare Hug with FastAPI, Uvicorn and Jinja2.
This extends the [JSON comparison](board.md) with a conventional
server-rendered form, session and table. It measures the whole HTTP
request, including shared Hug storage.

## Match the applications

- Start each candidate with a copy of the same 203-row SQLite fixture.
  Use the [board](../examples/board/board.py) reader and writer, 20 rows
  per page, UTC timestamps and public columns Created and Text.
- Protect the example with the same Python membership check in a Hug
  `_actor` provider and FastAPI dependency. Generate disposable bearer
  tokens for two members and a nonmember. Members share all public posts.
  Authorize every page, fragment, submission and redirect destination.
- Use cached, autoescaped Jinja templates. Match labelled controls,
  pagination, feedback, inline CSS, enhancement script and nonce policy.
  Record response sizes and hash templates and assets.
- Establish one independent, actor-bound server session per client slot
  before timing. Pass each session cookie explicitly for loopback requests.
  Match origin, form identity and CSRF checks.

## Require parity first

On a disposable database, require 403 with no rows on full and fragment
GETs for missing, unauthorized and revoked credentials. Test revocation
with a valid cookie. Reject a foreign origin, another session's token
and an actor switch with the old token on POST. Check invalid email and
blank text together for field errors. Verify zero writes in every denial.

Submit literal HTML. Require a 303, follow it once and verify escaped
text, cleared message, retained email only on the writer's first response
and exactly one persisted row after restart. Check focus and keyboard
behavior in a browser before comparing HTTP timings.

## Time each operation separately

1. **Full GET.** Walk all 11 pages through Older links. Cycle precomputed
   cursors under load. Check every response for status, HTML, form,
   token, ordered cells, continuation and absence of fixture emails using
   the independent [row oracle](board.py). Verify the database digest.
2. **Table refresh.** Repeat those row and cursor checks on the fragment.
   Reject a full document or form.
3. **Write and redirect.** Schedule POST and GET together with one pending
   operation per session. Use unique messages, verify feedback and compare
   the exact committed set after the run. Other writers can change the
   newest page before the GET. Report duplicates and uncertain outcomes.
   Never retry a timeout.

Follow the [HTTP protocol](http.md) for fixed rates, alternating pairs,
equal resource limits, errors and recovery. Pin Jinja2, MarkupSafe and
the form decoder too. Require identical starting row counts after write
warmup. Record scheduled time through body completion and separately
through verification. Check client headroom by replaying synthetic
responses. Exclude browser rendering. Keep credentials and bodies out of
reports.

## Reproduce on Linux

Use a fresh CPython 3.12 virtual environment. Build the Hug wheel from
the same checkout as the driver so embedded CSS and JavaScript match
the FastAPI template. The optional [dependencies](html-requirements.txt)
are specific to this comparison. Running the command with no options
checks both implementations without a browser or measurements.

```sh
python -m pip install --only-binary=:all: -r benchmarks/html-requirements.txt wheelhouse/hug-*.whl
python -m playwright install --only-shell chromium
python -IB benchmarks/board_html.py
HUG_TEST_HTML_BENCHMARK=1 python -IB -m unittest discover -s tests -p test_board_html.py
```

The short test exercises the driver and its failure checks. To collect
results, use independent CPU sets on a quiet host. Replace these Linux
CPU IDs with ones suitable for your hardware. Save the checkout revision
and wheel digest alongside the reports.

```sh
for mode in full fragment write
do
    taskset -c 8-11 python -IB benchmarks/board_html.py --browser \
        --server-cpus 12 13 14 15 --measure "$mode" --rate 50 \
        --connections 8 --repeat 5 --warmup 10 --seconds 60 > "$mode.json"
done
python -IB benchmarks/summarize_html.py full.json fragment.json write.json
```

The same Python membership function reads a temporary membership file
on each request. Both applications use one serving worker, independent
opaque session cookies, the same board storage and a browser preflight
with scripts disabled. The control uses its own session, CSRF and field
checks for this workload. It is a local benchmark fixture with disposable
data. It does not implement every Hug policy.

Each timed phase follows a warmup. A write warmup must confirm every
commit before the driver removes just the synthetic warmup rows and
verifies the original seed. The process stays warm. New sessions handle
the timed writes. A failed response retires its writer slot and later
tickets on that slot count as unsent. Reconcile uncertainty after shutdown.

`body_total` measures scheduled time through receiving the last byte.
`total` also includes the Python verifier. Each read phase has a separate
replay process with synthetic responses at twice the offered rate.
Treat dropped tickets, failed verification or an incomplete replay as a
failed comparison. Writes have no equivalent replay calibration. Reports
record resident memory at phase endpoints. These samples do not measure
peak memory. Even valid fixed-rate trials cannot establish maximum capacity.

## Match the live request rate

To investigate client overhead on full pages, add `--matched-replay`.
This is a separate experiment. The historical full-page results below
predate this flag. A one-second functional check exercises both orders.

```sh
taskset -c 8-11 python -IB benchmarks/board_html.py --browser \
    --server-cpus 12 13 14 15 --measure full --matched-replay \
    --connections 8 --rate 50 --repeat 8 --warmup 10 --seconds 60 > matched.json
```

Each worker still serves real authenticated requests. For its matched
comparison, a separate process serves captured HTML from memory at the
same rate on the same CPU set. It receives masked pages and credential
lengths. Each client slot gets its own inert cookie and token. Both
paths run the same client checks on the returned cookie, token, public
rows and page links. Replay does no authentication, storage or rendering.
The live worker stays up during replay but receives no scheduled requests.

Check `valid` before using the samples. Review each candidate in `runs`.

- `read_order` records which arm ran first. Every block of four pairs
  balances both candidate order and live versus replay order.
- Compare `fixed` with `matched.fixed` in the same trial. Each follows
  its own warmup. A failed check or different body byte count on any
  corresponding ticket invalidates the comparison.
- Compare `dispatch_delay` first. Then compare `dispatch_to_body`,
  which removes the scheduling delay from each ticket before computing
  percentiles. `body_total` includes delay and `total` adds verification.
- `replay` remains the separate double-rate calibration.

Run `python -IB benchmarks/summarize_html.py matched.json` on the original
report. Preserve the order of the JSON keys because candidate order is
recorded by insertion order. The summary checks both schedules, body
sizes per ticket and latency calculations. Each candidate's
`matched.fixed` reports same-rate replay separately from live `fixed`.
Compare their `median_dispatch_to_body` values alongside each raw pair.

If both arms slow together, check client scheduling and host contention.
If only live reads vary, profile the reader, storage and renderer separately.
The replay server has its own transport and processing costs. Subtracting
its p99 from the live p99 cannot isolate application time.

## Full-page results

[Raw report, gzip](results/linux-html-full-530264b7.json.gz) · [Summary tool](summarize_html.py)

The full-page run used the `full` command above with 8 client slots and
50 GETs/s. Each fresh worker had 10 seconds of warmup followed by 60
seconds of measurement. Both candidates completed all 15,000 measured
requests and 2,500 warmup requests each. No errors, timeouts or drops
occurred. All 30,000 replay responses per candidate passed the HTML
checks at 100/s. Replay uses inert tokens and skips live session checks.

Each cell gives p50 / p95 / p99 in milliseconds from scheduled send to
the last body byte. The final row takes the median of each column's
five percentiles separately. The control runs FastAPI on Uvicorn.

| Pair | First worker | Hug | Control |
| --- | --- | ---: | ---: |
| 1 | Hug | 1.747 / 2.423 / 2.934 | 2.489 / 3.252 / 3.732 |
| 2 | Control | 2.182 / 2.839 / 3.069 | 2.900 / 3.468 / 3.708 |
| 3 | Hug | 2.425 / 3.061 / 4.136 | 2.020 / 3.346 / 3.630 |
| 4 | Control | 2.340 / 2.899 / 3.102 | 2.169 / 3.339 / 3.596 |
| 5 | Hug | 2.372 / 2.901 / 3.070 | 2.282 / 3.337 / 3.642 |
| Median | | 2.340 / 2.899 / 3.070 | 2.282 / 3.339 / 3.642 |

Hug's p95 was lower in every pair. Its p50 was lower only in the first
two pairs and its p99 was higher in pair 3. Both served 50 correct reads/s
rounded to the nearest whole request. Including the client verifier,
median p50 / p95 / p99 rose to 3.696 / 4.261 / 4.610 ms for Hug and
3.642 / 4.834 / 5.082 ms for the control. Median process-tree CPU time
per success was 1.510 and 1.950 ms respectively. The largest fixed-phase
RSS endpoints were 28.0 and 57.8 MB. Neither captures peak usage.

### How much was scheduling?

For each successful ticket, subtract `samples[i][0]` (dispatch delay)
from `body_samples[i][0]` (scheduled time through body completion)
**before** calculating percentiles. Median dispatch-to-body p50 was
2.251 ms for Hug and 2.250 ms for the control. Median dispatch-to-body
p95 was 2.526 and 3.217 ms. The p95 difference persisted in all five
pairs. Dispatch delay accounted for 5.7% and 1.8% of summed scheduled
body latency respectively, with median per-run dispatch p99 of 1.059
and 0.555 ms. Most elapsed time came after dispatch. That interval still
includes client and transport work as well as the application.

The [matched replay experiment](#match-the-live-request-rate) adds a
same-rate comparison to investigate this distinction.

### Reproduce and audit this run

- The shared host used Linux 7.3.8 on an AMD Ryzen AI Max+ 395,
  CPython 3.12.16, SQLite 3.54.1 and the [pinned stack](html-requirements.txt).
  The driver used logical CPUs 8–11 and each server used 12–15 on
  separate physical cores. Affinity did not reserve cores. The report
  has no CPU or memory quota readings.
- Use one worker over loopback HTTP/1.1 with keep-alive, identity encoding
  and a three-second client timeout. `provenance.commands` records the
  actual command templates for `hug dev app.py` and Uvicorn with httptools,
  asyncio and access logging disabled. The nested environment commands
  and runtime fixture hash come from the shared shipping profiler.
  No profiling server or reverse proxy participated.
- Use [530264b7](https://github.com/hugapi/hug/tree/530264b7) as the
  application and asset baseline and the benchmark sources from
  [004742ee](https://github.com/hugapi/hug/tree/004742ee/benchmarks).
  Keep the older `components.js` for both candidates. Its bytes matched
  the script embedded in the installed native extension. The report
  identifies the installation by binary, native extension and package
  manifest hashes. The original wheel archive was unavailable for verification.
- The frozen driver used `p.name` instead of project-relative paths in
  `provenance.files`. This was the only driver change. The example's
  `board.py` digest overwrote the equally named benchmark helper's digest.
  The frozen `benchmarks/board.py` matched 004742ee with SHA-256
  `057d97efb7eb8411e4c0eb8ed8ced025f50537c30893ec56297dbc83a43fa47a`.
  The original JSON is unchanged. Its uncompressed SHA-256 is
  `a2b4e11d2e84804075deef0548ce43f9e5d407d8b122d583aaad940f682b6023`.

```sh
python -IB benchmarks/summarize_html.py benchmarks/results/linux-html-full-530264b7.json.gz
```

## Table refresh results

[Raw report, gzip](results/linux-html-fragment-530264b7.json.gz) · [Reproduction details](#reproduce-and-audit-this-run)

The same frozen build and driver served one authorized table at a time
at 50 GETs/s. Both workers passed 2,500 warmup reads, 15,000 measured
reads and 30,000 double-rate replay checks apiece. There were no drops,
timeouts or incorrect responses. Each cell reports p50 / p95 / p99 in
milliseconds from scheduled send to last byte.

| Pair | First worker | Hug | Control |
| --- | --- | ---: | ---: |
| 1 | Hug | 2.187 / 2.664 / 3.359 | 2.841 / 3.427 / 3.613 |
| 2 | Control | 2.193 / 2.557 / 3.193 | 2.850 / 3.439 / 3.578 |
| 3 | Hug | 2.302 / 2.783 / 3.788 | 2.888 / 3.484 / 3.652 |
| 4 | Control | 2.093 / 2.622 / 3.302 | 2.945 / 3.425 / 3.614 |
| 5 | Hug | 1.689 / 2.620 / 3.366 | 1.911 / 3.153 / 3.421 |
| Median | | 2.187 / 2.622 / 3.359 | 2.850 / 3.427 / 3.613 |

Hug's p50 and p95 were lower in five pairs. Its p99 was higher in
pair 3. Both workers had noticeably lower p50 in the last pair.
Median CPU time per success was 1.447 ms for Hug and 2.030 ms for the
control. Including client verification raised median p95 to 3.776 and
4.516 ms respectively. The driver never runs browser JavaScript. The
sample predates the addition of table filters.

The uncompressed report's SHA-256 is
`a257e9080df82a72ddaab17a2d52ee60b2fcf16bade630fe5a973cc291fcb97b`.

```sh
python -IB benchmarks/summarize_html.py benchmarks/results/linux-html-{full,fragment}-530264b7.json.gz
```

## Write and confirmation results

[Raw report, gzip](results/linux-html-write-530264b7.json.gz) · [Reproduction details](#reproduce-and-audit-this-run)

Each ticket scheduled a protected POST followed by a GET verifying its
confirmation. The rate was 50 tickets/s. The database audit matched
all 2,500 warmup and 15,000 measured messages per candidate exactly
once. Each candidate handled 30,000 measured HTTP requests. There were
no missed, duplicate, unexpected or uncertain commits and no drops or
timeouts. We did not retry writes or replay responses in this phase.

Each cell gives p50 / p95 / p99 in milliseconds from the scheduled POST
to the final byte of its confirmation. The control uses FastAPI, Uvicorn
and Jinja2. Both use SQLite.

| Pair | First worker | Hug | Control |
| --- | --- | ---: | ---: |
| 1 | Hug | 2.221 / 3.836 / 4.114 | 3.390 / 5.918 / 6.374 |
| 2 | Control | 2.107 / 3.606 / 4.006 | 3.560 / 5.950 / 6.563 |
| 3 | Hug | 2.040 / 3.513 / 3.915 | 3.251 / 5.596 / 6.231 |
| 4 | Control | 2.108 / 3.668 / 3.934 | 3.399 / 5.714 / 6.285 |
| 5 | Hug | 2.111 / 3.686 / 4.025 | 3.001 / 5.405 / 6.208 |
| Median | | 2.108 / 3.668 / 4.006 | 3.390 / 5.714 / 6.285 |

Hug had lower p50, p95 and p99 in all five pairs. Subtracting dispatch
delay from each ticket before ranking gave median p95 of 3.594 ms for
Hug and 5.166 ms for the control. Including client verification in the
original scheduled times gave median p95 of 5.106 and 7.115 ms. Median
process-tree CPU time per success was 1.547 and 2.763 ms.

**The writes did not overlap.** Even the slowest measured ticket including
verification took less than the 20 ms between scheduled sends. The maximum
was higher on Hug (18.438 ms versus 9.339 ms). Eight available client
slots do not establish concurrent writer behavior. These trials give no
write capacity bound or independent measurement of write client headroom.

The original uncompressed SHA-256 is
`cd27613072c1069bc7353ebb854900bd7e62330e52f515822333f94983e484f6`.
Verify all three reports from a shell with brace expansion.

```sh
python -IB benchmarks/summarize_html.py benchmarks/results/linux-html-{full,fragment,write}-530264b7.json.gz
```

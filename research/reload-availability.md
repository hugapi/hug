# How long is Hug unavailable during a healthy edit?

**Keep the current handoff.** The shipping case passes the
[HOPE 315](https://github.com/hugapi/HOPE/blob/74fd4541ac1914c38a2d1edd415e8ce2ed7aad39/all/HOPE-315--Performance.md)
edit-to-correct target. Every edit still encountered a period of
unavailability. The largest measured portion of the handoff was the new
worker starting up. An isolated experiment deferring unused UI imports
showed a small possible improvement, insufficient to justify changing the
public package's import behavior.

## Verify the frozen run

I recomputed the counts and checked the alternating expectations against
the `reload` entry of the [Linux archive](../benchmarks/results/linux-release-review-4aed4f11.json.gz).
All 100 edits at `4aed4f11` returned the expected new value. The p50 was
48.298 ms and p95 was 54.499 ms from atomic replace to verified answer.

| Replies per edit | Edits with that many HTTP 503s | Edits with that many previous answers |
| ---: | ---: | ---: |
| 2 | 0 | 32 |
| 3 | 0 | 58 |
| 4 | 0 | 10 |
| 5 | 5 | 0 |
| 6 | 49 | 0 |
| 7 | 44 | 0 |
| 8 | 2 | 0 |

The [client](../benchmarks/reload.py) recorded 278 previous answers,
643 HTTP 503s and 100 correct answers. No refusals, resets or timeouts
were recorded in that run. It opened a fresh connection for each
`POST /calculate-shipping` with `{"weight":10}` and slept 5 ms after each
unsuccessful probe. Repeating this calculation has no side effects.
Those 643 replies are observations at a specific cadence. Multiplying
by 5 ms does not yield outage time. A longer sleep would hide replies
without shortening the handoff.

## Diagnostic experiment

In a disposable copy of the same revision I used one release CLI for
both variants. In [reload.rs](../crates/hug-cli/src/reload.rs) I started
a monotonic timer immediately before the changed worker's
`endpoint.pause()`, sampled it after drain and after `endpoint.start`
returned, and recorded all three cumulative intervals after the grant
succeeded. The client retained them alongside each edit in order. The
pause-to-grant interval measures the supervisor transition. It excludes
change detection and the first subsequent response. It cannot locate the
last successful accept by the retiring worker.

Both environments used the same frozen wheel's extension and freshly
compiled Python bytecode. A used the original Python package. B extracted
the Page record to its own module for projection and deferred component
and HTML exports via module `__getattr__` with caching. The replacement
interpreter still started after drain. Four runs used 100 saves each,
5 ms polling, standard CPython 3.12 on shared Linux CPUs 0–3. The frozen
run used CPUs 4, 5, 20, 21. Compare rows within this experiment only.

| Order | Drain p50 | Drain end to spawn p50 | Spawn to grant p50 | Pause to grant p50 / p95 | Edit to correct p95 | Previous / 503 / reset |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A1 | 9.33 | 1.55 | 36.54 | 47.86 / 57.88 | 96.25 | 392 / 835 / 0 |
| B1 | 9.51 | 1.59 | 34.31 | 46.56 / 59.38 | 99.55 | 355 / 800 / 1 |
| B2 | 9.24 | 1.58 | 34.66 | 46.53 / 54.86 | 95.37 | 356 / 788 / 0 |
| A2 | 9.58 | 1.58 | 39.21 | 50.85 / 66.85 | 103.51 | 413 / 905 / 0 |

Times are milliseconds, computed independently for each interval. All
400 edits completed. B1 edit 37 included a reset of unknown origin.
Baseline variation exceeds the first pair's median improvement. The
diagnostic builds and timings were local experiments, excluded from the
release archive. The variant matched public names from `dir(hug)`, star
imports, function signatures and `hug.store.sqlite` access, but changed
the defining module of `hug.Page` and when module globals appear. It
passed 50 tests across components, store, reload, reload plans and board.
A component-heavy app may pay the deferred cost during its first request.

## Conditions for the next trial

- The old worker can answer **before detection**. A save is not a
  transaction barrier for requests. Keep the existing grouped-save
  markers, the source and recovery checks before launch and again before
  grant, and the two-second drain. A stale candidate must never gain
  permission to accept. A broken import must remain unavailable.
- Preserve [write and recovery tests](../tests/test_reload.py) covering
  a second edit during import, interrupted and grouped editor saves,
  failed startup, slow writes and forced shutdown. Never replay a write
  after a lost response. A temporary 503 can promise no dispatch only
  for requests it handled itself.
- Investigate startup costs in isolation before changing supervision.
  Compare paired runs with randomly spaced edits on shipping and the
  board, recording first usable response alongside the transition.
  Avoid prestarting a second interpreter during drain. Environment
  startup hooks can execute code even before the application import.
  Skipping cleanup, serving old data while loading or holding accepted
  requests for the next generation would change the guarantees.

## Recovering from a development 503

In the [irregular edit trial](../benchmarks/reload_edits.md), the client
observed a 503 during every shipping and board edit. The Unix temporary
[responder](../crates/hug-cli/src/reload/unavailable.rs) now suggests
refreshing after startup on a valid GET. If the page stays unavailable,
check the terminal running `hug dev` for a failed import or pending save.
The message is plain text. It supplies no redirect or automatic retry.
The [paused import test](../tests/test_reload.py) checks both the GET
guidance and the unchanged POST response.

The responder learns the HTTP method only after accepting the connection.
Waiting before accepting would also hold writes. Forwarding an accepted
GET would transfer a request across worker generations and their access
checks. A read can consume a one-time notice. The responder keeps its
32-connection bound and 500 ms deadline while the replacement starts.
It continues to reject foreign requests and discard request data.

Only the temporary responder knows that its request never reached a
handler. If the connection drops after dispatch, check application state
before attempting another write. [Windows](windows-reload.md) rebinds the
port and may refuse the connection without returning any HTTP response.

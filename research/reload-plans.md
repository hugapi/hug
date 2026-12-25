# What repeats after a development save?

The [installed reload test](../tests/test_reload_plans.py) runs the
[page planning fixture](../tests/test_page_plans.py) under `hug dev`.
It makes ten requests, atomically saves the entry module with a different
table label, waits for the replacement worker at the same address, then
makes ten more requests. The new label must appear on both the full page
and the independently refreshed table.

## Expected and observed counts

These counts apply separately to each worker. A dash means zero. The test
compares cumulative event counts before the first request and after every
response. An unexpected event or missing call fails the test.

| Stage | Python entry file opens | Native planning passes | Router builds | Form compilations | Writer and reader signature inspections |
| --- | ---: | ---: | ---: | ---: | ---: |
| Worker ready | 1 | 1 | 1 | — | — |
| First page GET | — | — | — | 1 | 1 each |
| Remaining nine requests | — | — | — | — | — |

Each worker serves two independent sessions. The first worker serves Ada
then Lin. The second serves Lin then Ada. The identity provider uses a
test header to distinguish the two. Each redirect must lead to the correct
user's result. The provider and table execute fresh application logic.

| Request in one session | Status | Identify | Read table | Send |
| --- | ---: | ---: | ---: | ---: |
| Open page | 200 | 1 | 1 | 0 |
| Submit without a required note | 400 | 1 | 1 | 0 |
| Correct the note and submit | 303 | 1 | 0 | 1 |
| Follow redirect | 200 | 1 | 1 | 0 |
| Request the table fragment | 200 | 1 | 1 | 0 |

Across both generations that is 20 identity checks, 16 reads and four
writes. The rejected submission re-renders the table. A check that
expected no application calls on a binding error would miss this distinction.

## Measurement boundaries

- A CPython audit hook installed in the disposable package initializer
  counts `open` events for `board.py`. This measures worker entry source
  opens. It excludes the initializer, dependencies, OS cache activity and
  the separate Rust supervisor. The [supervisor](../crates/hug-cli/src/reload.rs)
  periodically compares source bytes even when metadata is stable. On
  Windows the [watcher](../crates/hug-cli/src/reload/watch.rs) can also
  reread a small entry file on every poll.
- The fixture enables the built-in native profiler inside the development
  worker. It counts completion markers for the [route planning pass](../crates/hug-python/src/lib.rs)
  and [router construction](../crates/hug-python/src/web.rs). These markers
  count the instrumented startup sites. They cannot detect work at an
  uninstrumented site. The tests do not change the installed runtime.
- The form counter observes `prepare_form`. Signature counters cover only
  the named reader and writer. The existing reset and focus case allows
  a second writer inspection to validate field names. Dynamically replaced
  callables, interrupted imports and failed planning are outside this case.
- This is an operation-count check. The profiler, audit hook and event
  logging add overhead. Do not use the test duration for latency claims.

## Reproduction

With the development wheel installed, run from the checkout.

```sh
python -IB -m unittest discover -s tests -p test_page_plans.py -v
python -IB -m unittest discover -s tests -p test_reload_plans.py -v
```

On 2026-12-25, all four tests passed in each isolated Linux x86-64
environment with CPython 3.11.15, 3.12.16, 3.14.10 and 3.15.2.
The shared Hug 3.0.0a2 development wheel had SHA-256
`81373057d0475d2558e6034e8d77bec4a9e09d109f5dcdac7274280642ee6c12`.
CPython 3.13, macOS and Windows were not exercised here.

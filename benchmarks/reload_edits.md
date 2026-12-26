# Availability after irregular development saves

How often does the client see a previous answer, an unavailable worker or
a dropped connection between saving Python and receiving the new answer?
The [earlier shipping benchmark](reload.md) made back-to-back edits. They
could align with the supervisor's watch interval. This trial varies the
delay before each save and checks an application with persisted data.

## Linux results

**Every save exposed a temporary HTTP 503 to this client.** All 200 saves
eventually served the new version. The shipping p95 met HOPE 315's
250 ms stretch target on this workstation. The board is an additional
application check. All 25 saved records remained identical.

| Application | Edits | p50 / p95 / p99 to new answer, ms | Previous replies | 503 replies |
| --- | ---: | ---: | ---: | ---: |
| Shipping | 100 | 53.93 / 70.10 / 75.27 | 423 | 592 |
| Board | 100 | 62.83 / 80.39 / 81.46 | 398 | 648 |

The [ordered probes](results/linux-reload-edits-desktop67.json.gz) show
no refusals, resets, timeouts or unexpected responses. Within each save
the client saw no previous answer after its first 503. The median span
between completing the first and last 503 was 26.19 ms on shipping and
26.69 ms on the board. Those spans describe the observed replies only.
The [older handoff review](../research/reload-availability.md) used a
different cadence and build. Comparing its p95 directly with this one
cannot isolate a regression.

The desktop67 Linux x86-64 development wheel had SHA-256
`d39a624f9d9b2dc0843668c43e86c2c4461c1d450ed9468ce0f21f1e64e9db17`.
The client, supervisor and worker used logical CPUs 4, 5, 20 and 21 on
an AMD Ryzen AI Max+ 395 running Fedora Linux, glibc 2.44 and CPython
3.12.16. Projects used Btrfs and warm filesystem caches. Other work
continued on the host. One-minute load averages were 6.33 before shipping
and 5.60 before the board. Repeat on a dedicated host for release claims.

## Method

The [driver](reload_edits.py) uses the installed `hug dev app.py`, the
[shipping benchmark's supervisor and client](reload.py) and two temporary
projects. Run the projects separately with the same sequence of pauses.
The default seed 315 selects 100 integer delays from 20 to 220 ms inclusive.
Wait after the preceding verified response, then stage a replacement with
the original byte length and modification time. Start the monotonic clock
immediately before the atomic rename. The time spent waiting and preparing
the file is excluded.

* **Shipping.** Alternate the `international` default. Probe with
  `POST /calculate-shipping` and `{"weight":10}` to obtain 45 or 12.5.
  This calculation is side-effect free. Never repeat a write to measure
  availability.
* **Board.** Before starting the supervisor, seed 25 messages through
  the [board's](../examples/board/board.py) Python writer. Alternate the
  main heading between `Town board` and `Post board`. Each `GET /` must
  return the expected heading, form controls and the 20 newest messages
  in order. Reject a page containing the private email. Compare the
  persisted SQLite row IDs, collection names and complete serialized
  records by digest before and after the run. No writes are submitted
  during the saves.

Use a fresh HTTP connection per probe. After a previous answer, 503,
refusal, reset or timeout, wait 5 ms before probing again. Record each
observation at completion in nanoseconds since the save. A 500 ms socket
timeout bounds individual operations. The client checks the 10-second
edit deadline after each probe. A malformed reply, unexpected status,
deadline or supervisor exit stops the edits and suppresses timing
percentiles to avoid accepting an older version on a later save.

Counts describe this client and polling cadence. Multiplying a count by
5 ms would ignore the request duration and unobserved transitions.
A previous answer after saving can precede change detection. The probes
cannot determine the exact time the retiring worker stopped accepting
requests or predict what fraction of other users would see a 503.

## Reproduce

Install the local release wheel by path into an otherwise empty virtual
environment. The driver uses only Python's standard library and the
installed application. Add `--samples 2` for a short correctness check.

```sh
mkdir -p target/reload-tmp
export TMPDIR="$PWD/target/reload-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/reload_edits.py edits.json.gz
python -IB -m unittest discover -s benchmarks -p test_reload_edits.py
```

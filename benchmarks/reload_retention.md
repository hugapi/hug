# What remains after a hundred development saves?

**All 200 saves replaced the worker and returned the new answer.** No
prior worker survived its replacement checkpoint. Every snapshot showed
one supervisor thread, two worker threads and 11 file descriptors per
process. All four supervisors shut down cleanly. The 25 board records
remained unchanged. Each save also produced at least one HTTP 503 during
handoff, 685 responses on shipping and 686 on the board.

| Application | Run | Supervisor private KiB, start → cooldown | Worker private KiB, start → cooldown | Largest sampled tree RSS, KiB | Total CPU, s |
| --- | --- | ---: | ---: | ---: | ---: |
| Shipping | 100 edits | 5,924 → 5,976 | 10,584 → 10,584 | 25,968 | 3.674 |
| Shipping | No edits | 6,056 → 6,056 | 10,584 → 10,588 | 26,108 | 0.100 |
| Board | 100 edits | 6,132 → 6,260 | 11,316 → 11,312 | 28,656 | 4.070 |
| Board | No edits | 6,092 → 6,092 | 11,308 → 11,660 | 28,784 | 0.211 |

The shipping supervisor's private memory stayed at its final value from
save 8 onward. The board supervisor reached that point at save 70.
Worker endpoints on edit runs describe different processes. The
supervisors accounted for about 0.14 s and 0.12 s of CPU at cooldown.
They had already waited for 3.49 s and 3.89 s of retired workers' CPU,
respectively. Repeated worker startup and shutdown belong in the cost
of a save even when no worker is left behind.

The no-edit board worker retained 352 KiB more private memory after
100 additional GETs. Each probe opens a new connection without sending
a session cookie. [Session creation](../crates/hug-python/src/web.rs)
can retain a distinct session per GET for up to 30 minutes, with a
512-session limit. Five seconds of quiet does not expire those sessions.
Compare cookie reuse with independent visitors before attributing this
growth to another source.

## Method

This [diagnostic driver](reload_retention.py) reuses the
[irregular-save trial](reload_edits.md). It runs an installed `hug dev app.py`
with alternating shipping defaults, then with alternating board headings.
Each 100-save run uses the same seeded delays and same-size, same-mtime
atomic replacements. Probes retry only the known side-effect-free shipping
calculation or board GET. The board must still display the newest 20 rows in
order without private email, and all 25 stored records must remain unchanged.

After the first verified response, after every verified change, then after
five seconds without requests, inspect Linux procfs. Require one child, no
grandchildren, a different worker after each save and the previous worker
gone. Identify a process by PID and start tick, including at shutdown.
A separate fresh no-edit process per app receives one probe at each prior
successful checkpoint offset. Its worker must remain the same throughout.
These controls approximate elapsed time and count of successful probes.
They receive fewer total requests because they do not probe during handoff.

* Each process's RSS, proportional set size and private clean plus dirty
  pages come from `smaps_rollup`. The largest sampled tree RSS sums the
  supervisor and worker at each checkpoint, counting shared pages twice.
  Sampling after a correct response misses transient peaks during replacement.
* Total CPU is the change in the driver's `RUSAGE_CHILDREN` user plus
  system time across supervisor startup through shutdown, including its
  waited workers. Board seeding, the client and sampling are outside this
  counter. The supervisor's `/proc/PID/stat` fields 14–17 distinguish its
  own CPU from reaped child CPU in 10 ms ticks on this host. Live worker
  CPU is recorded separately. Short-lived workers round unevenly, so
  summing individual workers' live ticks would undercount.
* Monitoring can perturb latency. Use the separate availability trial
  for time to the next correct answer. One run per app and control on a
  shared machine cannot establish a leak, a long-term bound or release
  performance.

## Reproduction

Install the frozen Linux x86-64 Hug wheel at `70157f9e` into a fresh
CPython 3.12.16 environment. SHA-256
`910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d`.
The trial used Fedora Linux, glibc 2.44, Btrfs and four logical CPUs
on a Ryzen AI Max+ 395. The driver needs no third-party client packages.
Adjust affinity as needed. Use `--samples 2` for a short run.

```sh
mkdir -p target/reload-tmp
export TMPDIR="$PWD/target/reload-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/reload_retention.py report.json.gz
python -IB -m unittest discover -s benchmarks -p test_reload_retention.py
```

The offline tests audit [archived samples](results/linux-reload-retention-70157f9e.json.gz)
without launching a worker. Each run retains the process counters,
identity, checkpoint offsets, probe results and clean-exit check.

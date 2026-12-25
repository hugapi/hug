# What does an idle development server cost?

Use this Linux check alongside the [save-to-response benchmark](reload.md).
It measures the Rust supervisor while a developer pauses between edits.
Run with a virtual environment containing the installed wheel. The same
environment supplies the executable and worker interpreter.

```sh
python -I benchmarks/watch.py
python -I benchmarks/watch.py --seconds 30 > watch.json
```

Each scenario creates a temporary app importing a flat set of local
modules. Every module contains a comment with the indicated number of
ASCII padding bytes, plus a hash sign and a newline. The driver waits
for the loopback URL or the expected 16 MiB limit diagnostic, waits
another 400 ms, then samples without sending traffic or changing files.
It stops the supervisor before creating the next project.

- CPU is the change in the supervisor's user and system clock ticks
  from Linux `/proc/PID/stat`, as a percentage of one logical core.
  Results near zero can fall below clock resolution.
- Logical MiB/s and read calls/s use `rchar` and `syscr` from
  `/proc/PID/io`. They include cached reads. Physical disk traffic
  and metadata calls such as `stat` require separate measurement.
- The worker, project generation, startup and shutdown are outside
  the samples. Keep the wheel, interpreter, filesystem, test duration
  and host load comparable across runs. Use long samples spanning
  multiple full rescans and repeat before drawing conclusions.

## Local observation

One five-second sample per graph on 2026-12-25 UTC, Linux x86-64
7.3.8, glibc 2.44, CPython 3.12.16, tmpfs and a development build of
Hug 3.0.0a2. Executable SHA-256 was
`752da8edaea22d2b3dd5f8e084d741ce98302f6f6738732fd06a6da301650fe2`.

| Imports | Padding per module | State | CPU | Logical MiB/s | Read calls/s |
| ---: | ---: | --- | ---: | ---: | ---: |
| 0 | 0 | Serving | 0.0% | 0.00 | 2 |
| 40 | 8,000 | Serving | 0.4% | 0.31 | 82 |
| 400 | 8,000 | Serving | 2.8% | 3.06 | 802 |
| 400 | 39,000 | Serving | 3.2% | 14.88 | 1,202 |
| 400 | 43,000 | Over limit | 1.4% | 32.00 | 2,346 |

At this revision normal operation polled metadata every 40 ms and
compared contents about once a second to catch edits with identical
timestamps and sizes. The rejected graph retried after 500 ms, which
explains its higher read rate. These observations do not predict
Windows, network filesystem or real application performance.

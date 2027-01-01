# Warm shipping form submissions

This [HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md)
workload submits an HTML form to one installed Hug worker over loopback.
It uses the same fixed-rate scheduler as the [JSON benchmark](http.md).
For browser layout and keyboard interaction, use the [keyboard benchmark](keyboard.md).

## Run on Linux

Use a fresh CPython 3.12 virtual environment and a release wheel. From the
repository root, install the client dependencies and run a short check.

```sh
python -m pip install --only-binary=:all: wheelhouse/hug*-3*.whl \
  aiohttp==3.14.5 psutil==7.2.2
python -I -B benchmarks/form.py --repeat 1 --warmup 1 --seconds 1 --rate 100 --burst 30 > smoke.json
```

Once the smoke check passes, use an idle machine for the sustained run.

```sh
python -I -B benchmarks/form.py > form.json
```

The default run takes about six minutes. Preserve the report with the
checkout revision, release wheel digest and host load. The report includes
command options, installed package versions, CPU and affinity, available
Linux cgroup limits and hashes of the fixture, executable, installed Hug
modules, harness and scheduler.

## What counts as a correct submission

Each repeat launches `hug ui --no-open calculate_shipping` in a temporary
directory with the [unmodified shipping example](../examples/shipping/file.py).
An initial GET must return the form, a session cookie and one CSRF token.
A POST without the token must return 403. A valid domestic submission must
return 12.5. A failed setup check stops the run.

Eight client tasks share one session and its token. Each sends the same
URL-encoded form with weight 10, International checked and the hidden token.
The client supplies the loopback Origin, accepts cookies from that IP
literal and never follows redirects. It uses HTTP/1.1 keep-alive, identity
encoding and a three-second timeout. Every timed success requires a complete
200 HTML response with exactly one result element containing 45.0. The
report excludes cookie and token values.

This includes session lookup, CSRF verification, input conversion, calling
the Python function, rendering, transport and the client's response check.
Setup, browser work and acquiring additional sessions are outside the timed
path. A shared-session run does not measure many independent users.

## Read the report

Each of five fresh runs has four entries under `runs`.

- `warm` schedules 10 seconds at 1,000 submissions per second.
- `fixed` continues at the same rate for 60 seconds. Check `outcomes`
  for 60,000 successes and zero errors, timeouts or dropped tickets.
  Compare `total.p99_ms` to the 5 ms stretch target. This clock starts
  at each intended send time and includes waiting for a client slot.
- `burst` sends 10,000 more submissions with up to eight in flight.
  Each completion frees a slot immediately. This measures throughput
  under a different load pattern.
- `recovery` must be `ok`. It checks a domestic quote of 12.5 again
  through the same session after the burst.

Each load phase retains raw `samples` in ticket order. Entries are
`[dispatch_delay_ns, request_ns, outcome]` or null for an unsent ticket.
Only successes contribute to percentile summaries. Check failures before
interpreting timings. Report failed rates and vary `--rate` and
`--connections` to identify backlog. The scheduler can occupy a CPU core,
and client and server share the machine. See the [scheduler notes](http.md)
for the resource counters and limits of a throughput claim.

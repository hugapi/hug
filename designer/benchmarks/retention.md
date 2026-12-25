# Periodic editing and idle retention

Use the [installed pair](../tools/README.md) with the [Chromium setup](browser.md)
on Linux with readable procfs. This complements the [sustained workload](session.md).
It keeps one editor server and one browser context with its main tab alive
while a second tab repeatedly opens and closes. The fixture contains 100
Python modules, a shipping form and a second function with one parameter.
The import markers and deliberately failing shipping handler guard against
accidental execution. Nothing is saved or run.

```sh
python -IB designer/benchmarks/retention.py > smoke.jsonl
python -IB designer/benchmarks/retention.py --fields 200 --cycles 120 --interval 60 --collect 5 > retention.jsonl
```

Each cycle edits the Weight label, moves focus with Tab, uses Undo, Redo
and Undo to return to the initial state, then navigates to the short form
and back. It opens the same project in a second tab, selects shipping
there, closes that tab and returns focus to the first. The driver checks
the visible inspector, Layers and selected preview after each history
change and checks every field after navigation. Only one tab can remain.
A script error, nonlocal request, unexpected open or preview count, or
changed project fingerprint fails the run.

The first memory sample requests renderer garbage collection. Each cycle
samples again after closing the extra tab and after waiting out the rest
of the interval. The latter requests garbage collection every fifth cycle
and on the final cycle. A negative `idle_budget_ns` signals an overrun.
The interval includes automation, verification and active editing, so the
actual idle time is shorter. Observe the same document state at fixed
checkpoints. A single transient high value cannot diagnose retention.
Linux RSS sums can count shared pages several times. The JavaScript heap,
listener and document counts refer to the primary renderer.

Use a private local output directory and preserve the complete JSON Lines
stream. Its first two records capture the installation, driver and initial
state. The following records report cycle timing, cumulative operation
counts and memory. A final `{"complete": true}` is required before treating
the intended duration as observed. A short smoke check or interrupted run
cannot establish multi-hour stability.

## Observing shared memory

On Linux, a second process can measure proportional set size (PSS)
during idle periods without changing the editor or driving the browser.
Run both commands in the same checkout, using the same Python executable.
Use a private working directory for reports and choose CPU affinity for
each process before starting it. Run this example in place of the second
command above.

```sh
python -IB designer/benchmarks/retention.py --fields 200 --cycles 120 --interval 60 --collect 5 > "$RUN/retention.jsonl" &
trial=$!
sleep 30
python -IB designer/benchmarks/pss.py "$trial" --samples 119 --interval 60 > "$RUN/pss.jsonl"
wait "$trial"
```

[The sampler](pss.py) accepts the PID of this checkout's retention driver
and checks its owner, interpreter, command and start time before and after
each sample. It follows the driver's child processes, checking ownership
and parentage, and groups the editor and Chromium executables separately.
The Python and Playwright drivers are excluded. Each line contains only
metadata or aggregate counts and sizes. The elapsed seconds refer to the
start of the driver process, including startup time.

Add `--roles` to the sampler command to break down Chromium memory by
process role. The sampler reads the role flag only for verified Chromium
descendants, including when Chromium has packed its arguments into one
string. It reports a fixed label for the browser, renderer, GPU, utility
or zygote group and uses `other` for unrecognized roles. No arguments,
paths or process IDs appear in the report. Check that the groups sum to
the aggregate on each sample. Keep a late-starting observation separate
from the earlier record. A role label cannot explain an allocation's cause.

Linux `smaps_rollup` reports each process's resident memory and its
proportional share of shared mappings. The anonymous and file columns
break down PSS. Other mappings such as shared memory contribute to the
total. Private memory sums clean and dirty private pages. Convert KiB to
MiB by dividing by 1,024. The kernel reads are sequential, so short-lived
processes and allocations can be missed. Other users of the same mapped
files can affect PSS. Treat skipped processes or missing editor and
browser counts as incomplete observations. Check both completion records
and sample counts independently. Keep kernel access controls in place.

The [renderer controls](renderer.md) separately compare local parsing,
loopback requests, iframe replacement, collection, an extra observer and
a standalone browser without a debugging connection. Their accelerated
replay excludes the editor UI. Treat it as an instrumentation check.

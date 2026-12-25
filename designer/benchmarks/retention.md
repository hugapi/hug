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

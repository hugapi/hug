# How soon does a saved edit take effect?

[HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md)
sets a stretch target of 250 ms at p95 from an atomic source save to the
first complete response proving the new default. The reload harness uses
the installed `hug dev` supervisor, a disposable project and one local
client. It needs only Python's standard library and the installed Hug wheel.

## Reproduce

Use a fresh virtual environment containing a [release wheel](../packaging/README.md).
Run from the repository root. The short run checks setup. The second
command performs 100 saves.

```sh
python -I benchmarks/reload.py --samples 4 > reload-smoke.json
python -I benchmarks/reload.py > reload.json
```

Keep the JSON, checkout revision and wheel digest together. The report
includes the command, request, Python and installed package versions,
platform, CPU, available affinity and local cgroup limits, plus hashes of
the executable, harness, fixture and both generated sources. Installers may
omit the wheel digest. Record the filesystem used by Python's temporary
directory, other system load and any resource limits outside the process.
Use an idle machine for comparisons and keep the polling interval fixed.

## One run

1. Copy the [shipping function](../examples/shipping/file.py) into
   `app.py` with `import hug` and a `@hug.post("/calculate-shipping")`
   registration. Start `hug dev app.py` once. Check the initial response
   with the domestic default. Startup and this first request are untimed.
2. Write the next version beside the app. Alternate `international`
   between true and false. Pad the shorter literal with a space and
   preserve the source mtime. This exercises edits that leave both file
   size and timestamp unchanged.
3. Start the monotonic timer immediately before replacing `app.py` atomically.
   Send `POST /calculate-shipping` with `{"weight":10}` at the original
   loopback address, using a fresh HTTP connection per probe. Omitting
   `international` forces the selected default to determine the answer.
4. Stop the timer only after reading the complete body and verifying status
   200, JSON content type and the expected JSON number. The international
   answer is 45 and the domestic answer is 12.5. Begin preparing the next
   edit immediately after success.

The client waits 5 ms between unsuccessful attempts. Use `--poll-ms` for
sensitivity checks. The observed duration includes file replacement,
supervision, worker drain and launch, port availability, client polling,
HTTP and response verification. The write to the staging file is excluded.
These back-to-back edits can align with the supervisor's watch cycle.
This exercise measures the development loop on a warm filesystem.

## Read the report

Check `completed_saves` against `options.samples`. The `samples` array retains
the intended default, expected answer, elapsed nanoseconds, result and
probe counts for each attempted save. The top-level `probes` combines
counts across all attempts.

| Probe | Meaning |
| --- | --- |
| `correct` | First response confirming the new default |
| `previous` | The old worker's valid answer, counted as stale |
| `refused`, `reset`, `timeout`, `http_503` | Separate availability failures during the transition |
| Other outcomes | Unexpected status, response or transport failure |

Each connection has a 500 ms timeout. A ten-second deadline checked after
each probe, an unexpected response or an exited supervisor stops the
sequence. The harness writes the partial report, omits percentiles and
exits 1. Continuing after a failed edit could let the previous value count
as a later success. Setup errors such as a failed initial request abort
before collecting samples.

For complete runs, `summary` contains nearest-rank percentiles in
milliseconds. p50 needs at least 2 saves, p95 needs 20 and p99 needs 100.
Compare the target with `summary.p95_ms` and report availability failures
alongside it. Probe counts depend on the client interval and cannot
establish an outage duration or server throughput.

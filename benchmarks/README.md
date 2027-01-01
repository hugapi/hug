# Fresh CLI comparison

[HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md)
asks how long it takes to get a correct result from an ordinary Python function.
This experiment measures one international [shipping quote](../examples/shipping/file.py)
per process. See [the startup harness](../BENCHMARKS.md) for help, inspection and UI.

## Reproduce

Use a clean CPython 3.12 virtual environment, a release wheel built per
[the packaging instructions](../packaging/README.md) and an idle host. The
following shell commands assume a single local Hug wheel in wheelhouse.

```sh
python -m pip install --only-binary=:all: wheelhouse/hug*-3*.whl \
  typer==0.29.5 annotated-doc==0.0.7 annotated-types==0.8.0 \
  markdown-it-py==4.4.0 mdurl==0.1.2 pydantic==2.14.4 pydantic-core==2.50.5 \
  pygments==2.21.1 rich==15.0.0 shellingham==1.5.4 \
  typing-extensions==4.16.0 typing-inspection==0.4.5
python -I benchmarks/compare.py --repeat 5 --samples 100 > cli.json
```

Use `--repeat 1 --samples 2` for a quick correctness check. Archive the
full JSON with the checkout revision and wheel hash. The report records
package versions, Python, platform, CPU, affinity where available, local
cgroup v2 limits on Linux, exact argument vectors and raw launches in
execution order. A null limit means unavailable. Parent cgroups and other
workloads can further constrain a run.

## What each path does

| Command in its own temporary directory | Work included |
| --- | --- |
| `hug run calculate_shipping 10 --international` | Native discovery by name in one file, Python worker, argument binding, function and result formatting |
| `python cli.py 10 --international` with Typer | Python startup, imports, Typer command construction and parsing, function and print |
| `python cli.py 10 --international` without a framework | Python startup, import, minimal positional parsing, function and print |

All three import or load the same unmodified function using the same
interpreter. The Typer adapter uses `functools.wraps` to preserve its signature
and prints the returned float. Typer already knows which function to call.
Hug discovers it each time. Each framework keeps its standard import and
bytecode behavior. The plain script is a cost control with no general
validation. A second control measures the mean of 10,000 in-process calls
with typed constants, including loop overhead and excluding I/O.

Before timing, the harness checks that both frameworks report a bad weight,
exit with status 2 and leave a call marker absent. Only this probe modifies
the function. Every command then has to print 12.5 by default and 45.0 with
the flag. The measured case requires exactly `45.0` and a newline on stdout,
empty stderr and zero exit status. A failure or timeout aborts the run.

The filesystem is warm. One command runs at a time with captured pipes,
no interactive terminal and no persistent worker. Candidate order rotates
each sample and reverses on alternate repeats. The monotonic wall timer
includes process creation, output collection and exit. CPU time on POSIX
is the delta of child user and system time. Percentiles use nearest ranks
per repeat. The harness omits p99 below 100 samples. This measures startup
latency only. Peak process-tree memory, throughput and cold filesystem
performance require separate measurements.

## Preliminary workstation measurements

Five repeats of 100 launches per command on an AMD Ryzen AI Max+ 395
running Fedora Linux x86-64, CPython 3.12.16 and the dependencies above.
The local cgroup reported no CPU or memory cap. The workstation was shared
with ongoing development, without CPU isolation. The development wheel
used Rust 1.100.0 in release mode and had SHA-256
`b3faf8292b83575305ec35f8cf519d8b97a6e8ce030079f229387b6929035202`.
All 1,500 timed launches passed their output checks.

Each command column shows p50 / p95 / p99 wall time in milliseconds.
The final column is the separate mean cost of an in-process call.

| Repeat | Hug | Typer | Script | Direct (ns) |
| --- | --- | --- | --- | ---: |
| 1 | 24.12 / 29.52 / 30.28 | 96.56 / 105.82 / 120.24 | 8.70 / 10.28 / 10.92 | 52.3 |
| 2 | 26.62 / 30.24 / 31.30 | 106.32 / 117.15 / 120.98 | 8.78 / 9.97 / 10.60 | 41.2 |
| 3 | 26.47 / 34.34 / 49.29 | 103.76 / 145.84 / 153.81 | 8.81 / 10.60 / 16.00 | 48.9 |
| 4 | 26.60 / 33.17 / 41.72 | 107.73 / 141.14 / 167.29 | 8.70 / 10.86 / 14.08 | 53.9 |
| 5 | 26.59 / 30.74 / 33.69 | 108.60 / 129.07 / 133.96 | 8.65 / 10.20 / 10.56 | 42.0 |

The highest observed Hug p95 here was 34.34 ms. The spread between repeats
is a reason to rerun on a dedicated reference machine before drawing broader
conclusions.

# Measuring Hug 3

Follow [HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md).
Measure installed release artifacts. Separate fresh process launch on a
warm filesystem from cold filesystem and warm request samples. Include
worker startup. Fail a run on an incorrect answer. Record hardware, Python,
build, command, worker count and raw samples. Do not infer throughput from
a microbenchmark. No comparative claims until equivalent workloads pass.

## Initial shipping run

Run `python benchmarks/startup.py > startup.json` with the release wheel
installed into the active virtual environment. The harness times fresh
processes, reads stdout and checks the selected identity and actual result.
Each UI pair uses one new worker, a real loopback session, GET and POST.
The browser process is excluded. Process exit is included for help, inspection
and run. Inspection uses 100 Python files, each 100 lines. The other commands
run beside the single shipping file.

[First local samples](benchmarks/results/linux-shipping-alpha1.json) on
AMD Ryzen AI Max+ 395, Fedora Linux x86_64, CPython 3.12.16 and Rust 1.100.0.
Release wheel SHA-256 `6da6ebce17976b7f75a38b13a782a7ad7875a87fb39e39dee822518cca069b15`.

| Task | p95 over 100 launches |
| --- | ---: |
| Native help | 1.62 ms |
| Inspect | 8.69 ms |
| CLI quote | 29.19 ms |
| First form | 25.63 ms |
| Launch through first quote | 26.08 ms |

This is one workstation run with warm filesystem caches. There was no CPU
isolation or peer comparison. It cannot establish production performance.

## Fresh command comparison

[Method and results](benchmarks/README.md) · [Raw launches](benchmarks/results/linux-cli-alpha1.json)
with the local environment path replaced by `<venv>`. The 500 launches
per tool measure a single international shipping quote including process
startup. They do not measure server throughput or developer productivity.

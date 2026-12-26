# Independent execution timing · 26 December 2026

One two-line typed greeting returned `Hello Ada` across the local CLI,
a private worker with matching source, and a client with no local
application file. The same source also built an offline Lambda plan.
Everything ran on one workstation using a disposable directory. No AWS
identity, account, deployment or network service was involved.

## Results

A fresh CLI client took 42.40 ms at the median with the selected worker,
compared with 29.50 ms locally. A client that already had the operation
description completed the same socket call in 96.80 µs at the median.
Reusing a client avoids repeated launch and discovery work. Plain Python
remains cheaper when the operation already lives in the caller's process.

| Fresh process | Samples | Median ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Handwritten Python script | 100 | 6.81 | 7.40 | 7.81 |
| Local Hug CLI | 100 | 29.50 | 32.64 | 34.93 |
| Start private worker to readiness | 100 | 35.47 | 38.33 | 40.05 |
| CLI with source and selected worker | 100 | 42.40 | 45.42 | 47.67 |
| CLI without client source | 100 | 39.74 | 43.20 | 47.77 |
| Offline Lambda plan | 100 | 127.26 | 133.54 | 143.92 |

Worker readiness is a separate cost. The CLI numbers assume a listening
worker. Percentiles use pooled nearest ranks and the median averages the
two central observations. With 100 observations, the p99 is sensitive to
individual outliers.

| Running process | Samples | Median µs | p95 µs | p99 µs |
| --- | ---: | ---: | ---: | ---: |
| Direct Python call | 5,000 | 0.27 | 0.34 | 0.39 |
| Reused client, new socket per call | 5,000 | 96.80 | 112.98 | 158.05 |

All correctness checks passed. All 100 package plans reported the same
1,815,600-byte ZIP with SHA-256
`ae242c3b9343685c4c8b5dd1e63fe2554134a244a8f9e9f1c76cb67daacce50c`.

### Medians by group

| Case | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Script ms | 6.73 | 6.87 | 6.74 | 6.90 | 7.13 |
| Local ms | 28.89 | 29.58 | 29.24 | 29.44 | 30.14 |
| Start worker ms | 35.05 | 35.48 | 35.16 | 35.36 | 36.54 |
| Socket ms | 42.07 | 42.85 | 41.97 | 42.21 | 43.22 |
| Without source ms | 39.56 | 40.59 | 39.47 | 39.47 | 40.81 |
| Plan ms | 126.51 | 127.81 | 127.08 | 127.09 | 129.75 |
| Reused client µs | 62.30 | 98.82 | 97.05 | 96.31 | 99.54 |
| Direct µs | 0.13 | 0.30 | 0.26 | 0.27 | 0.28 |

## Scope

Follow [HOPE 315](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-315--Performance.md)
for the broader release exercises. These are sequential development
observations from a shared machine with uncontrolled background load.
They cover the greeting. The shipping scorecard and capacity at load remain separate.
The filesystem was warm. No CPU-time or peak-memory data was collected.

- Linux 7.3.8-300.fc45.x86_64, glibc 2.44, CPython 3.12.16, AMD Ryzen AI
  Max+ 395. Driver and children shared logical CPUs 4, 5, 20 and 21 on
  two physical cores. No other process was pinned by this exercise.
- Installed Hug 3.0.0a2 development wheel, protocol 28, SHA-256
  `b4179cbac15a1cee31e4694d0f09ea1d0337ffeebebf9890481091c23d84600a`.
  These observations predate final integration.
- Each group covers 20 launches of each fresh case. A new worker starts
  per iteration. Readiness timing ends when its first line is read.
  That worker receives one fresh command with source and one without,
  in alternating and rotating order along with the three other commands.
  Both client paths include discovery, invocation, printing and process
  exit. The first client also pays for loading the function in the worker.
- The Python script control imports by a known path and prints the
  function result. It omits discovery, argument conversion and validation.
  All CLI timings include process startup and captured output.
- Once per group the harness connects to the last worker, reuses its
  description and submits 20 warm-up calls followed by 1,000 measurements.
  Each call opens a fresh Unix socket. It includes local binding, request
  framing, remote checking and execution, reply handling and projection.
  The client calls a private test seam. The direct Python control only
  calls the imported function. Its short timing includes timer overhead.
- The plan measures launching the offline CLI, discovering the target,
  preparing and compressing the package in memory, hashing and writing
  the report to a pipe. It excludes ZIP file output and cloud operations.
  See [the separate RIE experiment](lambda-package.md) for emulator timings.

## Repeat

Set `D` to the absolute virtual environment directory containing this
wheel. The shell command clears inherited configuration for the driver.
Use a comparable affinity mask on a different machine. The script checks
every result before reporting percentiles.

```bash
env -i LANG=C.UTF-8 PATH="$D/bin:/usr/bin:/bin" HUG_PYTHON="$D/bin/python" AWS_EC2_METADATA_DISABLED=true taskset -c 4,5,20,21 "$D/bin/python" -IB - <<'PY'
import argparse, json, os, select, statistics, subprocess, sys, tempfile, time
from collections import defaultdict
from pathlib import Path
from hug import _destination, _native

python = sys.executable
hug = str(Path(python).with_name('hug'))
runs = defaultdict(list)
digest = None
def one(args, cwd):
    start = time.perf_counter_ns()
    result = subprocess.run(args, cwd=cwd, capture_output=True, timeout=10, check=True)
    return (time.perf_counter_ns() - start) / 1e6, result.stdout

with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    root = Path(tmp)
    empty = root / 'client'
    empty.mkdir()
    endpoint = root / 'g.sock'
    source = root / 'file.py'
    source.write_text('def greeting(name: str):\n    return f"Hello {name}"\n')
    sys.path.insert(0, tmp)
    from file import greeting

    run = [hug, 'run', 'greeting', 'Ada']
    remote = [*run, '--on', str(endpoint)]
    cases = [
        ('script', [python, '-B', '-c', 'from file import greeting; print(greeting("Ada"))'], root),
        ('local', run, root),
        ('socket', remote, root),
        ('source-free', [*remote, '--remote-only'], empty),
        ('package', [hug, 'deploy', 'greeting', '--aws', '--plan'], root),
    ]
    for block in range(5):
        samples = defaultdict(list)
        for i in range(20):
            start = time.perf_counter_ns()
            with subprocess.Popen([hug, 'serve', 'greeting', '--socket', endpoint],
                                  cwd=root, stdout=subprocess.PIPE) as child:
                try:
                    assert select.select([child.stdout], [], [], 10)[0]
                    assert child.stdout.readline().startswith(b'Serving greeting')
                    samples['serve'].append((time.perf_counter_ns()-start)/1e6)
                    for key, args, cwd in (cases if i % 2 else reversed(cases)):
                        ms, out = one(args, cwd)
                        if key == 'package':
                            plan = json.loads(out)
                            assert plan['offline'] and plan['artifact']['operation']=='greeting'
                            artifact = plan['artifact']
                            if digest is None:
                                digest = artifact['sha256']
                                print('ZIP', artifact['size'], digest)
                            assert digest == artifact['sha256']
                        else:
                            assert out == b'Hello Ada\n', out
                        samples[key].append(ms)
                    cases.append(cases.pop(0))
                    if i == 19:
                        opts = argparse.Namespace(on=endpoint, aws=False, remote_only=True,
                            profile=None, account=None, region=None, function=None)
                        plan, _, _ = _destination.connect(opts, 'greeting')
                        for n in range(1020):
                            start = time.perf_counter_ns()
                            result = _native.invoke_json(plan, '{"name":"Ada"}')
                            ms = (time.perf_counter_ns()-start)/1e6
                            assert json.loads(result) == {'status':'ok','value':'Hello Ada'}
                            if n >= 20:
                                samples['reuse'].append(ms)
                            start = time.perf_counter_ns()
                            reply = greeting('Ada')
                            ms = (time.perf_counter_ns()-start)/1e6
                            assert reply == 'Hello Ada'
                            if n >= 20:
                                samples['direct'].append(ms)
                finally:
                    child.terminate()
                    child.wait(timeout=10)
                    endpoint.unlink(missing_ok=True)
        print(block, {k:round(statistics.median(v),6) for k,v in samples.items()}, flush=True)
        for k, v in samples.items():
            runs[k].extend(v)
    for k, v in runs.items():
        print(k, len(v), statistics.median(v), *(sorted(v)[len(v)*q//100-1] for q in (95,99)))
PY
```

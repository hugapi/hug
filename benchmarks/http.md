# HTTP shipping comparison

How long does it take to start serving a Python function and to get a
correct quote under load? This covers the JSON shipping case in HOPE 315
and the external server comparison in HOPE 323. It measures one application
worker per candidate and includes the Python handler in every valid request.

## Reproduce on Linux

Use an idle machine and a fresh CPython 3.12 virtual environment with the
[release wheel](../packaging/README.md). Run from the repository root.

```sh
python -m pip install --only-binary=:all: wheelhouse/hug*-3*.whl \
  fastapi==0.168.4 uvicorn==0.58.0 granian==2.8.10 httptools==0.9.0 \
  aiohttp==3.14.5 psutil==7.2.2 pydantic==2.14.4 pydantic-core==2.50.5 \
  starlette==1.11.2 annotated-doc==0.0.7 annotated-types==0.8.0 \
  anyio==4.16.0 attrs==26.1.0 click==8.5.1 frozenlist==1.8.0 \
  h11==0.16.0 idna==3.22 multidict==7.3.0 opentelemetry-api==1.46.2 \
  propcache==0.5.4 typing-extensions==4.16.0 typing-inspection==0.4.5 \
  yarl==1.25.1 aiohappyeyeballs==2.7.1 aiosignal==1.4.0
python -I benchmarks/http.py --launches 3 --repeat 3 --warmup 1 --seconds 2 --burst 1000 > smoke.json
python -I benchmarks/http.py > shipping.json
```

The first command after installation checks the setup. Allow over twenty
minutes for the second run. Archive the JSON alongside the exact checkout
revision, wheel digest and machine configuration. The report captures the
installed versions, CPU, affinity, local Linux cgroup limits where available,
interpreter, command templates, fixture, harness and Hug executable and
package hashes. Some installers omit the original wheel digest.

## What runs

All three servers load the [same function](../examples/shipping/file.py)
in a temporary directory. Hug discovers it by name. Uvicorn with httptools
and Granian serve the same FastAPI app over ASGI with asyncio. Its synchronous
endpoint uses FastAPI's thread pool and a strict Pydantic request model
with finite weights, no extra fields and a default-false international flag.
Hug binds the body directly to the function. Thread pools, startup discovery,
supervisors and response serialization differ between stacks. Access logs
are off. Requests use loopback HTTP/1.1, keep-alive, identity encoding and
a three-second timeout.

A separate instrumented copy checks that a quoted weight gets a field error
without calling the function, then that omitting the flag calls it and yields
12.5. Hug returns 400 for the invalid body and FastAPI returns 422. This
probe does not establish parity for every possible input. Timings use the
original file and `POST /calculate-shipping` with
`{"weight":10,"international":true}`. Every success requires status 200,
JSON content type and the JSON number 45.

## Interpret the report

* **Startup** covers process creation through the first verified response
  on a fresh connection. Hug prints its ephemeral address. The ASGI servers
  use a port chosen before launch and the client retries connection refusals
  at roughly one millisecond intervals. Shutdown is excluded. Filesystem
  caches are warm. The default is 100 launches per candidate.
* **Fixed load** uses five fresh runs per candidate with 10 seconds of
  warmup followed by 60 seconds at 1,000 requests/s. Candidate order rotates.
  Eight client tasks share the schedule. They catch up on overdue tickets
  and mark any unsent at the deadline as dropped. `total` includes the
  time waiting for a client slot and the complete response check. Compare
  `dispatch_delay` with `request` to spot a late generator or backlog.
* **Burst** immediately follows fixed load. Each client task requests the
  next quote as soon as its previous response completes, for 10,000 requests
  total. A subsequent domestic quote checks recovery. Try other connection
  limits with `--connections`. This closed-loop burst measures the combined
  client and server and can be limited by the Python client.
* **Raw data** records launch nanoseconds and one entry per offered request
  in ticket order. Each entry is `[dispatch_delay_ns, request_ns, outcome]`
  or null for a drop. Bursts have zero scheduled delay. Read `outcomes`
  and `recovery` before interpreting latency. Only successes contribute to
  nearest-rank percentiles. At least 2, 20 and 100 observations are needed
  for p50, p95 and p99 respectively. Throughput counts correct completions
  over elapsed time including drain. Process-tree user and system CPU deltas
  have coarse resolution. RSS snapshots in bytes can double-count shared
  pages and miss peaks.

To investigate the two-millisecond p99 budget, vary `--rate` above and below
the first failure, compare repeated runs and reject any point with drops,
errors or timeouts. Confirm generator headroom independently before claiming
sustained capacity. The scheduler polls during the last millisecond and
can occupy a core. Client and server share a host. External timings cannot
isolate Python execution, queueing inside the server or transport cost.

## Separate the client and server CPU sets

On Linux select distinct physical cores after checking topology with
`lscpu -e=CPU,CORE,SOCKET`. Adapt these IDs to the machine. Exclude
simultaneous multithreading siblings of the client cores from the server.

```sh
taskset --cpu-list 1,2 python -I benchmarks/http.py --server-cpus 4 5 6 7 > pinned.json
```

The outer taskset pins the driver. Every server command is prefixed with
`taskset --cpu-list 4,5,6,7`, including startup samples. Children inherit the
server mask unless they change it. The report records the driver mask
and requested server CPU IDs. These masks do not reserve cores. Inspect
dispatch delay independently from request time before comparing tails.

# Ten Python applications

[frozen.md](frozen.md) fixes the outcomes before implementation. Each application
is a standalone file in [native](native) or [reference](reference). The same
[cases](cases.py) run against both. These are fictional inputs for isolated
local testing. Do not deploy the demonstration credentials or in-memory stores.

## Run from a clean Hug checkout on Linux

Use CPython 3.12, uv, Rust and the normal Hug wheel build dependencies. Use
a new output folder. The script installs trusted code, executes the fixtures
in scratch directories and binds only to loopback. It never needs a beta install.

```sh
dest=$(mktemp -d "$HOME/hug-comparison.XXXXXXXX")
uv build --python 3.12 --wheel --out-dir "$dest/wheels"
uv run --no-project --python 3.12 --with psutil==7.2.2 \
  benchmarks/first_class/run.py --wheel "$dest"/wheels/hug-*.whl \
  --revision "$(git rev-parse HEAD)" --output "$dest/report"
printf '%s\n' "$dest/report/index.html" "$dest/report/report.json"
```

For a smoke run append `--launches 2 --requests 50 --load-rounds 1 --load-seconds 1`.
Append `--fast` to include the [pinned uvloop and httptools](requirements-fast.txt)
in a third isolated installation for the load test. A requested fast run fails
setup if unavailable. Without the flag the report identifies this omission.
The two example console scripts use setuptools 84.2.1 at build time. With
an existing wheel, supply its actual source revision. The revision is an
operator assertion. The report separately hashes the wheel and suite inputs.
Use `UV_OFFLINE=1` with an already populated uv cache. A clean installation
requires access to the packages first. Installed versions must exactly match
Hug 3.0.0a2 plus idna 3.22, or [the reference pins](requirements.txt) plus
[the testing pins](requirements-test.txt). The harness runs outside both
application environments. Failures produce a nonzero exit and remain visible
in the reports. Setup failures stop before measurements.

## What the checks mean

- HTTP requests use Python's HTTPConnection, HTTP/1.1 and one worker. Hug's
  command is `hug dev app.py` with its normal watcher. The comparator runs
  `python -m uvicorn app:app --host 127.0.0.1 --port 0 --workers 1 --loop asyncio --http h11 --no-access-log`.
  Each gets a kernel-assigned loopback port. Invalid inputs require a 400 or
  422 identifying the field. Journal denial requires 403 without either entry.
  The exporter checks chunked NDJSON record by record, without timing delivery
  or assuming one transport chunk per record.
- CLI cases launch the installed Hug binary with `run app.py:shipping`,
  `run app.py:convert`, `run app.py:domain` or `run app.py double`. The
  nested Group and all Typer cases run as `python app.py`. A separate check
  installs each users module via a real `[project.scripts]` entry point named
  `inventory` in its own venv. It runs help, an unknown option and a filtered
  list from outside the build tree. The application package and build tools
  are outside the framework footprint. Both stacks receive the
  same arguments, including `--` before negative numbers. Rejection needs a
  positive exit code, empty stdout, a relevant stderr diagnostic and no traceback.
- In-process TestClient and CliRunner results are separate probes. Neither
  can substitute for the real command or socket result. The schema check reads
  `hug inspect --runtime app.py --openapi` or FastAPI's /openapi.json and
  checks one required query field. It does not grade rendered documentation.
- One change raises the shared maximum from 10 to 12 in disposable copies.
  Recheck both valid endpoints and invalid neighbors through both adapters,
  with direct Python as a valid-input control. The edit count reflects these
  implementations only. Direct invocation does not promise adapter validation.
- The second change adds a required author field to nested CRUD. It checks
  missing author on create and replace, nonmutation after rejection, successful
  correction, Location, both returned fields, parent scope and deletion.
  Inspect the exact unified diffs alongside physical lines added and removed.
- Separate migration probes compare literal and parameter routes, lifespan
  setup and cleanup via TestClient, default bare dataclass binding, preflight,
  attached short options and Path argument help. These small examples test
  direct ports. The preflight uses FastAPI CORSMiddleware against native Hug
  defaults. A default binding failure does not rule out explicit configuration.
  Reference failures invalidate the baseline. Hug differences are reported
  individually outside the frozen verdict and are not required for a receipt.
- Code size counts UTF-8 bytes and nonblank physical lines, including imports
  and launch glue. The declaration count includes route and command decorators
  only. It excludes framework construction, inclusion, metadata and entry
  points, so a zero may still require a framework. Inspect the included source.
  Installed footprint sums distribution files including scripts and metadata,
  excluding .pyc, Python, the harness and optional testing packages listed
  separately. This measures both applications' full runtime stacks across the
  ten cases. It does not measure download size or a minimal CLI install.

## Timing protocol

The default is 100 fresh launches of each workload per stack with 100 warm
requests per server. [HOPE 315](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-315--Performance.md)
distinguishes process startup from cold filesystem and capacity tests.
Use a warm filesystem after functional checks, without clearing caches or
pinning CPUs. Each pair alternates which stack goes first. Time with an
external monotonic clock from process launch through validated help and exit,
or through the checked result and exit for a weight of 3. Separately time
the installed `inventory users list -r reader` process through checked JSON
and exit. Measure a fresh
HTTP server from launch to address announcement, then from the same launch
through the first checked greeting. Both greeting handlers are async.

On the same connection, measure complete sequential requests and JSON
validation. Report rates by batch and pool warm latencies across pairs.
Show medians and nearest-rank p95 only when there are at least 100 observations
for that percentile. Read summed RSS of the server process and descendants
after each batch. Shared pages can count twice. This is neither peak memory
nor a load test. Server launch modes, watcher, framework defaults, shared-host
noise and the client all affect results. Measurements run only if the two
CLI cases and greeting pass on both sides. Any timed mismatch invalidates the run.
No developer time, framework ranking or performance guarantee follows.

## Concurrent warm load

Separately start a fresh one-worker server per mode, round and concurrency.
The same asyncio client opens 1, 16 or 64 persistent HTTP/1.1 sockets, primes
each with a checked greeting, then continuously issues one request at a time
per socket for two seconds, draining the last responses. Six rounds rotate
mode order. The Uvicorn modes use the same command as above, switching only
to `--loop uvloop --http httptools` for the optional run. Hug dev watches
files and neither Uvicorn mode reloads. Client and servers share the host.

Each latency spans sending through full body and status checks. HTTP 200
requires JSON media type and the exact greeting bytes. Count HTTP 503 as a
rejection, with no retry or credit toward throughput. This matters at 64
connections because Hug bounds callback admission. A 503 below 64, a batch
without successes, any other status, malformed greeting, timeout or dropped
connection fails the run. Report pooled successes, rejection fraction, median
successful greetings per second across rounds (including drain time), and
pooled successful latency median and nearest-rank p95. Raw latency samples
are grouped by round, socket and status. Compare latency together with
rejections. A server dropping work can return the remaining results sooner.
The client, scheduling and closed-loop pacing all affect these rates.

The offline HTML filters measurement sections and frozen cases separately.
Search includes collapsed source, diagnostics and diffs. The reproduction
section retains the raw data regardless of the current filters.

## Official examples checked against the installed releases

FastAPI 0.170.1 uses [APIRouter](https://fastapi.tiangolo.com/tutorial/bigger-applications/),
[embedded bodies](https://fastapi.tiangolo.com/tutorial/body-multiple-params/),
[response headers](https://fastapi.tiangolo.com/advanced/response-headers/),
[dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) and
[StreamingResponse](https://fastapi.tiangolo.com/advanced/custom-response/).
The [testing API](https://fastapi.tiangolo.com/tutorial/testing/) runs with
httpx2 per the pinned Starlette client. Uvicorn 0.58.0 uses its base installation.

Typer 0.30.3 uses [subcommands](https://typer.tiangolo.com/tutorial/subcommands/add-typer/),
[option names](https://typer.tiangolo.com/tutorial/options/name/),
[bounds](https://typer.tiangolo.com/tutorial/parameter-types/number/),
[path checks](https://typer.tiangolo.com/tutorial/parameter-types/path/) and
[CliRunner](https://typer.tiangolo.com/tutorial/testing/). The double example
keeps one shared limit and an explicit print wrapper. Hug uses one annotated
function and formats the result. These differences describe these examples.

## Check a full receipt

Run with the same revision, wheel and unchanged suite. This checks consistency,
including raw samples and generated HTML. It cannot authenticate the operator
or prove which checkout produced a wheel. Smoke runs deliberately fail it.

```sh
python3.12 benchmarks/first_class/verify.py --wheel "$dest"/wheels/hug-*.whl \
  --revision "$(git rev-parse HEAD)" --output "$dest/report"
```

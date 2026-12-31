# Standalone runtime measurements

Local Linux x86-64, CPython 3.12.16, 31 December 2026. See the
[installation guide](../docs/standalone-runtimes.md) for scope and contracts.
The reference checkout is 365c65540. The reconciled implementation includes
canonical hug3 64233c826, with its simplified
commands, MCP applications and terminal forms. All artifacts
are local alpha trials.

## Cost of installing an application

Each small adapter requires exactly one hug-core at the same version. Core
has no requirements. The base full wheel also has no mandatory external
Python distributions. All standalone artifacts are py3-none-any. The
platform build is cp311-abi3-linux_x86_64. Sizes are in bytes.

| Distribution | sdist | Wheel | Wheel unpacked | Resolved download | Resolved unpacked | Installed files | Allocated disk |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full at base | 8,130,774 | 14,807,927 | 39,747,169 | 14,807,927 | 39,747,169 | 39,748,729 | 42,221,568 |
| Full, merged | 8,358,665 | 15,093,618 | 40,552,675 | 15,093,618 | 40,552,675 | 40,554,254 | 43,073,536 |
| hug-core | 5,711 | 6,894 | 13,368 | 6,894 | 13,368 | 14,012 | 49,152 |
| hug-cli | 19,632 | 21,694 | 72,040 | 28,588 | 85,408 | 86,692 | 155,648 |
| hug-tui | 36,784 | 40,265 | 138,758 | 47,159 | 152,126 | 153,416 | 237,568 |
| hug-http | 2,905 | 3,053 | 4,347 | 9,947 | 17,715 | 18,999 | 77,824 |
| hug-mcp | 3,528 | 3,651 | 7,147 | 10,545 | 20,515 | 21,795 | 81,920 |

CLI and TUI together download 68,853 bytes and unpack to 224,166.
All five together download 75,557 bytes and unpack to 235,660. Core is
counted once. Pip installed direct local wheels with --no-compile in
empty virtual environments without pip. Values include distribution
metadata and exclude the interpreter, virtual environment scaffolding
and subsequent bytecode caches. Filesystem allocation and pip metadata
vary by host. The interim full wheel at 4208f2d19 measured 14,822,226 bytes and
39,779,769 unpacked with an 8,147,473-byte sdist. The delta includes
upstream UI and documentation changes. It retains its Rust executable,
PyO3 extension, Python modules, application host, stubs and static assets.

The former 9f07692cd standalone wheel rebuilt to 10,019 bytes. Its four
modules and typing marker predate the current console diagnostics.
Compared with that experiment the resolved CLI costs another 18,569
bytes. Of that, 6,894 buys the shared core including error, scalar and
wire helpers. The remaining 11,675 covers the updated parser, declarations,
console, grouping and package metadata. No native payload or mandatory
third-party Python library is present. Core's JSON and binding modules
are loaded on demand. A second CLI-only parser would save bytes at the
cost of maintaining different semantics.

On this host the optional orjson 3.13.0 CPython 3.12 manylinux x86-64
wheel adds 130,612 bytes once. This brings HTTP to 140,559 and MCP to
141,157 bytes with acceleration. Seven 100,000-iteration timeit samples
encoding a single result of 42 gave medians of 285 ms in Python and
18 ms with orjson. That measures encoding alone. Keep it opt-in unless
application profiling shows a benefit. The default adapters share the
same decoder, authorization check, binder and output validation.
Optional Rich, Textual, SDK client and build environments are separate
from the default closures. No optional integration size claim is made
for Rich or Textual.

## Fresh processes

21 paired rounds alternated order on a shared machine during other
builds. The measurements are informative local samples. They do not
establish a universal startup advantage. The CLI import loads the parser
immediately while full Hug defers it. Startup for real calls was close.
Process time includes the interpreter and the module/RSS reporting probe.
Imports are fresh interpreter imports with filesystem caches uncontrolled.
RSS is sampled from Linux procfs after the import and JSON probe.

| Root | Loaded modules | Median import ms | Import p95 ms | Median process ms | RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| hug (merged) | 58 | 10.93 | 12.50 | 24.18 | 11,368 |
| hug_core | 34 | 2.11 | 2.77 | 20.47 | 10,716 |
| hug_cli | 93 | 37.37 | 39.42 | 54.56 | 15,244 |
| hug_tui | 84 | 31.02 | 32.92 | 47.00 | 14,588 |
| hug_http | 85 | 20.84 | 22.80 | 35.35 | 12,728 |
| hug_mcp | 84 | 20.73 | 22.25 | 34.72 | 12,668 |

| Probe | Full median / p95 / MAD | Standalone median / p95 / MAD |
| --- | ---: | ---: |
| Successful command, ms | 54.29 / 56.77 / 0.56 | 53.23 / 56.70 / 1.68 |
| Help, ms | 56.17 / 58.87 / 0.92 | 55.80 / 59.61 / 2.10 |
| Parses per second | 362,137 / 364,407 / 1,361 | 356,758 / 360,147 / 1,928 |

MAD is median absolute deviation. The probes check output, flags and
parsed values, including 10,000 parses per throughput run. CI gates
median command and help against the paired full build at 1.5 times
plus 5 ms and parses at 65% of the full rate. These are coarse alarms
for shared runners. It also gates module count below 180 and rejects
unrequested native, server, accelerator and curses imports. Wheel
ceilings are 50,000 / 100,000 / 500,000 bytes for core / CLI / TUI,
30,000 for the resolved CLI, 12,000 each for HTTP and MCP and
16,500,000 for the full Linux build. The latter allows about 11%
headroom for toolchain variation.

## Reproduce and qualify

Run with a clean build interpreter, Rust for the platform wheel and
the [build dependencies](../docs/standalone-runtimes.md). Use a fresh
output path for each build. Keep generated distributions out of Git.

```sh
python -m pip install build hatchling editables 'setuptools>=77' 'setuptools-rust>=1.12'
python -m build --no-isolation -o target/verified-full
python -IB tools/check_wheel.py target/verified-full
python tools/build_runtimes.py target/runtimes
python -m pip download --only-binary=:all: -d target/fast 'orjson>=3.10,<4'
python tools/check_runtimes.py target/runtimes --full target/verified-full --fast target/fast
python tools/measure_runtimes.py target/runtimes target/verified-full --count 21 > target/paired.json
python tools/hope_status.py --hope 321 --suite checkout --verify --evidence target/321.json
```

Substitute a separately built 365c65540 full wheel directory for the
historical comparison. The JSON report includes module names and all
timing summaries. Run the checker with --python pointing at another
interpreter for a standalone matrix. An optional full SDK environment
can run `python -I tools/check_runtime_sdk.py /absolute/path/to/stdio/python`
against a separate interpreter containing only the two MCP wheels.

The wheel gate stages two example applications, checks RECORD coverage
and overlap, licenses, dependency metadata, source equality and pip check,
then exercises imports, uninstalls, reinstall and a synthetic neighboring
version in both directions. The editable test installs PEP 660 wheels
from staged core and CLI projects. It does not prove compatibility with
a different released implementation. Clean installs run outside the
checkout with isolated interpreters. The installer uses a local wheelhouse.
A one-level group and the portable subset of the existing standalone suite
exercise help, completion, errors, short options and direct calls.
Linux PTYs cover keypad arithmetic, clock actions, resize, console
launchers, editing and submitting the same count function, and restoration
of terminal attributes. A real loopback WSGI server and subprocess MCP
frames test denial, invalid input, failure, stream isolation and precision.

Consumer checks used disposable Git archives of isort 5537619d and Cruft
104f1fb. The isort copy used local version metadata 7.0.0. The archived
parser sorted stdin and the new standalone and full Command paths matched
on help, version, stdin and a file check. A thin create/check wrapper
called real Cruft functions against a temporary Git cookiecutter template.
A backup command archived that generated directory. These are operation
trials, not complete migrations or consumer test suites. Cruft's own
dependencies are outside the framework footprint. Neither source
repository was edited.

The baseline came from the CLI parity, startup and Typer audit work.
The former minimal manifest omits today's console error path, the full
group runner depends on native planning and the application launcher
depends on project and worker discovery. The terminal component protocol
allows reuse without that launcher. The full MCP server uses its SDK,
static selection and worker plans. The small stdio host intentionally
shares only the explicit scalar contract with WSGI. Full policy, automatic
discovery, Studio and remote hosting remain outside these packages.

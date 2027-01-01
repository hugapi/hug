# Shared core: evidence from Stage 0

Measured on 31 December 2026 for [the shared core goal](../SHARED_CORE_GOAL.md).
Linux x86-64, CPython 3.12.16, 32 processors, load below 5. The prototypes
are in [research/shared-core](shared-core). None of them ship.

## Recommendation: change the plan before Stage 1

No stop condition was hit, and the saved plan, the layout and the corpus should
go ahead. But the evidence does not support a compiled core for commands. A
launcher written in Python, with the same plan and the same answers, starts as
fast. Keep the first core in Python and use Rust where a measurement shows a
gain. An independent review reached the same conclusion and asked for the
Python control, which was missing.

That is a result about starting a command, not about Rust. Measured more
broadly, [Rust has clear gains elsewhere](#where-rust-does-help): serving HTTP,
reading source code, and answering help without starting Python at all.

## Stop conditions

| Condition | Limit | Measured | Result |
| --- | --- | --- | --- |
| Startup against today's hug-cli | at least 2x faster | isort help 97.5 to 14.2 ms (6.9x), version 93.0 to 12.7 ms, bad option 93.9 to 12.9 ms. A tiny command that runs: 43.1 to 12.7 ms (3.4x) | Pass |
| Core size, compressed | 1 MB | 329 KB before the Python control was added, of which the extension is 310 KB | Pass |
| isort options that need Python | 10% | None to parse. One of 97 has help text that depends on the running Python | Pass |

What Rust adds to that, in ms, medians of 30 fresh processes:

| Case | Today | Saved plan, Rust | Saved plan, Python |
| --- | ---: | ---: | ---: |
| isort --help | 97.5 | 14.2 | 13.6 |
| isort --version | 93.0 | 12.7 | 12.0 |
| isort, unknown option | 93.9 | 12.9 | 12.7 |
| isort, bad value | 94.4 | 12.8 | 12.5 |
| A tiny command that runs | 43.1 | 12.7 | 12.3 |
| Bare Python | 11.2 | | |

The last two columns are within the noise. Reading 5,000 file names takes either
one 1.8 ms. The Python
launcher is 369 lines and 4 KB compressed. It imports only sys and os. The gain
comes from saving the plan, launching outside the application's package, and
not importing typing, re, inspect or dataclasses.

Later gates these numbers inform:

| Stage 1 gate | Measured | Reading |
| --- | --- | --- |
| Core at most 400 KB | 329 KB with Rust, about 22 KB without | Rust leaves 71 KB for rules, examples, hug.local and everything the goal lists under core contents. That is unlikely to be enough |
| isort help, version and bad options at most 18 ms | 12.0 to 14.2 ms | Met either way |
| hug.local at least 10x faster | 184 µs today, 0.4 µs for the same checks by hand in Python | A lower bound. It shows room, not that a general version gets there |

**A real isort run is not faster.** Sorting stdin took 100.1 ms before and
103.3 ms after. Checking a file took 100.6 and 101.5 ms. isort's own imports
dominate. Moving the handler out of the module that declares the options saves
about 14 ms, and that is a change in the application.

**Nor is a command without a saved plan.** The same tiny command read live from
its function takes 43.5 ms, as today. Editable installs work this way.

The same holds on CPython 3.11 and 3.14, 15 samples each: isort help takes 13.3
and 16.2 ms with Rust, 13.5 and 15.2 ms with Python.

## Where Rust does help

Added after the review, which has not seen this section. A command spends 11 of
its 13 ms starting Python, and no library loaded by Python can remove that. So
these tests look at other work. Medians on the same machine.

| Work | Rust | Python | Gain |
| --- | ---: | ---: | --- |
| Help without starting Python | 2.6 ms | 14.4 ms | 5.5x |
| Version or a bad option without starting Python | 1.3 to 1.4 ms | 12.1 to 12.2 ms | 9x |
| Find the public functions in 364 files, 7.6 MB | 90 ms | 807 ms | 9x |
| The same for one 227 KB file | 4.2 ms | 57.2 ms | 14x |
| HTTP, 8 connections, server on 4 CPUs | 67,800 requests/s | 23,800 | 2.8x |
| HTTP, 8 connections, server on 1 CPU | 38,700 requests/s | 24,800 | 1.6x |
| HTTP, 1 connection | 40 µs | 48 µs | 1.2x |
| Check 3 fields of JSON | 0.93 µs | 3.87 µs | 4x, or 3 µs |
| Check 1,000 records of JSON | 1,005 µs | 1,065 µs | None |
| The same, without refusing duplicate names | 590 µs | 710 µs | 1.2x |
| Check 3 fields already in Python | 0.22 µs | 0.28 µs | None that matters |
| Check 1,000 records already in Python | 198 µs | 197 µs | None |
| Load isort and sort stdin | 102 ms | 100 ms | None |

- **HTTP.** Hug's own Rust server against the fastest Python setup tried, one
  uvicorn process with uvloop and httptools. Those are C, and the function runs
  on the event loop, where a slow function blocks every other request. With
  threads it reached 14,400 to 16,400 requests/s. With only Python code it
  reached 7,500, and gunicorn with hug-http 5,800 to 7,500. Starting several
  Python processes was not tested. The function does almost nothing. One that
  waits a millisecond for a database hides most of the difference.
- **JSON.** The Python column is a function generated once per declaration. The
  Rust column is today's hug-core, except the 590 µs, which is pydantic-core's.
  pydantic does not refuse duplicate names, so it is compared with Python code
  that does not either. Most of the time goes to creating Python objects.
- **Source code.** Both columns do only this job and give the same answer. Hug's
  own commands do more, and are far from that floor: `hug inspect --discovery`
  takes 2.5 s on these files and `hug check --readability` 3.2 s. Python parses
  them all in 0.77 s, so that time is spent in our code. The cause is not found.
- **Help without Python.** The prototype is a 727 KB program, uncompressed. An
  application would have to ship one for each platform and find its own Python.
  That is untested, and is the stop condition in Stage 4. Its wording of
  mistakes is not finished.

What this changes:

| Part | Language | Why |
| --- | --- | --- |
| Commands, hug.local, plan, rules | Python | No gain from Rust, and it works everywhere |
| Static tools, in hug-dev | Rust, as today | 9x or more. Find the slow part of discovery |
| HTTP server add-on | Rust | Passes the Stage 4 test of a clear gain. hug-http stays usable on any Python server |
| Launcher that answers help | Rust, optional | Saves 11 ms. Worth it only if installing it is reliable |

## One corpus for every interface

`tests/corpus` declares functions, inputs and expected outcomes once. They run
against hug.Command, hug.CLI, hug-cli, hug-http, hug-mcp, HTTP, MCP, hug.local
and the static reader. Differences are listed with a reason and a stage in
`tests/corpus/differences.py`. A listed difference that stops happening fails.
CI runs it with the full package and with only the small ones, and when Python,
Rust or runtime files change. The workflow itself has not run.

A seeded random comparison holds the three command parsers, HTTP, MCP and
hug.local to an oracle that uses no Hug code. It also checks that a rejection
names a field that is really wrong. 10,800 calls a run, several seeds, no
unexplained difference. A bug planted in the integer parser was found. The
values given to HTTP, MCP and hug.local are well typed, so wrong types are
covered only by the listed cases. hug-http and hug-mcp bind too little to join.

What the corpus says about today's interfaces:

- hug.local returns `{'errors': ...}` for bad input, converts `True`, `2.5` and
  `None`, and skips the ready-made Email and NonEmpty rules without a word.
- hug.Command and hug-cli refuse functions with rules or examples.
- A plain required parameter is a name in hug.Command and a position in hug.CLI.
  One grammar has to win.
- MCP accepts `"2"`, `true` and `2.0` for an integer. HTTP refuses them.
- MCP passes on the message of a broken rule without naming the field, and a
  withheld result looks like any other failure.
- HTTP and MCP refuse a Literal of integers.
- No description mentions a rule. A caller learns it by breaking it.
- `hug.column` prints its internal tree. `hug.table` and `hug.ui` results fail
  on the CLI, HTTP and MCP after the function has run.
- hug.CLI fails on a result beyond 64 bits after the function has run, and
  cannot start with such a default.
- A switch that starts on and declares `names=` cannot be turned off in hug.CLI.

Older defects that turned up are fixed. The Rust list of sensitive names missed
dotted names such as `user.pin`. hug.Command read a dash with a non-ASCII digit
as a negative number.

The review found four defects in the new integer and switch rules, also fixed
and covered: bounds took any text default for a large integer, a large integer
default could reach a text field as a string, a rule on text or an int subclass
mishandled one, and zeros could pass the 4300 digit limit. The static reader
also missed the negative of a switch with a sensitive name.

## Integers and switches

Both parsers take an optional sign and ASCII digits. Commands accept up to 4300
digits, Python's own limit. HTTP and MCP keep their published 64 bits. Every
optional switch accepts `--no-name` unless the application sets `names=` or
`negative=False`.

This adds 22 switches to isort's converted command, such as `--no-quiet`, and
makes one abbreviation (`--no-s`) ambiguous. isort would need `negative=False`
on those to keep its exact grammar.

## isort on a saved plan

The prototype saves a live command as a versioned JSON plan. A generated module
beside the application's package holds it and calls a launcher, in Rust or in
Python. The launcher parses, answers help and mistakes, and imports the
application only for valid input.

Both of isort's commands were held to the Python parser: output, exit status,
values and types, for every flag, every abbreviation, help at 241 widths, and
about 500,000 random command lines. They agree, apart from the non-ASCII digit
above, now fixed. The Python launcher agrees on 250,000 more. The comparison includes file names that are not valid UTF-8
and 5,000 files at once. hug-core's own list type stops at 128 items, so Stage 1
cannot use it for command arguments.

Points for the design:

- Help is presentation, and the goal keeps presentation out of the core. The
  speed does not need it there. hug-cli can own it in Python.
- With a Python launcher the full tool still parses in Rust, for static help,
  completion and the server. So two parsers remain, and the corpus is what keeps
  them equal. That is the cost of this recommendation.
- `import typing` in `hug/__init__.py` cost 8 ms and was the difference between
  missing and meeting 18 ms. CI should fail if the core imports it.
- Python 3.14 wraps text slightly differently from 3.11 and 3.12, by a trailing
  space. isort's help is the same on all three.
- A plan built on one Python carries its version in the help of `--py`. A check
  that the plan matches the function fails on another Python until that text is
  constant.
- Requiring a compiled core would end support for PyPy, which
  isort lists, and for any platform without a wheel. There is no Python
  fallback in the goal. A Python core avoids all of this. Free-threaded CPython 3.13 and 3.14 cannot load abi3
  extensions either.

## Package layout

`hug` alone owns `hug/`. Each interface owns one private package. `import hug`
loads an interface on first use from a fixed table.

| Check | Result |
| --- | --- |
| All 16 combinations of interfaces, installed new | Each works. A missing one names what to install |
| Removal in all 120 orders with uv, 13 with pip | Nothing left behind, the rest keeps working |
| Hug 2.7.0 to hug, hug[cli] and hug[dev], and back, pip and uv | No file left behind. The way back removed the interfaces first |
| Mismatched versions | Both resolvers refuse. If forced, import refuses. pip warns, uv does not |
| mypy --strict and pyright, one interface and all | Correct types. Misspelled names are reported |

- A type checker sees a missing interface as Any, without an error. `hug check`
  has to report it.
- `hasattr(hug, "Command")` raises ImportError when hug-cli is missing. An
  AttributeError would return False but lose the install instruction in
  `from hug import Command`.
- Someone who upgrades from 2.7 with plain `pip install -U hug` gets the core
  only. The `hug` script disappears, and `hug.get` says only that the attribute
  is missing. Stage 2 should point 2.7 names to the right extra.
- Installing 2.7 directly over the new layout leaves hug-cli behind, useless.
  pip reports the conflict and uv says nothing.
- The prototype has no `hug` script, so the handover of `bin/hug` from 2.7 to
  hug-dev is untested.
- With Rust, a CLI-only download grows from 28,588 to 337,415 bytes, and becomes
  specific to a platform.

## The later additions to the goal

- **Examples and invariants in the core: keep.** Three interfaces refuse or
  hide them today, and the same rule reads differently in each. They are Python
  callables, so they gain nothing from Rust.
- **hug.local as the single path: change.** It is the least faithful interface
  today. Build one prepared check, call, check step that hug.local and every
  interface use, and make hug.local a thin wrapper.
- **Semantic outputs: split.** Tables and ui results fail on three interfaces,
  so the need is real. Start with text, tables and pages of results. Leave
  layout such as columns out of the core.
- **hug[storage]: keep it a separate package, and leave it out of Stage 1.**
  Nothing here tested it.

## Not tested

Windows, macOS, ARM, musl and older glibc (this build needs 2.34). PyPy and
free-threaded Python. Editable installs of the new layout, lock files, pipx and
`uv tool`. Timing on any other machine or from a cold disk. isort's own test
suite on the native core. The extension loads on CPython 3.11, 3.14 and 3.15,
and the isort comparison ran on 3.11, 3.12 and 3.14.

## Reproduce

Run from the repository root with uv, a Rust toolchain and CPython 3.12.
`ISORT` is a checkout of isort that uses hug_cli, `TOOLS` a folder holding mypy
and pyright, and `OLD` the Hug 2.7.0 wheel with its dependencies.

```sh
python tools/build_runtimes.py target/small
cargo build --release --locked --manifest-path research/shared-core/native/Cargo.toml \
  --target-dir target/proto
cd research/shared-core
CORE=../../target/proto/release/lib_core.so
python layout.py $CORE ../../target/layout
python layout.py $CORE ../../target/layout --version 3.0.0a10
python isort_case.py $ISORT ../../target/small ../../target/layout ../../target/isort
../../target/isort/native/env/bin/python -I compare_isort.py
../../target/isort/native/env/bin/python -I compare_isort.py --pure
python measure_isort.py ../../target/isort
python check_layout.py ../../target/layout $OLD
python check_types.py ../../target/layout $TOOLS
python -I measure_local.py   # where full Hug is installed
```

For the wider comparison, `FULL` is an environment with the full package and
pydantic, and `SERVE` one with hug-http, uvicorn, httptools, uvloop and
gunicorn. `TREE` is any folder of valid UTF-8 Python. These figures used part of
the standard library of CPython 3.12. Run from the repository root.

```sh
S=research/shared-core
CARGO_PROFILE_RELEASE_OPT_LEVEL=3 cargo build --release --locked \
  --manifest-path $S/native/Cargo.toml --target-dir target/proto3
cargo build --release --locked --manifest-path $S/launcher/Cargo.toml --target-dir target/launcher
cargo build --release --locked --manifest-path $S/source/Cargo.toml --target-dir target/source
rustc -O -o target/load $S/load/main.rs
$FULL/bin/python -I $S/measure_binding.py target/proto3/release/lib_core.so
python $S/measure_http.py $FULL/bin/hug $SERVE/bin/python target/load
python $S/measure_http.py $FULL/bin/hug $SERVE/bin/python target/load --cpus 2
python $S/measure_source.py target/source/release/hug-source-prototype $FULL/bin/hug $TREE
python $S/measure_launcher.py target/launcher/release/hug-launcher-prototype target/isort
```

`check_layout.py` needs pip in the Python that runs it.

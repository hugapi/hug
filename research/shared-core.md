# Shared core: evidence from Stage 0

Measured on 31 December 2026 for [the shared core goal](../SHARED_CORE_GOAL.md).
Linux x86-64, CPython 3.12.16, 32 processors, load below 3. The prototypes
are in [research/shared-core](shared-core). None of them ship.

## Stop conditions

| Condition | Limit | Measured | Result |
| --- | --- | --- | --- |
| Startup against today's hug-cli | at least 2x faster | isort help 96.4 to 13.9 ms (6.9x), version 93.5 to 12.7 ms, bad option 93.9 to 12.9 ms. A tiny command that runs: 43.1 to 12.3 ms (3.5x) | Pass |
| Core size, compressed | 1 MB | 329 KB wheel, of which the extension is 310 KB | Pass |
| isort options that need Python | 10% | None to parse. One of 97 has help text that depends on the running Python | Pass |

Later gates these numbers inform:

| Stage 1 gate | Measured | Reading |
| --- | --- | --- |
| Core at most 400 KB | 329 KB | About 70 KB left for rules, examples and hug.local |
| isort help, version and bad options at most 18 ms | 12.7 to 13.9 ms | Met. Bare Python takes 10.9 ms |
| hug.local at least 10x faster | 184 µs today, 0.4 µs for the same checks by hand | Within reach |

**A real isort run is not faster.** Sorting stdin took 100.2 ms before and
100.9 ms after. Checking a file took 100.8 and 101.3 ms. isort's own imports
dominate. Moving the handler out of the module that declares the options saves
about 14 ms, and that is a change in the application.

**Nor is a command without a saved plan.** The same tiny command read live from
its function takes 42.8 ms, as today. Editable installs work this way.

## One corpus for every interface

`tests/corpus` declares functions, inputs and expected outcomes once. They run
against hug.Command, hug.CLI, hug-cli, hug-http, hug-mcp, HTTP, MCP, hug.local
and the static reader. Differences are listed with a reason and a stage in
`tests/corpus/differences.py`. A listed difference that stops happening fails.
CI runs it with the full package and with only the small ones, and when Python,
Rust or runtime files change. The workflow itself has not run.

A seeded random comparison checks the same calls everywhere and against an
oracle that does not use Hug. 10,800 calls a run, several seeds, no unexplained
difference. A bug planted in the integer parser was found.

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

Two defects turned up and are fixed. The Rust list of sensitive names missed
dotted names such as `user.pin`. hug.Command read a dash with a non-ASCII digit
as a negative number.

## Integers and switches

Both parsers take an optional sign and ASCII digits. Commands accept up to 4300
digits, Python's own limit. HTTP and MCP keep their published 64 bits. Every
optional switch accepts `--no-name` unless the application sets `names=` or
`negative=False`.

This adds 22 switches to isort's converted command, such as `--no-quiet`, and
makes one abbreviation (`--no-s`) ambiguous. isort would need `negative=False`
on those to keep its exact grammar.

## isort on the native core

The prototype saves a live command as a versioned JSON plan. A generated module
beside the application's package holds it and calls the core. The core parses,
answers help and mistakes, and imports the application only for valid input.

Both of isort's commands were held to the Python parser: output, exit status,
values and types, for every flag, every abbreviation, help at 241 widths, and
about 500,000 random command lines. They agree, apart from the non-ASCII digit
above, now fixed. The comparison includes file names that are not valid UTF-8
and 5,000 files at once. hug-core's own list type stops at 128 items, so Stage 1
cannot use it for command arguments.

Points for the design:

- Help is the larger part of the new code, and it is presentation. The speed
  needs it to be native. Either the core contains it or hug-cli ships its own
  extension. The goal says presentation stays out of the core, so this needs a
  decision.
- `import typing` in `hug/__init__.py` cost 8 ms and was the difference between
  missing and meeting 18 ms. CI should fail if the core imports it.
- Python 3.14 wraps text slightly differently from 3.11 and 3.12, by a trailing
  space. isort's help is the same on all three.
- A plan built on one Python carries its version in the help of `--py`. A check
  that the plan matches the function fails on another Python until that text is
  constant.
- Replacing the Python parser with a compiled core ends support for PyPy, which
  isort lists, and for any platform without a wheel. There is no Python
  fallback in the goal. Free-threaded CPython 3.13 and 3.14 cannot load abi3
  extensions either.

## Package layout

`hug` alone owns `hug/`. Each interface owns one private package. `import hug`
loads an interface on first use from a fixed table.

| Check | Result |
| --- | --- |
| All 16 combinations of interfaces, installed new | Each works. A missing one names what to install |
| Removal in all 120 orders with uv, 13 with pip | Nothing left behind, the rest keeps working |
| Hug 2.7.0 to hug, hug[cli] and hug[dev], and back, pip and uv | Clean both ways |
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
- A CLI-only download grows from 28,588 to 337,415 bytes, and becomes
  specific to a platform.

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
python measure_isort.py ../../target/isort
python check_layout.py ../../target/layout $OLD
python check_types.py ../../target/layout $TOOLS
python -I measure_local.py   # where full Hug is installed
```

`check_layout.py` needs pip in the Python that runs it.

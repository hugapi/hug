# Shared core: evidence from Stage 1

Measured on 31 December 2026 for Stage 1 of [the shared core
goal](../SHARED_CORE_GOAL.md). Linux x86-64, CPython 3.12.16 unless stated, 32
processors. [Stage 0](shared-core.md) explains why the core is Python. The
[guide](../docs/shared-core.md) explains how to use what was built.

## Gates

| Gate | Result |
| --- | --- |
| Core at most 50 KB compressed | 26.4 KB. hug-cli adds 18.4 KB |
| isort help, version and bad options at most 18 ms median | 16.1, 14.3 and 14.4 ms. A bad value takes 14.5 ms |
| hug.local at least 10x faster with one rule before and one after | 2.0 µs, from 183 to 185 µs today: about 90x |
| Rules must not slow simple commands noticeably | Three rules add about 0.5 ms |
| An interface outside Hug with public names only | `examples/outside_interface`: a text form and a function wrapper |
| Every interface applies the same rules | No difference between the four new interfaces in the corpus |

Bare Python starts and exits in 10.6 ms on the same machine, so isort's help
costs about 5 ms more than that.

## Starting a command

Medians of 30 samples, in milliseconds. Each answer was compared with today's.

| Case | Today | Shared core |
| --- | --- | --- |
| isort help | 94.9 | 16.1 |
| isort version | 93.1 | 14.3 |
| isort, unknown option | 93.9 | 14.4 |
| isort, bad value | 93.9 | 14.5 |
| isort, sort stdin | 99.6 | 93.1 |
| isort, check a file | 101.8 | 93.0 |
| Small command, read live from its function | 43.9 | 37.3 |
| Small command, saved | | 14.0 |
| The same, in a guarded group | | 14.2 |
| The same, in an application that imports typing | | 23.6 |
| The same, with three rules | | 24.1 |

**Real isort runs gain about 7 to 9 ms, not 80.** isort's own imports take the rest.
Only answers that never reach the application are fast.

**The Command belongs in a light module of its own.** The saved rows above have
it there, with the function in another. A saved command imports that module before
it runs, and so pays for everything the module imports.

**A saved command must be saved.** Editable installs, and commands nobody saved,
read the function live and take 37 ms.

## Same answers

- **isort.** 123,926 help pages and command lines, compared with today's hug-cli
  on 3.12: none differ. On 3.14, 46 help pages differ, at widths 1 to 46 and
  only by spaces at the ends of lines. Python 3.14 changed its own text wrapping.
- **Corpus.** The core directly, the core from JSON, live commands and saved
  commands: 400 cases, plus 7,200 random calls on each of 3.11, 3.12 and 3.14.
  No differences.
- **Python and Rust.** `tests/test_core_rules.py` runs many values through the
  core and through today's Rust binder. It found one disagreement, in how JSON
  dates with an offset are read, which is fixed.
- **Package tests** pass from installed wheels on 3.11, 3.12 and 3.14, and from
  an editable install on 3.12.
- **Upgrades.** Going from Hug 2.7.0 to the new wheels and removing them, with
  pip and uv, leaves no files behind.

## Decisions

- **A saved command always asks the live one.** Before it runs, it imports the
  Command or Group and compares the function, its annotations, its rules and the
  settings. Hug builds no plan for that, which would take 19 ms, and it costs
  about 1.5 ms. If anything differs it warns and runs live. Only help and the
  accepted words can be old, which `python -m hug save ... --check` finds.
- **hug.Group belongs to the core.** It holds names, groups inside groups and
  permission. Interfaces add their methods to it. Settings for one interface
  stay with that interface.
- **Only True permits.** Full Hug also allows a check that returns nothing. In
  Stage 2, checks that only raise PermissionError need `return True`.
- **A decorator above hug.local is refused** by everything that would call the
  function without it.
- **Saved commands survive a Hug upgrade.** They depend on a format number, not
  on the exact version. An unknown format also falls back to the live function.
- **Errors do not repeat a sensitive value.**
- **JSON dates may carry an offset, typed ones may not.** This matches today's
  full package.

## Not tested

Windows, macOS, ARM, musl, PyPy, free-threaded Python and CPython 3.13. The CI
step in `.github/workflows/runtimes.yml` has never run. pipx, `uv tool` and lock
files. isort's own test suite on the new packages. Timing on another machine or
from a cold disk.

## Review

Gemini Neon reviewed the first version, commit 922897357, and advised against
building Stage 2 on it. It advised on the design of hug.Group and then reviewed
the fixes and the group, commit 058797889. It found the design sound and asked
for one more round of fixes. Nobody has reviewed that last round.

- **Confirmed and fixed:** saved commands that missed eight kinds of change, policy
  set above hug.local, rules on a result that were dropped, `supplied()` in saved
  commands, unsafe text and overwritten files in `hug save`, a sensitive implicit
  value in the saved file, and smaller faults. Every fix has a test that fails on
  the first version. Checking them showed one more: `functools.wraps` above
  hug.local let hug.prepare skip that decorator.
- **Confirmed and fixed in the second review:** `group.cli(function, requires=...)`
  dropped the check, and is now refused. A saved command missed six unusual
  changes, because the comparison flattened annotations and trusted reprs. It now
  keeps their structure. Enumerations in a saved group, empty files that `hug
  save` replaced, and mistakes in a group that did not name the command.
- **Left as it is:** a check that raises SystemExit ends the command with that
  status, and the function does not run. A type alias that refers to itself is
  refused with RecursionError.
- **Kept as today's hug-cli and argparse:** `--size -1e3` needs `--size=-1e3`, and a
  final `--` with nothing after it is a mistake.
- **For Stage 2, in Python and Rust together:** an integer too large for a float,
  such as 2**53 + 1, is rounded for a float input. A limit applies to the
  rounded value, which is the one the function gets. required_if treats four
  control characters as blank and NonEmpty does not.
- **For Stage 2:** full Hug's group also has providers, callbacks and settings of
  one interface. Its root name is part of a command's path, and here it is not.

## Reproduce

`ISORT` is a checkout of isort that uses hug_cli, and `TODAY` the `today` folder
that `isort_case.py` makes for Stage 0. Use absolute paths.

```sh
uv build --wheel packages/core -o $WHEELS
uv build --wheel packages/cli -o $WHEELS
python research/shared-core/stage1.py build $ISORT $WHEELS $OUTPUT
$OUTPUT/core/env/bin/python -I research/shared-core/stage1.py compare $TODAY --rounds 60000
python research/shared-core/stage1.py time $OUTPUT $TODAY --samples 30
# In an environment with both wheels installed:
python -I packages/tests/test_core.py
python -I packages/tests/test_cli.py
python -I tests/corpus/run.py
```

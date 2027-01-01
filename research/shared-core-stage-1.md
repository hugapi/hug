# Shared core: evidence from Stage 1

Measured on 31 December 2026 for Stage 1 of [the shared core
goal](../SHARED_CORE_GOAL.md). Linux x86-64, CPython 3.12.16 unless stated, 32
processors. [Stage 0](shared-core.md) explains why the core is Python. The
[guide](../docs/shared-core.md) explains how to use what was built.

## Gates

| Gate | Result |
| --- | --- |
| Core at most 50 KB compressed | 22.1 KB. hug-cli adds 15.7 KB |
| isort help, version and bad options at most 18 ms median | 15.4, 13.8 and 13.9 ms. A bad value takes 13.9 ms |
| hug.local at least 10x faster with one rule before and one after | 1.9 µs, from 183 to 185 µs today: about 95x |
| Rules must not slow simple commands noticeably | Three rules add 0.3 to 0.6 ms |
| An interface outside Hug with public names only | `examples/outside_interface`: a text form and a function wrapper |
| Every interface applies the same rules | No difference between the four new interfaces in the corpus |

Bare Python starts and exits in 10.2 ms on the same machine, so isort's help
costs about 5 ms more than that.

## Starting a command

Medians of 30 samples, in milliseconds. Each answer was compared with today's.

| Case | Today | Shared core |
| --- | --- | --- |
| isort help | 95.6 | 15.4 |
| isort version | 93.5 | 13.8 |
| isort, unknown option | 94.4 | 13.9 |
| isort, bad value | 94.0 | 13.9 |
| isort, sort stdin | 101.1 | 93.3 |
| isort, check a file | 101.4 | 94.3 |
| Small command, read live from its function | 43.5 | 36.0 |
| Small command, saved | | 12.5 |
| The same, in an application that imports typing | | 22.2 |
| The same, with three rules | | 22.5 |

**Real isort runs gain about 7 ms, not 80.** isort's own imports take the rest.
Only answers that never reach the application are fast.

**A saved command must be saved.** Editable installs, and commands nobody saved,
read the function live and take 36 ms.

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

- **A stale saved command falls back.** It compares a cheap fingerprint of the
  function at start: names, which are required, annotations and rules. If they
  differ it warns on stderr and reads the function live. A changed default or
  the body of a custom rule needs no warning, because the function and its rules
  always run as they are now. Changed help text, and with stringized annotations
  a limit changed behind a type alias, are seen only by
  `python -m hug save ... --check`, so run that in CI.
- **Saved commands survive a Hug upgrade.** They depend on a format number, not
  on the exact version. An unknown format also falls back to the live function.
- **Errors do not repeat a sensitive value.**
- **JSON dates may carry an offset, typed ones may not.** This matches today's
  full package.

## Not tested

Windows, macOS, ARM, musl, PyPy, free-threaded Python and CPython 3.13. The CI
step in `.github/workflows/runtimes.yml` has never run. pipx, `uv tool` and lock
files. isort's own test suite on the new packages. Timing on another machine or
from a cold disk. No independent review of Stage 1 has been made.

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

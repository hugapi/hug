# Shared core: evidence from Stage 2

Measured on 31 December 2026 for Stage 2 of [the shared core
goal](../SHARED_CORE_GOAL.md). Linux x86-64, CPython 3.12.16 unless stated, 32
processors. Baseline means the full package before this work, commit 69abe8ff8.
The [guide](../docs/shared-core.md) explains how to use the packages.

## Gates

| Gate | Result |
| --- | --- |
| Full Python suite with hug[dev] | All 467 test files pass from installed wheels, outside the checkout |
| Full Rust suite | `cargo test --workspace` and clippy without warnings |
| Offline install from a folder of wheels | `hug`, `hug[cli]`, `hug[dev]`, with pip and uv. `tools/check_wheel.py` passes |
| No file with two owners, one identity per class | Nothing in hug-dev replaces a name of the core or of hug-cli. A test compares the tables |
| Mismatched versions are refused | On import, and by both installers |
| Example applications with only what they declare | Five packages. The other 109 files load with hug[dev] alone, except 22 that need something more |

`tools/check_examples.py` names those 22 and what each needs. A third of them
need a package from the same folder, and the rest a library, a token or an
argument.

## Sizes and times

| Wheel | Compressed |
| --- | --- |
| hug | 30.0 KB, of at most 50 |
| hug-cli | 20.6 KB |
| hug-dev | 15.2 MB, and the baseline was 15.1 MB |

Medians of 20 runs in milliseconds, or 30 for isort.

| Case | Baseline | Now |
| --- | --- | --- |
| Python alone | 10.6 | 10.6 |
| `import hug`, full toolkit installed | 20.7 | 10.8 |
| `hug.Group()` or `hug.get` with the full toolkit | 45 | 48 |
| A group's own `main()`, one command | 89.2 | 67.3 |
| `hug run app.py double 2` | 100.9 | 99.9 |
| `hug check app.py` | 1.6 | 1.8 |
| isort help, saved | 94.2 | 16.0 |
| isort version, unknown option, bad value, saved | 92 | 14.3 to 14.5 |

`hug.local` with one rule before and one after costs 2.4 µs a call. It was 183 to
185 µs. 83,926 isort command lines and help pages, compared with the hug-cli of
before Stage 1, show no difference.

## From Hug 2.7 and back

`tools/check_hug2_upgrade.py` installs the real 2.7.0 and 2.7.3, upgrades to
`hug`, `hug[cli]`, `hug[dev]` and `hug-dev`, and returns, with pip and with uv. No
file is lost or left behind. The `hug` command is the new one with hug-dev and
absent without it.

- To go back, remove hug-dev and hug-cli first. Hug 2.7 does not know them.
- Plain `pip install -U hug` gives the core only. Every name of 2.7 that Hug 3 has
  then says what to install.

## What behaves differently from the baseline

- **Only True permits.** A `requires=` check that returned nothing used to pass.
  The ready-made checks of `hug.auth` return True.
- **A whole number is never rounded to a float.** 2**53 + 1 is an input error in
  Python, in the native server, over MCP and in managed calls. The JSON decoder
  rounds integers beyond 64 bits before Hug sees them, so the server reads
  their digits again.
- **One hug.Group.** A group's name counts where it is included or mounted.
  `include(name=)` replaces the child's name, and two different groups cannot
  share one. A command in a group prints its result.
- **Renamed.** The `hug.local` of Hug 2 with its settings is `hug.managed`.
  Running a saved command is `hug.run_saved`.
- **Examples may hold lists and large integers.**
- **Blank text** means the same to required_if as to NonEmpty.

## Found on the way

- On Python 3.14 alone, `24:00` was read as midnight, and a date with `T24:00` as
  the next day. Both are refused now. Only running the rules on several Python
  versions showed it.
- A default beyond 64 bits stopped the server with a bare OverflowError. It now
  names the input.
- `tests/check_inventory_cli.py` had expected old messages, because nothing ran
  it. `tools/check_examples.py` does.

## Still open

- **The command host of hug-dev keeps a parser of its own.** hug-cli's parser
  answers when a group needs nothing else. Otherwise, as with `hug run`, a few
  spellings and messages differ. `tests/corpus/differences.py` lists each one as
  open. No stage of the goal removes them yet.
- `hug.CLI` reports a result beyond 64 bits as an error after the function ran.
- Managed calls read dates with Python's own parser, so `24:00` still depends on
  the Python version there.
- `hug check` does not see needs outside the interfaces, such as hug[templates].
- pyright warns (reportMissingModuleSource) about `import hug.store`, though it knows the types.
- The older hug-core, hug-http, hug-mcp and hug-tui builds are unchanged. Stage 3
  replaces them.

## Not tested

Windows, macOS, ARM, musl, PyPy, free-threaded Python and CPython 3.13. None of
the changed CI workflows has run. On 3.11 and 3.14 the package tests, the random
comparison and eight files of the full suite ran, and not the rest. Browser
tests, Studio, Flutter, the mobile and portable builds and the optional
extensions did not run against these packages. Nobody has reviewed this stage.

## Reproduce

```sh
python tools/build_hug.py $WHEELS
python tools/check_wheel.py $WHEELS
python tools/check_examples.py $WHEELS
python tools/check_hug2_upgrade.py $HUG2 $WHEELS   # hug 2.7 and its dependencies
# In an environment with hug[dev] installed:
python -I -m unittest discover -s tests
python -I research/shared-core/measure_local.py
```

[Stage 1](shared-core-stage-1.md#reproduce) has the isort commands.

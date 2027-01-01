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

A script, now removed, installed the real 2.7.0 and 2.7.3, upgraded to `hug`,
`hug[cli]`, `hug[dev]` and `hug-dev`, and returned, with pip and with uv. No file
is lost or left behind. The `hug` command is the new one with hug-dev and
absent without it.

- To go back, remove hug-dev and hug-cli first. Hug 2.7 does not know them.
- Plain `pip install -U hug` gives the core only. Every name of 2.7 that Hug 3 has
  then says what to install.

## What behaves differently from the baseline

- **Only True permits.** A `requires=` check that returned nothing used to pass.
  The ready-made checks of `hug.auth` return True.
- **A check belongs to the group, not to the function.** So do `callback=` and
  the check of one route or command in a group. Whoever offers the same function
  elsewhere gives the checks there. A command and a route of one function no longer
  share a check, `hug.call` asks none of a group, and MCP accepts the function. A
  check given to `@hug.managed`, or to a decorator outside a group, belongs to the
  function and holds on every interface. Hug does not run a function alone when a
  guarded group in its module has it.
- **One hug.Group.** A group's name counts where it is included or mounted.
  `include(name=)` replaces the child's name, and two different groups cannot
  share one. A command in a group prints its result.
- **Renamed.** The `hug.local` of Hug 2 with its settings is `hug.managed`.
  Running a saved command is `hug.run_saved`.
- **Infinity is a float input, and NaN is not.** The words `inf` and `-inf` work in
  commands, queries and forms, and the value works in Python and as a default.
  Range applies to it. JSON has no infinity, so a body and MCP refuse it. A number
  too large for a float is refused, not turned into infinity. Managed calls and
  `hug.types.float_number` used to accept NaN. The message now says "a number".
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
- `pip install --no-deps` over Hug 2.7 loses the `hug` command, because pip picks
  the order and may remove 2.7 last. Uninstall 2.7 first. Ordinary installs with
  pip and uv keep it.
- hug-dev refuses `x: float | None = inf` and names the input. Without `None` the
  default works. hug-cli alone runs both.
- A managed call does not check a plain `float` result, so it can return infinity
  or NaN. `hug.local`, commands, HTTP and MCP refuse both.
- A blank number in a form means the default when that default is infinite, because
  the form cannot show it. Any other blank number is refused.
- `hug.Option(choices=)` on a command of a group works with hug-cli alone. With
  hug-dev installed the group refuses it and points to Literal.
- The TUI explorer and the desktop app still ask for a finite number.
- `abbreviate=` of one command stops working in `group.main` when another command
  needs the runner of hug-dev. This is older than the stage.
- Numbers inside a Pydantic model, a `dict[str, float]` or a nested list may be NaN
  or infinite, also as JSON text. Pydantic's own rules apply there.
- `hug.call` and `hug.managed` do not check a default, so it can be NaN.
- hug-dev runs a command's `callback=` before the checks of its groups. This is
  older than the stage and now documented.
- Passing a function itself to `hug.CliRunner` or `hug run` only looks for groups in
  the function's own module. A group elsewhere is not seen.
- Providers, `security=`, `response_model=` and similar settings of one binding still
  mark the function, and MCP refuses it. They change what it gets and returns.
- `hug check` does not see needs outside the interfaces, such as hug[templates].
- pyright warns (reportMissingModuleSource) about `import hug.store`, though it knows the types.
- The older hug-core, hug-http, hug-mcp and hug-tui builds are unchanged. Stage 3
  replaces them.

## Not tested

Windows, macOS, ARM, musl, PyPy, free-threaded Python and CPython 3.13. None of
the changed CI workflows has run. On 3.11 and 3.14 the package tests, the random
comparison and eight files of the full suite ran, and not the rest. Browser
tests, Studio, Flutter, the mobile and portable builds and the optional
extensions did not run against these packages.

## Review

A model other than the author read this stage and ran probes. It found no way
past a check. Everything below is fixed and has a test, unless it says otherwise.

- `group.main` and `CliRunner` disagreed about a check on another command of the
  same function. The first fix also took the check from `hug.call` and routes. A
  test of `hug.call` caught that, and a new one covers every interface.
- `hug check` missed needs in some branches and settings, and reported some that
  were not there.
- The tools that upgrade from one Hug 3 to another did not know the three wheels.
- Smaller ones: a number too large for a float raised OverflowError, thousands of
  leading zeros were refused, `group.cli(123)` was accepted, a missing `hug.MCP`
  named the wrong package, and the upgrade check accepted any retired name. Made
  strict, it found that `hug.exceptions` of Hug 2 did not load. It does now.

The reviewer did not run the full suite, build the Rust code or try another
Python or platform.

After the review the maintainer decided two things. A float accepts any whole
number, as Python does, so the refusal of 2**53 + 1 from this stage is gone. And
upgrades are no concern, since hardly anyone uses Hug 2 and nobody Hug 3. The
workflows for Hug 3 upgrades and the check from Hug 2.7 are removed.

A second review by the same model did not sign off. It reproduced these, and each
is fixed and has a test:

- A check with an optional `context=None`, `module=None` or `**settings` got these
  from `CliRunner` and not from `group.main`, so one could run what the other
  refused. Now the runner of hug-dev handles such a group. hug-cli alone refuses
  the check when it starts.
- A function added with `Group.add` to a group that later joined a guarded one
  was not marked, so MCP offered it. Neither was an object that can be called.
- `Group.add("cli", ...)` did not pass its check to routes and managed calls, and
  `CliRunner` ignored its settings. It now does what `group.cli` does.
- `hug check` forgot a name before it read the decorators, defaults and values
  that use it, and did not forget one that a loop or another import took.

A third review did not sign off either. These are fixed and have a test:

- A command added with `Group.add("cli", ...)` was listed as if it stood alone, so
  `hug run` ran it without the check of its group. A function guarded through
  another interface could also be run alone, by `hug run`, `CliRunner`,
  `CLI(default=)` and `CLI.publish`.
- A check with `*context` or a wrapped built-in was called in two ways.
- A guarded group failed on a built-in, a frozen object or one with slots.
- A saved command of a group that later gained settings of hug-dev ignored them.
- `hug check` missed type parameters and annotations without a value, and did not
  forget a name that `except ... as` or `match` took.

Then the maintainer decided that a float input accepts infinity and not NaN.

A fourth review, of those fixes and that rule, did not sign off. It confirmed
that no handler gets the text "inf", on any interface. Fixed, each with a test:

- NaN as a *default* had begun to work with the rule about infinity. It is refused
  everywhere, by the core too.
- A guarded function could run alone through `hug.local(function)` or
  `CLI(commands=[function])`. Both see the mark now, also through other wrappers.
- hug-cli and `hug.local` did not hold a default to its own Range, Length or
  choices, as hug-dev does. They do now, so each interface on the core will.
- MCP blamed the tool, not the argument, for "inf" and "nan" as text.
- `--x -inf` needed an equals sign, `Decimal("1e400")` became infinity, and
  `hug check` mixed the names of `match` cases.

A fifth review did not sign off. It found that a saved command did not check a
default that was edited later, which is fixed: it checks the live default at each
start. An integer default too large for a float and one outside
`hug.Option(choices=)` are refused too. Its other two blocking findings listed a
dozen ways to offer a guarded function without the policy of its group. Each round
had found more, because marks on functions stood in for a rule. The maintainer
chose the rule: a check belongs to the group. The marks are gone. A probe of each
interface then found that `hug.table` never asked a function's own check. It
refuses such a reader now.

A sixth review found that no interface skips the check, callback or finish of a
group. It did not sign off, for three edges that are fixed and have tests: what
`@hug.managed(requires=)` returns did not show its check to a table or to another
wrapper, a default outside `hug.Option(choices=)` passed in a saved command or
under a sensitive name, and a group that was filled after another one with
`provide=` included it did not mark its functions.

A seventh review found the same two faults in other combinations of decorators
and groups. Marks were copied from a function to its wrapper, case by case. Now
each reader looks through all layers of a function, so a copy is not needed, and a
test goes through the combinations.

**The eighth review signed off Stage 2.** Its four small follow-ups are done,
except that a check on the `__call__` method of a class is not seen when an
object of the class is registered. Put the check on a function.

## Reproduce

```sh
python tools/build_hug.py $WHEELS
python tools/check_wheel.py $WHEELS
python tools/check_examples.py $WHEELS
# In an environment with hug[dev] installed:
python -I -m unittest discover -s tests
python -I research/shared-core/measure_local.py
```

[Stage 1](shared-core-stage-1.md#reproduce) has the isort commands.

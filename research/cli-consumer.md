# Cruft as an installed command

Compared Cruft main `104f1fb` with `experiment/hug3` at `83aae7e` in
separate CPython 3.12 environments on Linux x86-64. Both source trees
came from Git archives. The experiment installed the local Hug wheel
directly and installed Cruft without resolving the sibling source.
The tested wheel SHA-256 was
`cffef7366fc0162dec5a43ec2160198c81c7fa45abc6fa30ea3c1b2578686d92`.
No change to Cruft or distribution of either package was required.

## What worked

With pytest 7.4.4, Click 8.1.8, Cookiecutter 2.6.0 and Rich 13.8.1,
main passed 206 tests and the experiment passed 218. Both emitted the
same deprecation warning for `pytest.warns(None)`. Pytest 9 rejected that
call. Main used Typer 0.15.1. An exploratory run with newer dependencies
including Typer 0.34.0 failed main's interactive link test and changed
the bare-command exit to 2. Use the locked baseline for comparisons.

From the experiment root, `hug check cruft/_cli.py` succeeded without
importing it. `hug inspect cruft/_cli.py --commands --json` matched live
help and the ordered Python parameters for check (4), create (12),
diff (8), link (10) and update (14). This includes short names, aliases,
negative forms, JSON, paths and default provenance. Python keeps
`no_input=True` and `skip_apply_ask=True`. The CLI supplies false for
these options. Create returns a path in Python and suppresses that value
in the console. The other commands map booleans to exit status.

Both installations used disposable local Git templates. The following
results apply to the console scripts. Module execution also passed for
help and an attached project path. A local pre-commit system hook ran
the installed `cruft check` with filenames disabled.

| Invocation | Main | Experiment | Output and effects |
| --- | --- | --- | --- |
| bare `cruft` | 0 | 0 | Help on stdout, different layouts |
| `create -fy TEMPLATE` | 0 | 0 | Silent, created the file and state |
| `check -qp DIRECTORY` | 0, 1, 0 | 0, 1, 0 | Silent when current, behind, then current again |
| `check --quiet --quiet -p DIRECTORY` | 0 | 2 | Hug rejects duplicate scalars on stderr before execution |
| `diff -ep DIRECTORY` | 0 | 0 | Empty diff, no writes |
| `link -y -p DIRECTORY TEMPLATE` | 0 | 0 | Restored removed state without output |
| `update -yp DIRECTORY` | 0 | 0 | Success on stdout, content changed from one to two |
| existing directory without overwrite | 1 | 1 | Original file retained, diagnostic differs |
| missing state | 1 | 1 | Both name the missing state on stderr |

Piped answers selected the requested project name on both builds.
Closed stdin during Cookiecutter input exited 1 without creating a
project. Main reported an abort. Hug reported an unexpected failure.
Use `-y` for unattended creation. Hug's prompt controls apply to Hug
prompts, not to input performed by another library.

## Migration decisions before release

- Translate known Cookiecutter directory conflicts and aborts at the
  consumer boundary. For example, raise a public `hug.CommandError`
  asking the operator to choose another output directory. Hug deliberately
  withholds unexpected exception text. Do not automatically retry or
  overwrite. Use `--traceback` only on trusted data.
- `CruftError` now inherits Hug's public command error. Callers catching
  Click's exception or using its formatting methods need a compatibility
  decision. Catching Cruft's own error remains the portable path.
- Cruft moves from Python 3.7+ to 3.11+. Update the 3.8–3.10 CI jobs and
  document the supported interpreters. Hug supplies a native extension
  and executable. Verify wheels per OS and architecture, Docker builder
  and final image, and isolated Python hook installation. The system
  hook run did not exercise package resolution inside pre-commit.
- Replace the `hug==3.0.0a3` pin and `../hug` override, regenerate the lock
  and retest from distributions. Require a build containing the reviewed
  command composition, registration safeguards and clustered flag support.
  The local a3 metadata cannot identify it. The separately qualified a4
  branch does not imply those APIs. No published minimum version was
  established by this run.

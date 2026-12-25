# Check the installed editor against Hug

The [runtime suite](../tests/test_runtime.py) uses real executables and
disposable copies of [Hug's examples](../../examples). Run it on every
integration, including after either wheel changes. The standard-library
driver uses Python 3.11 or newer.

## Verify a wheel pair offline

Build both release wheels from the same checkout. Point `WHEELS` at an
absolute directory containing exactly the two builds for this platform.
From the checkout root, run the following in a POSIX shell.

```sh
ROOT="$PWD"
CHECK=$(mktemp -d)
python3.12 -m venv "$CHECK/both"
python3.12 -m venv "$CHECK/only"
"$CHECK/both/bin/python" -m pip install --pre --no-index --find-links "$WHEELS" hug-designer
"$CHECK/only/bin/python" -m pip install --pre --no-index --find-links "$WHEELS" hug
cd "$CHECK"
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -I "$ROOT/designer/tests/test_runtime.py" -v
```

Keep the combined environment for `hug design` and point the live worker at
the clean Hug-only installation. The suite checks that the second interpreter
cannot launch the editor, then submits a form through that worker. Leaving
the variable unset tests both products together and omits this independence
check. The environment choice is part of the result.

In a development build, set `GUIBUILDER_BIN` to the absolute path of the
native editor to bypass the optional launcher. This tests the service and
persistence, leaving package installation and launch unverified. With just
Hug installed and no override, the designer cases skip. Any skipped editor
case means the paired release check is incomplete.

## What the checks prove

- In a project whose import and writer each leave a distinct marker, the
  editor previews, reviews, saves and reopens a design without producing
  either marker. Hug's own preview must return identical HTML. It has no
  submission form and rejects POST. Only the reviewed TOML may appear.
- The trusted shipping fixture is checked byte for byte before executing
  it. Live form checks submit one invalid value and one domestic quote.
  They compare the restored form excluding its session token. The Python
  signature and quote, CLI help, invalid input and quote, OpenAPI and JSON
  results must survive editing and deletion of the companion.
- Changed drafts and external edits invalidate a pending save. A manual
  parameter rename produces a stale-key diagnostic. Updating the companion
  by hand restores the preview. The temporary file stays untouched by
  inspection throughout.
- Static checks select the actual shipping, CSV, PNG and board functions
  with interpreter discovery disabled. The PNG fixture accepts base64 text.
  The board case exercises the isolated composer. It cannot establish the
  behavior of a registered page, a file upload or persistent application
  state.

For separate framework checks, follow [Hug's contribution
guide](../../CONTRIBUTING.md) and [browser instructions](../../browser_tests/README.md).
Run the two test directories in **separate** discovery commands. Each has a
module named `test_runtime`.

## Installed pair on 25 December 2026

All eight checks passed on the [recorded Linux wheel
pair](../benchmarks/startup.md#first-installed-pair) using the real
`hug design` launch command and a separate Hug-only worker. In addition
to the form checks, project selection distinguished two functions with the
same name, skipped a private helper and honored an empty `__all__`. A local
`hug_designer.py` could not shadow the installed editor. Missing or foreign
origin and token values and a wrong Host received HTTP 403. The editor
rejected private fields, handler keys, incomplete or duplicate field order
and multiline labels without writing to disk. This exercises specific
denials. It does not certify a hostile multi-user environment.

Hug's separate verification on that framework revision passed formatting,
Clippy with warnings denied and 67 workspace tests using Rust 1.100.1.
The CPython 3.12 installed suite ran 384 checks with nine skips. Seven
opt-in editor checks passed in a separate experimental build. The deferred
annotation and optional conventional comparison cases were outside this
run. The framework's Chromium suite passed 30 checks, skipping a WebKit-only
probe. These framework results cover Hug's existing browser interfaces.
Manual editor accessibility and browser evaluation require their own evidence.

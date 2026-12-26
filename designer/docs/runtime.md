# Check the installed editor against hug

The [runtime suite](../tests/test_runtime.py) uses real executables and
disposable copies of [hug's examples](../../examples). Run it on every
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
"$CHECK/both/bin/python" -m pip install --pre --no-index --find-links "$WHEELS" hug-studio
"$CHECK/only/bin/python" -m pip install --pre --no-index --find-links "$WHEELS" hug
cd "$CHECK"
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -I "$ROOT/designer/tests/test_runtime.py" -v
```

Keep the combined environment for `hug design --web` and point the live worker at
the clean hug-only installation. The suite checks that the second interpreter
cannot launch the editor, then submits a form through that worker. Leaving
the variable unset tests both products together and omits this independence
check. The environment choice is part of the result.

In a development build, set `GUIBUILDER_BIN` to the absolute path of the
compiled `hug-studio` executable to bypass the optional launcher. This tests the service and
persistence, leaving package installation and launch unverified. With just
hug installed and no override, the editor cases skip. Any skipped editor
case means the paired release check is incomplete.

## What the checks prove

- In a project whose import and writer each leave a distinct marker, the
  editor previews, reviews, saves and reopens a design without producing
  either marker. hug's own preview must return identical HTML. It has no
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

For separate framework checks, follow [hug's contribution
guide](../../CONTRIBUTING.md) and [browser instructions](../../browser_tests/README.md).
Run the two test directories in **separate** discovery commands. Each has a
module named `test_runtime`.

## Installed pair on 25 December 2026

All eight checks passed on the [recorded Linux wheel
pair](../benchmarks/startup.md#first-installed-pair) using the real
`hug design --web` launch command and a separate hug-only worker. In addition
to the form checks, project selection distinguished two functions with the
same name, skipped a private helper and honored an empty `__all__`. A local
`hug_studio.py` could not shadow the installed editor. Missing or foreign
origin and token values and a wrong Host received HTTP 403. The editor
rejected private fields, handler keys, incomplete or duplicate field order
and multiline labels without writing to disk. This exercises specific
denials. It does not certify a hostile multi-user environment.

hug's separate verification on that framework revision passed formatting,
Clippy with warnings denied and 67 workspace tests using Rust 1.100.1.
The CPython 3.12 installed suite ran 384 checks with nine skips. Seven
opt-in editor checks passed in a separate experimental build. The deferred
annotation and optional conventional comparison cases were outside this
run. The framework's Chromium suite passed 30 checks, skipping a WebKit-only
probe. These framework results cover hug's existing browser interfaces.
Manual editor accessibility and browser evaluation require their own evidence.

## Clean install at b560ba7a

On 25 December 2026 the [offline installer check](../tools/README.md)
rebuilt both wheels from the files at `b560ba7a` in a directory with spaces
in its name. The build used Rust 1.100.0, cached Cargo dependencies and
CPython 3.12.16 on Fedora Linux x86-64. All eight form and four
[page](layout.md) checks passed, including a separate hug-only worker.
Reinstalling the same editor version preserved the reviewed shipping
design. Removing the editor left the Python source and companion intact
and hug still reported the saved button. An upgrade from an older editor
version remains untested.

| Linux wheel | Bytes | SHA-256 |
| --- | ---: | --- |
| hug 3.0.0a2, cp311-abi3 | 5,224,277 | `693801608a259fe673990d8809a0c20ab74cb092976f3727760df5031598df18` |
| hug-studio 0.1.0a1, cp312-cp312 | 2,985,581 | `bb23c6254b11dbfd32be9f26c472a47eb5738db2d86d45365101648318948c62` |

The framework checks used a separate build of hug `1be1b99c` with SHA-256
`071e4fb31861af3182deacc5f0c030148d1210d748e07d5d99d6327ec983f719`.
All unpacked wheel members were byte-identical to those in the table.
Ruff checked 169 files. Rust 1.100.1 passed formatting, Clippy with
warnings denied, 84 workspace tests and 21 Python extension tests.

| CPython | Framework cases | Passed | Skipped |
| --- | ---: | ---: | ---: |
| 3.11.15 | 414 | 392 | 22 |
| 3.12.16 with Jinja2 and Pillow | 414 | 405 | 9 |
| 3.14.10 | 414 | 393 | 21 |

The minimal 3.11 and 3.14 installs skipped 13 optional rendering and
script checks covered on 3.12. The deferred annotation check passed on
3.14. A separate experimental build passed the seven gated editor checks.
The conventional comparison also passed in a separate 3.12 environment
with FastAPI 0.168.4 and Uvicorn 0.58.0. Chromium with axe passed 30
framework browser tests and skipped one WebKit-specific case. These
results apply only to the named builds on Linux.

## Check the editor in a browser

Run the [editor suite](../tests/test_editor.py) from the checkout root in
an environment with both wheels installed. The test needs local Playwright
browsers. Point `HUG_AXE_JS` at a trusted copy of axe-core 4.10.3 to include
the automated accessibility scan. Without that variable the scan is skipped.

```sh
python -m pip install --only-binary=:all: playwright==1.66.1
python -m playwright install firefox webkit
export HUG_AXE_JS="/absolute/path/to/axe.min.js"
GUIBUILDER_BROWSER=firefox python -IB designer/tests/test_editor.py -v
GUIBUILDER_BROWSER=webkit python -IB designer/tests/test_editor.py -v
```

On 25 December 2026 all 11 cases at `635e67b2` passed separately on
headless Firefox 162.0.1 and WebKit 27.2 with axe enabled. At `e5e7b266`
both engines also passed the expanded 12-case suite, including an
explicitly chosen [field repair](repair.md). The tests
covered keyboard editing, drag and drop, source review, two windows,
external changes, opaque code, inert examples and five viewport widths
from 320 to 1440 pixels. The automated scan ran at 320 and 1440 pixels.
Manual keyboard and assistive technology evaluations remain separate.

These were Playwright's Ubuntu fallback builds on Fedora Linux x86-64,
with CPython 3.12.16. The temporary WebKit bundle used the Ubuntu 24.04
ICU 74, libjpeg-turbo8 and libmanette libraries. No system packages
changed. The builds do not establish behavior in Safari or on mobile
devices. Use the wheel hashes to distinguish these runs from the earlier
installation checks.

| Wheel | SHA-256 |
| --- | --- |
| hug at `a223d906` | `c109d0e7da2389ec00240c11dcd485baa08046808db655a55360f2d4ddf6c78d` |
| Editor, 11 cases | `70046f8ba1d2878db238bfa5455af672b8d5a3e510e63e3ce082c1b0052b7824` |
| Editor, 12 cases | `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8` |

## Opening the editor

Use `hug design --web . --no-open` to copy the printed private link into a local
browser yourself. Keep the entire link private. Automatic opening uses the
system desktop utility at a fixed location outside the launch directory
with a restricted environment. It ignores custom `BROWSER` commands and
project programs on `PATH`. If the utility is unavailable, the printed
link still works while the editor is running.

## Lowercase name and paired installation

On 25 December 2026 the Linux x86-64 build at `3642eadb` included hug
`2a055d8f` and the optional editor. The [installation checker](../tools/check_install.py)
verified the following pair offline under CPython 3.12.16 and 3.15.2.
Each environment passed 133 checks and a dependency check after removal.
A separate CPython 3.12 run with Chromium passed 220 installed tests.

| Distribution | SHA-256 |
| --- | --- |
| hug | `e0588f4931b73c7a7979e81be4c65c364cd4ee429fee0e3bb8f326cabff86579` |
| hug-studio | `9b9fb27736d5e432247d6ceda56a810c3e2f1b012708fb789c857c406ad661ed` |

The CLI prints “Open hug studio” in `hug design --help`. The editor
title and package summary use the same lowercase name. Generated apps
keep their own titles. Existing recovery files retain the original prefix
so interrupted edits can still be detected.

## Rejected requests

A [Windows run](https://github.com/hugapi/hug/actions/runs/51828587131/job/160231881845)
at `5e3f4d62` reported WinError 10053 while waiting for a forbidden
response. Closing with unread data can reset a Windows socket. The
editor follows the same approach as hug's HTTP adapter. After denying
a request on its headers, discard up to 256 KiB for at most 500 ms.
The request never reaches the action parser. Return an empty 403.
An incomplete or oversized transfer may still lose its connection.

The [installed checks](../tests/test_runtime.py) keep the original
wrong host, origin and token cases and exercise separately sent headers
and bodies, malformed JSON and an unfinished upload alongside an
authorized request. Both tests passed on Linux x86-64 with the local
development pair. The [hosted Windows rerun](https://github.com/hugapi/hug/actions/runs/51830215364/job/160237054877)
passed at `bc3e86af`. One pass leaves the frequency of intermittent resets unknown.

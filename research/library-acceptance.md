# A package that records every import and call

Hug 3.0.0a2 passed the [studio parcel ledger fixture](https://github.com/hugapi/hug/blob/26ce628957f757f5e68d5ea6afcd308e047a336d/designer/research/acceptance/library_explorer_fixture.py)
on Linux x86-64 with CPython 3.12.16 and 3.15.2. Each interpreter used a
fresh offline virtual environment in a temporary directory with spaces.
The four upstream fixture checks also passed in the build environment.
They include positive controls that actually trigger the logs.

| Artifact | SHA-256 |
|---|---|
| Hug desktop83 Linux abi3 wheel | `aeded7ec6ad2b380dc3e408049bf8f09b2fd60ff7d0685be7a990b8cc51d2d5f` |
| Generated parcel ledger 1.0.0 wheel | `4ab6979967e0c9d7403e30199e008c55d7f4173d838088b800cc724e9ea89888` |

## Repeat the exercise

Use studio revision `26ce628957f757f5e68d5ea6afcd308e047a336d` and the
selected Hug wheel. In a fresh temporary directory copy only the fixture
builder and its test from `designer/research/acceptance/`. Run the fixture
tests first, then build the disposable package. The commands below assume
a POSIX shell and an absolute `HUG_WHEEL` path.

```sh
python -IB test_library_explorer_fixture.py
python -B -c 'from pathlib import Path; from library_explorer_fixture import build; build(Path.cwd())'
python -m venv venv
venv/bin/python -m pip install --no-compile --no-deps --no-index "$HUG_WHEEL" parcel_ledger-1.0.0-py3-none-any.whl
export HUG_PYTHON="$PWD/venv/bin/python"
export PARCEL_LEDGER_EVENTS="$PWD/.parcel-ledger-events"
hug="$PWD/venv/bin/hug"
installed=$("$HUG_PYTHON" -IB -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
root="$PWD/source"
"$hug" library parcel_ledger.calculate_shipping --root "$root" --json
"$hug" web parcel_ledger --library-root "$root" --no-open
```

Stop each local server before launching another. Repeat with
`root="$installed"`. Set the same event directory for all child processes.
Use `tools/check_wheel.py --installed` from the Hug checkout with the venv
interpreter to confirm the installed Hug files. We checked each generated
package against the builder's byte snapshot before and after the trial.

## What changed the logs

* With both packages present, unqualified inspection from the temporary
  directory selected the installed copy. From `source/` it reported an
  ambiguous origin. Both explicit roots identified
  `parcel_ledger.rates.parcel.quote` as the definition of
  `parcel_ledger.calculate_shipping`. The package and its nested rates
  module were readable. An unrelated module URL returned 404 and POST
  to the catalog returned 405.
* The suggestions identified Google-style `weight` as float and
  `international` as bool. The label function retained its stub signature
  and Sphinx suggestions. For the letter quote, NumPy documents an int
  sheet count while the arithmetic suggests float. Both suggestions
  reported a conflict.
* The typo `parcel_ledger.qoute`, private `dispatch._private` and
  unexported `rates.parcel.internal_rate` failed before import, even with
  explicit trust. Both event logs remained empty throughout browsing.

Only then open the reviewed form, once per root.

```sh
"$hug" web parcel_ledger.calculate_shipping --library-root "$root" --type weight=float --trust-library --no-open
```

Each launch logged only `parcel_ledger`, `parcel_ledger.rates` and
`parcel_ledger.rates.parcel`, in that order. GET left the call log
unchanged. With the form's own cookie and CSRF token, requests with a
foreign Origin or Host returned 403 and an invalid weight returned 400.
None called the function. Submitting 10 with international checked returned
45.0 and appended exactly one `parcel_ledger.rates.parcel.quote`.
All nine package entries matched the original snapshot on both roots.
These were automated CLI and loopback checks. They do not establish
manual studio usability or results on macOS or Windows.

## Portability checks for the next build

The Qt stage in `.github/workflows/hug3.yml` discovers `test_desktop*.py`.
The browser regression now lives in
`test_desktop_library_browser.py` (`7d29a570:tests/test_desktop_library_browser.py`),
separate from the lending application. Exercise the typed field, Tab to
trust, a failed import, and closing the browser while the trusted child
still has an open form. Use the offscreen platform for automated checks.

After desktop83, the resolver changed to compare only the selected root
by filesystem identity. A Rust canonical Windows root may have a verbatim
prefix absent from Python's search path. On macOS a directory alias can
also give the same root two spellings. A different directory must still
fail before package import. Inside the root, keep the expected module
names and reject linked files, linked packages and reparse points.
[`test_library_resolution.py`](../tests/test_library_resolution.py) checks
links on Linux. Its Windows test creates a temporary directory junction
and checks that an ordinary sibling still resolves through a verbatim
root. Windows and macOS runners are needed to verify their actual paths.
The compiled square root test requires a file-backed math extension.

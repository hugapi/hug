# Protocol 26 owner kit

This private Linux x86-64 kit supersedes the [browser-default kit](studio-pair.md)
for trial runs. It contains development wheels and three examples.
No distribution was published. The matching CPython 3.12 installation
uses separately provided Qt Essentials and shiboken6 6.12.1.

## Numeric correction kit

Use a fresh extraction of `target/paired26f/hug-owner-linux-x86_64.zip`.
Run `hug ui calculate_shipping` for a desktop window. Add `--web` for the
browser. Entering `1,25` should keep the input visible for correction.
Replace it with `1.25` for a domestic quote of 1.5625.

| Artifact | SHA-256 |
| --- | --- |
| Core at `70157f9e` | `910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d` |
| hug studio at `cc72f1a9` | `33ca76caa5ba6680a39584da553c4ea8ff15bcbdf834b7bbc87a2a6c2ac32ac8` |
| Archive | `d90951a33bb82643a112d50b36d05a4794ac7cd87d880ec31ffb3a0bce8df82c` |

The [combined checks](../packaging/candidate.md) passed on Linux with the
same Qt dependencies as that guide. The studio archive used the renderer
at `f7e9e1ad`. Its inert previews opened in Qt and on the web. Both wheels
installed offline from the extracted kit. For weight 10 the CLI returned
12.5 and 45.0. The supplied interface fixtures passed and a temporary
copy with a custom label passed an additional native case. All seven
original checksums matched afterwards. These are automated checks only.

## Previous kit before decimal correction

The following results apply to `target/paired26d/hug-owner-linux-x86_64.zip`.
This kit includes the shipping test file and the [reproduced core](../packaging/reproducibility.md#protocol-26-with-shared-empty-and-warm-cargo-targets)
from `36f9d8ac`. Check the digest because earlier builds use the same
version and protocol.

| Artifact | SHA-256 |
| --- | --- |
| Core | `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f` |
| hug studio | `3eb31770497e20c0c107f8127ef744d82a31a88c5a7c1350e7ac2bb7417eed40` |
| Archive | `c2274f6fe5f3fbbba8e88394d4303278ef8b2e546af5ea48616e083e5023aeed` |

Both editor previews passed. From a fresh extraction the offline
installation and dependency check succeeded. The shipping commands
returned 12.5 and 45.0. The four supplied cases passed, then the
international quote passed on offscreen Qt with a customized Weight
label in a separate copy. All seven original checksums matched after testing.

## Earlier kit

The following results apply to `target/paired26c/hug-owner-linux-x86_64.zip`.

| Artifact | SHA-256 |
| --- | --- |
| Core development wheel | `a185b875c4992d61c20c62c007c515d881dd33183ecd047eea00457932b4b523` |
| hug studio | `c37a5654610cc2ff263c23e5c5672ce70e1637498a4605ac4a6dd63eaf1071aa` |
| `target/paired26c/hug-owner-linux-x86_64.zip` | `df51dce6f28bfa2a851de23820346edebef13c82a451f96cfc4475a168c6cc1d` |

This pair uses the core runtime at `490ff126` and hug studio at
`ce5254ea`. The verifier checked both editor previews. In a fresh
extraction on CPython 3.12.16 both installation steps and `pip check`
passed, quotes returned 12.5 and 45.0, and the board passed strict
source checks. The offscreen desktop suite passed 117 cases with five
skips. No owner trial or spoken feedback is implied.

A second clean extraction without Qt passed in Chromium 161. Both
editor previews stayed inert. Browser shipping returned 12.5 and 45.0.
Posting a message retained email, cleared and focused text and persisted
one row through restart. The email stayed out of the redirect and public
table. Native launch without Qt explained installation and browser options.
All six extracted checksums matched again after testing.

## Installed editor rehearsal

This separate Linux x86-64 rehearsal leaves the owner kit unchanged.
CPython 3.12.16 with Qt 6.12.1 ran the editor tests from `f650391b`.
Each of the two core wheels passed 210 checks with the same editor wheel.

| Development wheel | SHA-256 |
| --- | --- |
| hug studio from f650391b | `3eb31770497e20c0c107f8127ef744d82a31a88c5a7c1350e7ac2bb7417eed40` |
| Core with native fixtures | `f3e4405b0abfec5eefca0305b06b4dda5219e1c85a90248c29c84a00edafaf69` |
| Core with live validation and polling changes at 36f9d8ac | `42d3b4874177d4259b642ef18edb78d6d3a9d030030e1b0f9f3e96ca73fa2a6a` |

Install each pair in isolation. From the editor checkout, use one process
per file as in the editor CI job.

```sh
export QT_QPA_PLATFORM=offscreen
for suite in designer/tests/qt_*.py designer/tests/test_studio_session.py designer/tests/test_native_run_runtime.py
do
    python -IB "$suite" -v || exit 1
done
```

The checks included native editing, clipboard, shared section extraction,
comparison with disk, review, conflict handling, recovery, managed runs
and round trips through the web editor API. The web API checks do not
establish browser interaction. An additional experiment with all Qt
modules sharing one process at this revision stalled on a dialog after
earlier failures. The editor team reproduced a modal window left open
by test teardown. Keep that experiment separate from the isolated results.

### Combined run after dialog cleanup

All 185 tests across the 21 `qt_*.py` modules passed in one process
in 22.252 seconds on Linux x86-64. The test sources came from
`git archive d3b5c77b`. That revision hides the typed-function review
dialog and schedules its deletion during teardown. The run used the
same hug studio wheel from `f650391b` above and a separate trial wheel
from `36f9d8ac` with SHA-256
`98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f`.
The two additional session and runtime test files in the isolated run
were outside this discovery pattern.

Install the pair with PySide6 Essentials and shiboken6 6.12.1 in a
fresh CPython 3.12.16 environment. From the extracted source root, run

```sh
unset HUG_PYTHON
QT_QPA_PLATFORM=offscreen timeout -k 10s 180s python -IB -m unittest discover -s designer/tests -p 'qt_*.py' -v
```

### Installed editor at d42f97e0

This separate Linux x86-64 check used the same `98c4716d` core and
fresh CPython 3.12.16 environments with Qt 6.12.1. The owner kit above
still contains the earlier editor.

| hug studio artifact | SHA-256 |
| --- | --- |
| Source archive | `b141dbe9d682ddea03a3388ac27caf9990360c32a8e637c8e0ec2e594cbc8af2` |
| Wheel | `faff39ea85bf899435ff33c5bdc079f4bfa0aecef42168db43798fa7ea4ed6ee` |

The editor's source checker verified 157 archive members against
`d42f97e0149c05b9cdb8beaa67d8bead5af9e647`. Both wheel payload checks
and `pip check` passed. All 39 core and 26 editor Python package files
including typing files matched the Git export. Running
[`verify_pair.py`](../tools/verify_pair.py) with `--qt` and no kit
output confirmed both the inert web preview and the native editor window.

The combined discovery command above passed all 205 tests across 24
modules in 25.693 seconds from `git archive d42f97e0`. The five
`qt_lifecycle_retention.py` cases covered repeated save and recovery,
queued dialogs, window closure and retiring page state. Separate runs
of `test_studio_session.py` and `test_native_run_runtime.py` passed 13
and 12 tests respectively. No tests skipped.

## Assemble a new kit

Place only the two trusted application wheels
in `wheelhouse/` and supply the two Qt dependencies separately. Run
from the repository with a fresh output path and a Python interpreter
with pip supporting `--python`.

```sh
python3.12 -IB tools/verify_pair.py wheelhouse/hug-*.whl wheelhouse/hug_studio-*.whl \
    --qt qt-wheels/pyside6_essentials-*.whl qt-wheels/shiboken6-*.whl \
    --owner-kit hug-owner-linux-x86_64.zip
```

The verifier checks both launch modes before writing the ZIP. It includes
only the examples, this walkthrough, checksums and the two verified wheels.
The embedded guide is part of the archive digest. Reproducing a historical
kit requires its original guide and examples.

## Earlier kit with accessible choices

The updated pair includes the [choice fix](native-combo.md) and the
hidden-page correction. Both previews passed with Qt Essentials and shiboken6 6.12.1.
The extracted files passed checksum verification and both installation
steps on Linux CPython 3.12.16. The commands below returned 12.5 and
45.0. The board passed `hug check --strict board.py`. The extracted
environment passed 117 desktop checks with five skips, including
the accessible dropdown, page selection and startup-hook regressions.

| Artifact | SHA-256 |
| --- | --- |
| Core development wheel with runtime at `91c95c69` | `37ffa437deb774de2b5127ac87aa6386ed19df3c4e44113e5f229e7eb96cb076` |
| hug studio at `ce5254ea` | `c37a5654610cc2ff263c23e5c5672ce70e1637498a4605ac4a6dd63eaf1071aa` |
| `target/paired26b/hug-owner-linux-x86_64.zip` | `ebb4430de24adde3fae562a343b254e8e6a57a4dc4d3e9da51e68645f3eee90d` |

## First protocol 26 kit

| Artifact | SHA-256 |
| --- | --- |
| Core built through the source archive at `a9ac8a21` | `d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b` |
| hug studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |
| `target/paired26/hug-owner-linux-x86_64.zip` | `abd029863219a2af70569b99b70499163d991318a48ac3e909f6fe7f534573d0` |

The [pair verifier](../tools/verify_pair.py)
confirmed the default native and explicit browser previews on this pair.
The disposable source stayed unchanged and its import marker stayed absent.
After fresh extraction, the checksums, both install steps, `pip check`,
both quotes and `hug check --strict board.py` passed. The installed
desktop suite ran 118 cases with 113 passing and five skips. Qt ran
offscreen. No physical display or owner feedback is implied.

### Frozen core checks

The same core wheel on CPython 3.12.16 passed 844 installed tests
with 137 skips in the non-Qt environment. Proxy interruption before
and after commit preserved acknowledged posts and refused stale forms.
Each browser suite discovered 105 tests. Chromium skipped four,
Firefox seven and WebKit six. WebKit also reproduced the expected
[script-free caret issue](webkit-fragments.md). The three separate
full Chromium 200% zoom checks passed.

This archive predates the [page selection fix](https://github.com/hugapi/hug/commit/2d523f1d)
and [accessible choice fix](https://github.com/hugapi/hug/commit/91c95c69).

## Inside the archive

<!-- owner-guide -->
# Try Hug and hug studio offline

Use a trusted copy of this Linux x86-64 kit with CPython 3.12, pip and
venv. Verify the archive digest separately. Extract to a new disposable
directory and open a terminal there. Use only fictional data. The editor
can write files and the apps run Python.

## Install the two local wheels

Check the files. Stop if any check fails. Always use a new environment
inside a fresh extraction. Pip can silently keep an older trial build
with the same version. Clear any interpreter override in this terminal
so Hug uses this environment.

```sh
sha256sum -c SHA256SUMS
unset HUG_PYTHON
python3.12 -m venv .venv
. .venv/bin/activate
```

Install Hug and Studio together.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse 'hug[studio]==3.0.0a2'
python -m pip check
hug --protocol
```

Expect `3.0.0-alpha.2+protocol.26`. You can use the browser commands
below immediately. The default desktop windows need a graphical session
and Qt.

The kit contains no Qt wheels. To add desktop support offline, put
trusted Linux wheels for PySide6 Essentials and matching Shiboken6 in
`qt-wheels/` beside `wheelhouse/`. The tested pair uses version 6.12.1
of both packages on Linux x86-64 with glibc 2.34 or newer. Run the
following in the activated environment.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse --find-links=qt-wheels 'hug[native,studio]==3.0.0a2'
python -m pip check
```

## Quote a shipment and edit its label

```sh
cd shipping
hug run calculate_shipping 10
```

Expect `12.5`. Pick one column below. Run one command at a time.
Close each desktop window or stop each web server with Ctrl+C before
continuing. If a browser stays closed, open the printed local address.
Keep editor links private because they allow project changes.

| Try | Desktop | Browser |
| --- | --- | --- |
| Open the calculator | `hug ui calculate_shipping` | `hug ui --web calculate_shipping` |
| Open hug studio | `hug design calculate_shipping` | `hug design --web calculate_shipping` |

Enter 10 and submit. Select International and submit again. Look for
12.5 and 45.0. Close the calculator. In Studio, change the Weight label
to **Weight (kg)**. Review the proposed change to `file.hug.toml` and
save. Close Studio and reopen the calculator to check the label. Close
it and confirm `hug run calculate_shipping 10 --international` prints
45.0. The shipping function in `file.py` should be unchanged.

## Check the change without opening a window

Read `file.calculate_shipping.hug.json`, then run
`hug test calculate_shipping --interfaces`. The four cases exercise
local Python, CLI and HTTP behavior, including a bad weight. The test
runs trusted code in disposable directories.

With desktop support installed, add this line immediately above
`"expect": 45` in the second case and rerun the command.

```text
"native": {"weight": "10", "international": true},
```

Look for a passing native check. It submits the offscreen form with
your saved label. The expected price stays the same. The Python
function works without the test file.

## Post a message

From `shipping`, run `cd ../board`. Inspect the page in Studio, then
close the editor and open the app.

| Try | Desktop | Browser |
| --- | --- | --- |
| Inspect the board | `hug design board.py:home` | `hug design --web board.py:home` |
| Run the board | `hug ui board.py` | `hug ui --web board.py` |

Use `reader@example.org` and a short message. Submit once. Look for
the new row, the retained email and the empty, focused message field.
The table shows the time and text. The local `board.sqlite3` database
also stores the email in plaintext. Close and reopen the board to check
that the message remains.

## Explore the other projects

Close the board. For a desktop sign-in example, run `cd ../library` and
`hug ui --native --sign-in books.py`. Enter `Demo Ada` to see books 7 and
8. Close and reopen with `Demo Lin` to see only book 7. Anyone can use
these fictional identities. Changes last only until the window closes.

From either `board` or `library`, run `cd ../blank` to start a project
with `hug design .` or `hug design --web .`.

Close the app before discarding this copy. For a clean start, extract
the original kit again. Run `hug docs --manual` for the offline guide.
<!-- owner-guide -->

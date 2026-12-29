# Check a form across Core and Studio

Build the Studio editor with the same shared Rust crates as Core. The
Flutter editor and its controls still come from Studio
`653a1b156e4b0364bf9e88d1de3aa5e716be1179`. Its original prebuilt wheel
can disagree with Core about adjacent stubs and snapshot placement.
The hug3 branch includes the paired editor in `designer/`. The compatibility
build reproduces that snapshot from the pin and patches, so later edits in
`designer/` need separate verification against the packaged editor.

From a full Git checkout on Linux x86-64, with Python 3.12, a Rust
toolchain, cached Cargo and Flutter dependencies, pip, setuptools,
setuptools-rust and wheel, run

```sh
trial=$(mktemp -d)
designer/compat/build-wheel.sh "$trial/editor" HEAD
cat "$trial/editor/revision" "$trial/editor/checksums"
```

Use the resulting Studio wheel in a disposable environment with Core
and the Flutter application renderer from that same HEAD. Keep a
second environment without Studio to check application-only behavior.
The script compares the staged source with the Git snapshot and records
its identifier. Package versions and protocols alone cannot identify a
compatible editor. See `designer/compat/README.md` in the checkout for
the launcher setup and installed rehearsals.

## Edit an installed function through a local wrapper

Use an empty directory and the same environment for Core, Studio and
`idna`. Set `repo` to this checkout's absolute path. Use a Core build with
installed package inspection and `hug adapt`.

```sh
hug inspect idna.encode --json
hug adapt idna.encode --bytes ascii --preview
hug adapt idna.encode --bytes ascii
python -IB "$repo/designer/tools/check_form.py" idna_encode.py:encode
hug design idna_encode.py:encode
```

Read the declaration origin, parameters, overloads and return type in the
first report. Compare them with the saved Python. Here the wrapper narrows
the first input to text and converts ASCII bytes to text. Review any other
conversions and defaults before continuing. A wrapper is a new application
with ordinary Python imports. It does not pin a package, enforce library
permissions or grant permission to run.

In Studio, change the label for `s` to **Domain**, move a checkbox, review
the companion diff and save. Close Studio. Repeat the comparison before
running anything. If you trust the code and environment, try the last
command and expect `xn--bcher-kva.org`.

```sh
python -IB "$repo/designer/tools/check_form.py" idna_encode.py:encode
hug run idna_encode.py:encode bücher.org
```

The installed declaration is available through Core. The pinned canvas
edits the local function. It does not display the full installed evidence
or choose an overload for you. Keep any edited wrapper when upgrading the
library. Generate another draft in a fresh directory and review the
differences. Never overwrite a reviewed application with a new inference.

## What the comparison covers

check_form.py (`designer/tools/check_form.py`) checks the installed
protocol, reads Core's static `inspect --presentation --json` and opens
one explicit file and function through Studio's existing session. It
prints Core's report on agreement and exits nonzero on disagreement.
It issues no Run, approval or save. Use a quiet working copy. This is a
diagnostic across two reads, not an atomic snapshot or a save receipt.

| Concern | Contract and boundary |
| --- | --- |
| Source and discovery | Both Rust binaries link their own revision of hug-source. Studio also indexes folders and removed targets. Require one public, present function with matching name, line and ordered public inputs. Check versions and refuse warnings or pending recovery. |
| Inference and signatures | Core's installed package reader and Explorer describe declarations, re-exports and overloads. Studio's library suggestions and trusted signature inspection are separate paths. Compare local field records including binding, requiredness, type, control, choices, reason and available bounds. Omit the Python default expression, which Studio leaves out. |
| Application model | Core owns the executable function. Studio holds editable targets, draft revisions, page trees, module membership and undo history. A flat form comparison cannot certify project navigation, page dependencies, refresh edges or result layouts. |
| Presentation | Both use hug-render. Compare effective button, order, labels and hints against Studio defaults and sparse overrides. Review richer settings separately. The check does not certify visual appearance or source provenance. |
| Validation | Descriptions are static. Core validates actual inputs and results on trusted execution. Studio rechecks source and settings at save. Never infer authority from eligibility, visibility or a matching preview. |

On a mismatch, stop editing, inspect the source and sibling settings,
and compare the same explicit target on the previous pair. Retain the
original files and reviewed diff. The checker is optional and does not
change the installed launcher's behavior.

## Legacy failures and migration

The [original legacy run](studio-trial.md#limits) used Core `d179108d`.
A disposable rebuild of the pinned legacy editor against its own crates
and that same Core wheel narrowed 18 failures and two errors as follows.

* **17 renderer failures or errors.** Plain `hug web` now selects Flutter.
  Legacy managed web sessions expect semantic HTML and its local address.
  Requesting `web --html --no-open` for those sessions and HTML fixtures
  restored form, module, page, library, pipe and rescan cases. This checkout
  shares that selection through `Surface::Web`. Flutter keeps its explicit
  renderer and private URL handling.
* **Two obsolete assertions.** The pinned writer receipt adds a node path
  `[1]`. Its target, location and actor binding remain intact. This checkout
  has the earlier receipt shape. A disconnected refresh edge reports
  disconnection and unchanged access settings. Reconnection still warns
  about reader authorization. Check each operation's own review.
* **One genuine regression in the pin.** After renaming a hidden, grouped
  function, reviewing a combined order, hidden and group reset returns
  409. The membership comparison tries to project the invalid old document
  before accepting the repair. Its fallback handles result mappings.
  The original settings remain untouched. In a copy, reconcile the old
  identifiers in the module's `hug.layout.toml` order, hidden list and
  groups together. Check visibility before reopening or running. Preserve
  comments and unrelated scopes. The earlier editor here passes this reset.

The scratch rerun passed 273 of 283 checks with that one failure and nine
skips. Qt and desktop-dependent behavior remains unverified. The legacy
installer's outdated Core wheel inventory is a separate packaging issue.
Keep the Core wheel checker and the pinned Flutter installation.

### Shared settings and section media

Core now exports both picker operations from `hug_source::adaptive::settings`.
`membership_without` validates the document and omits only the edited
scope when computing inherited exclusions. `plan_selection` returns checked
TOML for one project or package. It preserves surrounding comments and
line endings and refuses lossy edits. An empty include list admits no
modules. Removing the list restores automatic selection. Studio still
checks the current inventory, stale entries, inherited exclusions and
the reviewed revision. Neither operation grants runtime access.

Core and the pinned editor now share the section media contract.
A display helper may contain a local link with a literal label and path,
or an image with a literal path and explicit text alternative. An empty
alternative marks a decorative image. Computed media, external links and
images with missing alternatives leave the helper call opaque.

Before detaching a call, the pinned editor uses
`hug_author::review_section_media` to check the helper in the same file.
The authoring planners also review media when placing, moving, copying,
extracting or editing a section, duplicating a page or changing its route.
Review shows the destination's access and the image mount. A link grants
no access and a page guard does not protect mounted files. Missing mounts,
unknown destination access and overlapping routes block sharing. Review
reads source without importing the app or opening the mounted directory.

### Historical comparison with two patches

From this checkout with both commits available, use an empty temporary
directory. Use this checkout's crates unchanged, including its reserved
module names and Household Clock test. Review the two
compatibility patches (`designer/compat`) before applying them.
Neither runs during installation.

```sh
set -eu
trial=$(mktemp -d)
pin=653a1b156e4b0364bf9e88d1de3aa5e716be1179
git archive HEAD | tar -x -C "$trial"
mv "$trial/designer" "$trial/earlier"
git archive "$pin" designer | tar -x -C "$trial"
(
  cd "$trial"
  cargo test --locked --manifest-path designer/Cargo.toml
  git apply earlier/compat/653a1b15-membership.patch
  git apply earlier/compat/653a1b15-legacy.patch
  cargo test --locked -p hug-source -p hug-author
  cargo test --locked --manifest-path designer/Cargo.toml
  cargo build --locked --manifest-path designer/Cargo.toml
)
```

The membership patch repairs the 409 in the newer editor. Only for the
before side of review, it removes missing IDs from module order, hidden
and groups, then validates that temporary projection. Live hidden tools
and curated membership still constrain the comparison. The actual
candidate must validate independently. The original bytes and source
revision remain bound to approval. No automatic reset is written.

The legacy patch makes the HTML and receipt changes above. It also checks
the browser's disabled property on individual options because Playwright
reported enabled on a disabled option. Repeat the installed runtime suites
with the built executable in a disposable legacy environment, including
`designer/tests/test_adaptive_organization_runtime.py`. Run the Flutter
checks separately with its own launcher. Do not replace the installed pin.

With the section media changes, 630 source and author tests passed.
The transplanted editor passed 316 Rust tests both before and after the
compatibility patches. The earlier editor passed 166. With a fresh Core
wheel built for the test interpreter (Python 3.12), the patched transplant
passed 22 Flutter host checks and both paired checks. The pinned
`designer/flutter/rehearse_media_section.py` passed twice in Chromium.
It extracts a group, inserts a second call, follows the link back to its
source, detaches, undoes and reopens. It then checks navigation in the
Flutter and HTML apps. Use disposable launchers for this rehearsal.

The earlier trial passed 629 source and author tests, 316 editor Rust
tests and 284 legacy runtime checks. The earlier Core passed 369 source tests,
166 editor Rust tests and 275 runtime checks. Each runtime run skipped nine
Qt checks. Both included Chromium keyboard, conflict and reopen checks.
The transplanted executable passed 22 Flutter host checks and both paired
checks. The legacy environment used Core `d179108d` and the Flutter
environment used development Core. These runs did not install a new
release pair or verify native accessibility. Snapshot placements and
responsive block variants differed in that trial. The current paired
build checks independent placement, shared reads, stale widths, responsive
selection and removal, using the separate application renderer. Run the
placement, repair, snapshot and geometry rehearsals again for each pair.

Run the paired checks (`tests/test_studio_compatibility.py`) from the
repository root with the installed pair and `idna`. Require all five passes.
A skip is missing evidence. Also repeat the pinned host suites in the
[build instructions](studio-trial.md#reproduce-the-build).

```sh
python -IB -m unittest discover -s tests -p test_studio_compatibility.py -v
python -IB designer/flutter/test_installed_run.py
```

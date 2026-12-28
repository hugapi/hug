# Check a form across Core and Studio

Keep the [separately built Flutter Studio](studio-trial.md) at
`653a1b156e4b0364bf9e88d1de3aa5e716be1179`. The editor in this checkout
is an earlier branch. Building it in place of that wheel loses newer
authoring features. Neither package version nor the launch protocol
identifies the source reader in a binary.

## Edit an installed function through a local wrapper

Use an empty directory and the same environment for Core, Studio and
`idna`. Set `repo` to this checkout's absolute path. Use a Core build with
installed package inspection and `hug adapt`.

```sh
hug inspect idna.encode --json
hug adapt idna.encode --preview
hug adapt idna.encode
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

[check_form.py](../designer/tools/check_form.py) checks the installed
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

### Source convergence gates

Replacing only `designer/` in `04c741f1` with the pin still fails locked
Cargo check at four calls. Port these independently with their upstream
tests before rebasing the editor.

1. Bring over hug-source `membership_without` for picker description and
   planning. Exclude only the edited scope and retain inherited exclusions.
2. Bring over `plan_selection` with its scope checks and exact text edits.
   Test stale entries, include/exclude changes, comments, newlines, undo and
   unrelated package settings.
3. Bring over hug-author `review_section_media` and its section traversal.
   Detaching a shared section must review nested media dependencies using
   supplied sources without opening mounted files. Do not stub this call.

Then compare visual block and snapshot semantics, repair stale membership
without silently broadening visibility, and run both hosts against the
same crates. Require reviewed save, conflict, reset, keyboard navigation,
reopen and independent app checks before switching the pin.

Run the [paired checks](../tests/test_studio_compatibility.py) from the
repository root with the installed pair and `idna`. Require two passes.
A skip is missing evidence. Also repeat the pinned host suites in the
[build instructions](studio-trial.md#reproduce-the-build).

```sh
python -IB -m unittest discover -s tests -p test_studio_compatibility.py -v
python -IB designer/flutter/test_installed_run.py
```

# Rehearse a Studio and Core pair

Use a checkout containing the Studio pin and the integrated snapshot
changes (first paired in Core `e3b9b450`). The earlier editor in Core
lacks newer authoring tools. Retain the Flutter Studio host from
`653a1b156e4b0364bf9e88d1de3aa5e716be1179` and build its editor against
the **same shared crates** used to build the application wheel.

From the repository root, with a new destination outside any checkout, run

```sh
trial=$(mktemp -d)
designer/compat/prepare-pair.sh "$trial/source" HEAD
cd "$trial/source"
cargo test --locked --manifest-path designer/Cargo.toml
cargo build --locked --manifest-path designer/Cargo.toml
uv build --offline --python 3.12 --wheel --out-dir "$trial/core"
tools/build_flutter.sh
python3 -IB tools/build_flutter_wheel.py --out "$trial/renderer"
```

The script reads committed files only. It stages the pinned editor with
the legacy HTML, membership and adjacent type patches, plus Core's form checker.
The confirmation patch makes the rehearsal wait for the enabled Save button
after checking the review box. It changes only the Playwright driver.
The lockfile patch adds the existing strsim pin to hug-core’s dependency list.
The standalone editor workspace uses its own lockfile. Keep both dependency
lists aligned when changing a shared crate and build with --locked.

The ordering patch gives each arrow one accessible name on both hosts,
including disabled moves at the ends of the list. The icon names the field
and direction. The visible tooltip stays out of the accessibility tree so
hovering a replacement arrow after a move does not repeat its name.
The defaults patch shows public field defaults in the inert Flutter preview.
Missing or unsupported declarations still use labeled sample values.
The [structured example guide](structured.md) explains how to keep an
array or object assertion in a Core interface case. Studio now points to
that editor and preserves the unsaved draft for reference.

The repair patch exposes the Rust editor’s existing rename plan in both
Flutter hosts. Open a valid form, rename a Python input externally with the
same settings file, then choose **Refresh from disk**. Select each old → new
input explicitly, even when there is only one candidate. If an order was
saved, choose whether to keep it or use Python order. Adding inputs requires
Python order. Undo, redo or cancel the draft, then review the settings diff
before saving. The editor rejects stale files and changes to a reviewed plan.
Python stays untouched. Undo applies only to the draft before repair is saved.

A cold open of invalid settings has no trusted baseline. Compare the settings
with Python in a text editor in that case, or when there are too few replacements,
only the order changed or a row setting is incompatible. This workflow does
not discard field settings, repair page bindings or change example inputs.
The paired tests in `designer/flutter/test/editor_test.dart` and
`designer/flutter/test_web_host.py` cover the choices and editor session.

The two file checks catch older revisions. Only the installed tests
establish behavior. Use new disposable environments, keeping the original
pair available for rollback. Install both newly built wheels in each.

* In `$trial/start-env`, also install the pinned Flutter Studio wheel,
  idna and Playwright with Chromium. Replace only this environment's
  `bin/hug-studio` with `designer/target/debug/hug-studio`.
* Keep `$trial/app-only-env` free of Studio. Put executable launchers
  `start` and `app-only` beside the two environments. Each launcher
  prepends its own sibling `$0-env/bin` to PATH, sets HUG_PYTHON to
  `$0-env/bin/python` and executes the supplied arguments. Use absolute
  launcher paths. The native tests mount these directories read-only.

Run sequentially in the foreground so the host receives shutdown signals.

```sh
studio="$trial/start"
app="$trial/app-only"
"$app" python -IB -c 'from importlib.util import find_spec; assert find_spec("hug_studio") is None'
"$studio" python -IB -m unittest discover -s tests -p test_studio_compatibility.py -v
for test in designer/flutter/test_*.py; do "$studio" python -IB "$test" || exit 1; done
cd designer/flutter
"$studio" python -IB rehearse_placement.py "$studio"
"$studio" python -IB rehearse_result_repairs.py "$studio" --app-launcher "$app"
"$studio" python -IB rehearse_snapshot.py "$studio"
"$studio" python -IB rehearse_responsive_selection.py "$app"
"$studio" python -IB rehearse_snapshot.py "$studio" --native
"$studio" python -IB rehearse_geometry_native.py "$studio" --selection
```

The native rehearsals need the Linux desktop test dependencies, including
Bubblewrap, KWin, AT-SPI, Xwayland and system Pillow. A snapshot must
reuse the loaded public rows without its own read or writer. Two equal
labels may represent different records. Restore the exact selected slot
after resizing and forget it on replacement or filtering it out.
Reject a pair that loses the second view, fails to reopen the layout or
restores a selection from a previous read.

The form test edits a generated PurePath method through the installed
Studio session. The constructor and method arguments remain JSON text.
Only the final explicit CLI run executes the reviewed method. These checks
do not certify every layout from the pinned editor, including per-target
flow and sibling order, or provide live object editing.

The paired editor uses compatible adjacent hints for selected form controls
and example previews. Editing or replacing the stub invalidates the open
revision. The installed check compares a nullable checkbox with an explicit
false example, refuses an old preview and save, then reopens the revised
types without importing the module. This does not grant run eligibility.
For stub-dependent assertions, review the plan with
`hug test TARGET --interfaces --examples all --plan`.

## Build an installable Linux editor

The debug replacement above tests source changes. For a release rehearsal
keep both installed executables intact. Use a Linux x86-64 host with
the cached Flutter SDK and Pub packages, Cargo dependencies, Python 3.12,
pip, setuptools, setuptools-rust and wheel. Run from the framework root.

```sh
trial=$(mktemp -d)
designer/compat/build-wheel.sh "$trial/editor" HEAD
cat "$trial/editor/revision" "$trial/editor/checksums"
```

The script creates a local Git commit object in a separate index. It creates
no branch and leaves the checkout unchanged. Pass `--stage-only` after the
revision to compare the staged editor and the combined source tree without
building. The same Core revision and patch inputs reproduce the snapshot
identifier even if Git prunes the unreferenced object. Record the Core
revision and the full Studio control pin as well as the wheel checksum.

Studio uses its own pinned Flutter controls, including its tool chooser.
The app renderer uses Core's controls. Do not substitute the application
controls when building Studio. They rely on different companion widgets.
Install the new Studio wheel in the disposable start environment alongside
the matching application pair. Skip the debug executable replacement.
Run all the editor and application checks above before considering an update.

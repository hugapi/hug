# Reopen a generated board in the other hug studio editor

roundtrip.py (`7d29a570:research/authoring/roundtrip.py`) is a separate trusted application test for
[release evidence item 2](../release-evidence.md). The ordinary
[pair verifier](../../tools/verify_pair.py) stays preview-only.

## Reproduce on Linux

Use reviewed local artifacts. The driver imports test helpers from a full
hug studio Git export, runs the installed editors and executes the generated
Python in a disposable directory. Only use sources and wheels you trust.
Set `STUDIO_REPO` to the local repository with the revision below, `HUG_WHEEL`
and `STUDIO_WHEEL` to the two wheel paths, and `WHEELHOUSE` to a directory
with the Qt and Playwright wheels and their dependencies. Use an existing
Playwright browser cache matching the installed driver.

```sh
set -eu
work=$(mktemp -d)
mkdir "$work/src"
git -C "$STUDIO_REPO" archive d42f97e0149c05b9cdb8beaa67d8bead5af9e647 > "$work/src.tar"
tar -xf "$work/src.tar" -C "$work/src"
python3.12 -m venv "$work/editor"
python3.12 -m venv "$work/core"
"$work/core/bin/python" -m pip install --no-index "$HUG_WHEEL"
"$work/editor/bin/python" -m pip install --no-index --find-links "$WHEELHOUSE" \
  "$HUG_WHEEL" "$STUDIO_WHEEL" PySide6-Essentials==6.12.1 playwright==1.66.1
unset HUG_PYTHON GUIBUILDER_BIN
export QT_QPA_PLATFORM=offscreen
for engine in chromium firefox webkit; do
  GUIBUILDER_BROWSER=$engine "$work/editor/bin/python" -IB \
    research/authoring/roundtrip.py "$work/src" "$work/core/bin/python"
done
```

The driver removes its temporary boards. The two environments and the
source export remain in `$work` for inspection.

## What passed

All six cases passed locally on Linux x86-64 with CPython 3.12.16, Qt
6.12.1 offscreen and Playwright 1.66.1. Each browser ran both directions.
The local run reused the installed Playwright dependencies from a private
test environment. The measured development wheels are identified by SHA-256.

| Wheel | SHA-256 |
| --- | --- |
| Hug, both environments | `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f` |
| hug studio, editor only | `faff39ea85bf899435ff33c5bdc079f4bfa0aecef42168db43798fa7ea4ed6ee` |

1. Create the linked board from `posts.py` in one editor. Compare the saved
   `app.py` byte for byte with the independent expected Python in the
   archived `designer/tests/qt_roundtrip.py`.
2. Close that session. In the other editor, review disconnecting the table
   from the form's success event. Change the heading externally to
   **Saturday news** after review. Attempt to save and require a conflict
   with the new heading preserved.
3. Reopen the changed file in the same editor. Verify the new heading in
   the native page description or browser preview. Review again and save.
   Only the refresh line may disappear. Review undo and require the exact
   externally edited source back. The source import marker and database must be absent.
4. Use the other environment's CLI and Python, with no importable hug studio.
   Require the import marker, new heading and refresh binding on the first live page.
   Submit one fictional post, stop the server, restart against the same
   SQLite file and fetch without cookies. The message must appear exactly
   once and neither the submitted email nor the private field name may appear.

This checks one public board and the restored binding over HTTP. It does
not measure user effort, exercise in-place merging of a draft
or establish results for another wheel pair or platform.

## Recheck with the reproduced editor

The same driver at `b51e9790` passed twelve more cases with the
`8e4623141648f5f2120ccf3fa3dd9425143a6da5` source export. For each core
wheel, three browser engines and offscreen Qt ran both directions. Four
fresh environments passed `pip check`.

| Wheel | SHA-256 |
| --- | --- |
| hug studio | `96f1199d16aff0ced6a5488fb1efbcf13e38ac34bd5cb98b8f8224ab31c8d1ea` |
| Core from 36f9d8ac | `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f` |
| Core from af06f3cd | `5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727` |

The editor and the first live request both showed **Saturday news**.
After restart the checks cover message persistence and email privacy.

## Linux core at 9249e191

The driver at `9249e191` passed six cases with each Studio wheel below.
For each pair, Chromium, Firefox and WebKit created and reopened the
board in both directions with offscreen Qt. Stale saves were refused.
Undo preserved **Saturday news** and restored the success link. A separate
Hug-only process served the board and accepted one post. After restart
the post appeared once and the submitted email stayed private.

| Input | SHA-256 |
| --- | --- |
| Core from 9249e191 | `ec729a0634343b00fd0443464b0ae802e32db68dcdaf2ae826d24f44e905c1a1` |
| Studio, newer build | `33ca76caa5ba6680a39584da553c4ea8ff15bcbdf834b7bbc87a2a6c2ac32ac8` |
| Studio, earlier build | `dedf2aaf0cea69a10231414bed26d61cb44e2f4b26d945e0d5c285c8af66809d` |

To repeat, use the instructions above with the Studio test export
`cc72f1a9417baa57c2ed0e36a69d653c6ff9332b` and a fresh editor environment
per wheel. This revision identifies the test helpers. The hashes identify
the installed wheels. All three environments passed `pip check` and
`tools/check_wheel.py --installed` against the same core file. The run
used Linux x86-64, CPython 3.12.16, Qt 6.12.1 and a private copy of
Playwright 1.66.1 and its dependencies.

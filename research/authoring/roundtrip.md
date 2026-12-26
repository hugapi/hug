# Reopen a generated board in the other hug studio editor

[roundtrip.py](roundtrip.py) is a separate trusted application test for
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

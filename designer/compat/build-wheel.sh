#!/usr/bin/env bash
# Build a Linux release from committed sources, without changing the working tree.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
dest=${1:?Supply a new absolute directory outside any checkout}
core=$(git rev-parse --verify --end-of-options "${2:-HEAD}^{commit}")
pin=653a1b156e4b0364bf9e88d1de3aa5e716be1179
[[ $dest = /* ]] || { echo 'Use an absolute path.' >&2; exit 2; }
mkdir -- "$dest"
designer/compat/prepare-pair.sh "$dest/src" "$core"
# The wheel builder only accepts Git objects. Construct a reproducible local
# snapshot in a private index and compare it to the helper's independent export.
(
    export GIT_INDEX_FILE="$dest/tree.index"
    git read-tree "$core"
    git ls-files -z designer | git update-index --force-remove -z --stdin
    git read-tree --prefix=designer/ "$pin:designer"
    for part in legacy membership adjacent confirmation defaults structured ordering lock repair; do
        git show "$core:designer/compat/653a1b15-$part.patch" | git apply --cached
    done
    git restore --source="$core" --staged -- designer/tools/check_form.py
    tree=$(git write-tree)
    stamp=$(git show -s --format=%cI "$core")
    export GIT_AUTHOR_NAME="Hug Studio build" GIT_COMMITTER_NAME="Hug Studio build"
    export GIT_AUTHOR_EMAIL="build@localhost" GIT_COMMITTER_EMAIL="build@localhost"
    export GIT_AUTHOR_DATE="$stamp" GIT_COMMITTER_DATE="$stamp"
    git commit-tree "$tree" -p "$core" -m "Pair Studio $pin with Core $core" > "$dest/revision"
)
rev=$(cat "$dest/revision")
mkdir "$dest/compare" "$dest/controls"
git archive "$rev" designer | tar -C "$dest/compare" -xf -
diff -r "$dest/src/designer" "$dest/compare/designer"
# The Studio canvas depends on its own chooser and visual block controls.
git archive "$pin" flutter/lib | tar -C "$dest/controls" -xf -
echo "Core $core, Studio source $rev, Flutter controls $pin"
if [[ ${3:-} == --stage-only ]]; then exit 0; fi
repo=$(git rev-parse --absolute-git-dir)
cd "$dest/src"
python -IB designer/flutter/build.py --controls "$dest/controls/flutter/lib/controls.dart" --out "$dest/release"
GIT_DIR="$repo" GIT_WORK_TREE="$dest/src" CARGO_NET_OFFLINE=true \
    python -B designer/tools/flutter_wheel.py "$rev" "$dest/release" "$dest/dist"
sha256sum "$dest"/dist/*.whl > "$dest/checksums"

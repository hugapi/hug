#!/usr/bin/env bash
# Assemble sources for a disposable paired build without replacing either checkout.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
dest=${1:?Supply a new absolute directory outside the repository}
core=$(git rev-parse --verify --end-of-options "${2:-HEAD}^{commit}")
pin=653a1b156e4b0364bf9e88d1de3aa5e716be1179
[[ $dest = /* ]] || { echo 'Use an absolute path.' >&2; exit 2; }
for path in crates/hug-source/src/adaptive/visual/snapshot.rs flutter/test/snapshot_test.dart; do
    git cat-file -e "$core:$path" 2>/dev/null || {
        echo 'Choose a Core revision with the paired snapshot reader and renderer.' >&2
        exit 1
    }
done
mkdir -- "$dest"
if git -C "$dest" rev-parse --git-dir >/dev/null 2>&1; then
    echo 'Choose a directory outside any Git checkout.' >&2
    exit 2
fi
git archive "$core" -- . ':!designer' | tar -x -C "$dest"
git archive "$pin" designer | tar -x -C "$dest"
for patch in legacy membership adjacent confirmation defaults structured ordering lock repair; do
    git show "$core:designer/compat/653a1b15-$patch.patch" | git -C "$dest" apply
done
# The cross-reader tests use the comparator from the same revision as Core.
git show "$core:designer/tools/check_form.py" >"$dest/designer/tools/check_form.py"
printf 'Core %s and Studio %s staged in %s\n' "$core" "$pin" "$dest"

#!/usr/bin/env bash
# Build directly from the framework checkout with a pre-cached Flutter SDK.
set -euo pipefail
cd "$(dirname "$0")/../flutter"

target=${1:-all}
case "$target" in
    prepare|linux|web|all) ;;
    *) echo "Usage: tools/build_flutter.sh [prepare|linux|web|all]" >&2; exit 2 ;;
esac

export FLUTTER_SUPPRESS_ANALYTICS=true
sdk=$(flutter --no-version-check --version --machine |
    python3 -I -c 'import json, sys; print(json.load(sys.stdin)["flutterRoot"])')
mkdir -p fonts
cp "$sdk"/bin/cache/artifacts/material_fonts/Roboto{-Regular.ttf,-Medium.ttf,-Bold.ttf,_LICENSE.txt} fonts/
flutter --no-version-check pub get --offline --enforce-lockfile
if [[ "$target" == prepare ]]; then exit 0; fi
if [[ "$target" != web ]]; then
    flutter --no-version-check build linux --release --no-pub
fi
if [[ "$target" != linux ]]; then
    flutter --no-version-check build web --release --no-pub --no-web-resources-cdn
fi

#!/usr/bin/env bash
# Create disposable Flutter runners in framework build output.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
    android|ios) platform=$1 ;;
    *) echo "Usage: tools/build_mobile.sh android|ios" >&2; exit 2 ;;
esac
export FLUTTER_SUPPRESS_ANALYTICS=true
tools/build_flutter.sh prepare
mkdir -p build
output=$(mktemp -d "$PWD/build/mobile-XXXXXXXX")
flutter --no-version-check create --no-pub --empty --org org.hugapi \
    --project-name hug_flutter --platforms="$platform" "$output"
cp -R flutter/{lib,fonts,pubspec.yaml,pubspec.lock} "$output/"
cd "$output"
cp lib/mobile.dart lib/main.dart
flutter --no-version-check pub get --offline --enforce-lockfile
if [[ "$platform" == android ]]; then
    python3 -I - <<'PY'
from pathlib import Path

root = Path("android/app/src/main")
manifest = root / "AndroidManifest.xml"
source = manifest.read_text()
assert source.count("<application") == 1
manifest.write_text(source.replace("<application", """<uses-permission android:name="android.permission.INTERNET"/>
    <application
        android:allowBackup="false"
        android:networkSecurityConfig="@xml/loopback" """, 1))
config = root / "res/xml/loopback.xml"
config.parent.mkdir(exist_ok=True)
config.write_text("""<network-security-config>
    <base-config cleartextTrafficPermitted="false" />
    <domain-config cleartextTrafficPermitted="true">
        <domain includeSubdomains="false">127.0.0.1</domain>
    </domain-config>
</network-security-config>
""")
PY
    flutter --no-version-check build apk --no-pub --release
    echo "$output/build/app/outputs/flutter-apk/app-release.apk"
else
    echo "Prepared $output/ios/Runner.xcworkspace"
    if [[ "$OSTYPE" == darwin* ]]; then
        flutter --no-version-check build ios --simulator --no-pub
    fi
fi

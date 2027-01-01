#!/bin/sh
# Use a trusted copy of this script and an independently pinned public key.
# The caller supplies the expected ID and build, never taken from the download.
set -eu
umask 077
if [ "$#" != 6 ]; then
  echo "Usage: sh verify-install.sh APP_ID BUILD ARCHIVE SIGNATURE PUBLIC_KEY PRIVATE_PREFIX" >&2
  exit 2
fi
case "$1" in ''|*[!a-z0-9.]*) echo 'Invalid app ID' >&2; exit 2;; esac
case "$2" in ''|0*|*[!0-9]*) echo 'Invalid build number' >&2; exit 2;; esac
case "$6" in /*) ;; *) echo 'Expected an absolute installation path' >&2; exit 2;; esac
temp=${TMPDIR:-"$HOME/.cache"}
mkdir -p -- "$temp"
stage=$(mktemp -d -- "$temp/hug-install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp -- "$3" "$stage/archive"
digest=$(sha256sum < "$stage/archive")
printf 'hug.linux/1\n%s\n%s\n%s\n' "$1" "$2" "${digest%% *}" > "$stage/release"
openssl dgst -sha256 -verify "$5" -signature "$4" "$stage/release" >&2 ||
  { echo 'Release verification failed. Nothing installed.' >&2; exit 1; }
# Only a verified archive may supply executable code, including install.sh.
mkdir "$stage/package"
tar --no-same-owner -xzf "$stage/archive" -C "$stage/package"
printf '%s\n1\n' "$1" | cmp -s - "$stage/package/bundle/.surface" ||
  { echo 'Wrong application or data version' >&2; exit 1; }
sh "$stage/package/install.sh" "$6" install

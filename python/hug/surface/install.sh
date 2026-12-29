#!/bin/sh
# The caller chooses a private installation directory. No desktop registration.
set -eu
umask 077
root=${1:?Pass an absolute installation directory}
case "$root" in /*) ;; *) echo "Expected absolute path" >&2; exit 2;; esac
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
mkdir -p -- "$root"
cd -- "$root"
exec 9>.update-lock
flock -n 9 || { echo "Installation busy" >&2; exit 1; }
stage=$(mktemp -d "$root/.stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
test -f "$here/bundle/.surface"
if test -L current; then
  cmp -s "$here/bundle/.surface" current/.surface || { echo "Incompatible application or data version" >&2; exit 1; }
fi
case "${2-install}" in
install)
  version=BUILD_NUMBER
  test -x "$here/bundle/APP_NAME"
  if test -e "$version"; then
    diff -qr "$here/bundle" "$version" || { echo "Build number already used" >&2; exit 1; }
  else
    cp -a -- "$here/bundle" "$stage/bundle"
    mv -T -- "$stage/bundle" "$version"
  fi
  ;;
switch)
  version=${3:?Choose an installed build}
  case "$version" in ''|*[!0-9]*) exit 2;; esac
  test -x "$version/APP_NAME"
  ;;
*) echo "Use install or switch NUMBER" >&2; exit 2;;
esac
cmp -s "$here/bundle/.surface" "$version/.surface" || { echo "Incompatible application or data version" >&2; exit 1; }
ln -s "$version" "$stage/next"
mv -Tf "$stage/next" current
printf '%s\n' "$root/current/APP_NAME"

#!/bin/sh
# The caller chooses a private installation directory. No desktop registration.
set -eu
umask 077
root=${1:?Pass an absolute installation directory}
case "$root" in /*) ;; *) echo "Expected absolute path" >&2; exit 2;; esac
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
mkdir -p -- "$root"
cd -- "$root"
mkdir .install-lock || { echo "Installation busy" >&2; exit 1; }
trap 'rm -f .install-lock/next; rmdir .install-lock' EXIT
case "${2-install}" in
install)
  version=BUILD_NUMBER
  test ! -e "$version" || { echo "Build already installed" >&2; exit 1; }
  test -x "$here/bundle/APP_NAME"
  stage=$(mktemp -d "$root/.stage.XXXXXXXX")
  cp -a -- "$here/bundle/." "$stage"
  mv -T -- "$stage" "$version"
  ;;
switch)
  version=${3:?Choose an installed build}
  case "$version" in ''|*[!0-9]*) exit 2;; esac
  test -x "$version/APP_NAME"
  ;;
*) echo "Use install or switch NUMBER" >&2; exit 2;;
esac
ln -s "$version" .install-lock/next
mv -Tf .install-lock/next current
printf '%s\n' "$root/current/APP_NAME"

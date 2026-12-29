#!/bin/sh
# Distribute this launcher independently of the local release directory.
# The build inserts a validated identity and minimum initial build here.
set -eu
umask 077
name=APP_NAME
app=APP_ID
floor=BUILD_NUMBER

fail() { echo "$*" >&2; exit 1; }
number() {
  case "$1" in ''|0*|*[!0-9]*) return 1;; esac
  [ "${#1}" -le 18 ]
}
if [ "$#" != 4 ]; then
  echo "Usage: $0 PREFIX PUBLIC_KEY check|apply RELEASE_DIRECTORY" >&2
  echo "       $0 PREFIX PUBLIC_KEY switch CACHED_BUILD" >&2
  exit 2
fi
root=$1
key=$2
action=$3
source=$4
case "$root" in /*) ;; *) fail "Choose an absolute private installation path";; esac
case "$action" in
  check|apply) [ -d "$source" ] || fail "Missing release directory";;
  switch) number "$source" || fail "Choose a cached build number";;
  *) fail "Choose check, apply or switch";;
esac
[ -f "$key" ] || fail "Provide the pinned public key"
mkdir -p -- "$root"
exec 9>"$root/.update-lock"
flock -n 9 || fail "Installation busy"
stage=$(mktemp -d -- "$root/.stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp -- "$key" "$stage/publisher"
cache="$root/.updates"
if [ -e "$cache" ]; then
  cmp -s "$cache/publisher" "$stage/publisher" || fail "Publisher key changed"
fi
printf '%s\n1\n' "$app" > "$stage/identity"
current=0
if [ -L "$root/current" ]; then
  current=$(readlink -- "$root/current")
  number "$current" && cmp -s "$stage/identity" "$root/current/.surface" ||
    fail "Incompatible application or data version"
elif [ -e "$root/current" ]; then
  fail "Expected an installed build link"
fi

# Never silently accept a stale directory or undo an intentional rollback.
highest=$current
for path in "$root"/[0-9]* "$cache"/[0-9]*; do
  [ -d "$path" ] || continue
  n=${path##*/}
  number "$n" || fail "Unexpected build directory"
  if [ "$n" -gt "$highest" ]; then highest=$n; fi
done
if [ "$action" = switch ]; then
  version=$source
  archive="$cache/$version/archive"
  signature="$cache/$version/signature"
  [ -f "$archive" ] && [ -f "$signature" ] || fail "Build is not cached"
else
  version=0
  for path in "$source/$name"-*.tar.gz; do
    [ -f "$path" ] || continue
    n=${path##*/}
    n=${n#"$name"-}
    n=${n%.tar.gz}
    number "$n" || fail "Invalid release filename"
    if [ "$n" -gt "$version" ]; then version=$n; fi
  done
  [ "$version" -gt 0 ] || fail "No releases for $name"
  [ "$version" -ge "$floor" ] && [ "$version" -ge "$highest" ] ||
    fail "Stale release directory. Use switch for an explicit rollback."
  archive="$source/$name-$version.tar.gz"
  signature="$archive.sig"
  [ -f "$signature" ] || fail "No signature for build $version"
fi

# Work only from private copies. Reconstruct the signed bytes, ignoring
# any metadata supplied alongside the package. Never execute its installer.
mkdir "$stage/release"
cp -- "$archive" "$stage/release/archive"
cp -- "$signature" "$stage/release/signature"
digest=$(sha256sum < "$stage/release/archive")
printf 'hug.linux/1\n%s\n%s\n%s\n' "$app" "$version" "${digest%% *}" > "$stage/record"
openssl dgst -sha256 -verify "$stage/publisher" -signature "$stage/release/signature" "$stage/record" >&2 ||
  fail "Release verification failed"
if [ -d "$cache/$version" ]; then
  cmp -s "$cache/$version/archive" "$stage/release/archive" || fail "Build number already used"
fi
mkdir "$stage/package"
tar --no-same-owner -xzf "$stage/release/archive" -C "$stage/package"
bundle="$stage/package/bundle"
cmp -s "$stage/identity" "$bundle/.surface" && [ -x "$bundle/$name" ] &&
  [ -f "$bundle/$name" ] || fail "Wrong application, data version or launcher"
if [ -e "$root/$version" ]; then
  [ -x "$root/$version/$name" ] && diff -qr --no-dereference "$bundle" "$root/$version" ||
    fail "Installed build differs from signed package"
fi
if [ "$action" != switch ] && [ "$version" -eq "$highest" ] && [ "$current" -lt "$highest" ]; then
  fail "Build $current held. Use switch $highest to resume."
fi
if [ "$action" = check ]; then
  echo "$app current=$current verified=$version"
  exit 0
fi

if [ ! -d "$cache" ]; then
  mkdir "$stage/cache"
  mv -- "$stage/publisher" "$stage/cache/publisher"
  mv -T -- "$stage/cache" "$cache"
fi
if [ ! -d "$cache/$version" ]; then mv -T -- "$stage/release" "$cache/$version"; fi
if [ ! -e "$root/$version" ]; then mv -T -- "$bundle" "$root/$version"; fi
ln -s "$version" "$stage/next"
mv -Tf -- "$stage/next" "$root/current"
printf '%s\n' "$root/current/$name"

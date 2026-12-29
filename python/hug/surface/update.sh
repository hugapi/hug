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
# Only this updater owns this staging namespace within the private prefix.
# A killed process may leave a partial copy. The lock excludes active writers.
for stale in "$root"/.hug-update-stage.????????; do
  if [ -d "$stale" ] && [ ! -L "$stale" ]; then rm -rf -- "$stale"; fi
done
stage=$(mktemp -d -- "$root/.hug-update-stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp -- "$key" "$stage/publisher"
printf '%s\n1\n' "$app" > "$stage/identity"
cache="$root/.updates"
# Transitional cache format. Only an updater that understands a pending
# switch can recover it. Older versions must stop before changing the hold.
printf '%s\n1\nswitching\n' "$app" > "$stage/switching"
switching=no
if [ -e "$cache" ]; then
  cmp -s "$cache/publisher" "$stage/publisher" || fail "Publisher key changed"
  if [ -e "$cache/identity" ]; then
    if cmp -s "$cache/identity" "$stage/switching"; then
      switching=yes
    else
      cmp -s "$cache/identity" "$stage/identity" || fail "Incompatible application or data version"
    fi
  elif [ -f "$cache/switch-identity" ]; then
    # The first switching protocol moved the regular identity aside.
    # Recover even if the old active bundle was subsequently removed.
    cmp -s "$cache/switch-identity" "$stage/identity" || fail "Incompatible application or data version"
    switching=yes
  else
    cmp -s "$root/current/.surface" "$stage/identity" ||
      fail "Cannot identify legacy cache. Use a fresh private prefix."
  fi
fi
current=0
if [ -L "$root/current" ]; then
  current=$(readlink -- "$root/current")
  number "$current" || fail "Invalid installed build link"
  # A missing active directory does not prevent restoring a signed cached
  # copy. An existing conflicting marker always blocks switching.
  if [ -e "$root/current/.surface" ] || { [ "$switching" = no ] && [ ! -f "$cache/identity" ]; }; then
    cmp -s "$stage/identity" "$root/current/.surface" ||
      fail "Incompatible application or data version"
  fi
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

# Verify the record for exactly this application and build. Check a cached
# copy before treating it as authoritative for a build number.
verified() {
  [ -f "$2/archive" ] && [ -f "$2/signature" ] || return 1
  digest=$(sha256sum < "$2/archive") || return 1
  printf 'hug.linux/1\n%s\n%s\n%s\n' "$app" "$1" "${digest%% *}" > "$stage/record" || return 1
  openssl dgst -sha256 -verify "$stage/publisher" -signature "$2/signature" "$stage/record" >&2
}

# Never run the package installer. Compare even previously installed files
# against an extraction of the signed archive before switching.
prepare() {
  mkdir "$stage/$1" "$stage/package-$1"
  cp -- "$2" "$stage/$1/archive"
  cp -- "$3" "$stage/$1/signature"
  verified "$1" "$stage/$1" || fail "Release verification failed"
  if verified "$1" "$cache/$1" 2>/dev/null; then
    cmp -s "$cache/$1/archive" "$stage/$1/archive" || fail "Build number already used"
  fi
  tar --no-same-owner -xzf "$stage/$1/archive" -C "$stage/package-$1"
  bundle="$stage/package-$1/bundle"
  cmp -s "$stage/identity" "$bundle/.surface" && [ -x "$bundle/$name" ] &&
    [ -f "$bundle/$name" ] || fail "Wrong application, data version or launcher"
  if [ -e "$root/$1" ]; then
    [ -x "$root/$1/$name" ] && diff -qr --no-dereference "$bundle" "$root/$1" ||
      fail "Installed build differs from signed package. Move build $1 aside before restoring."
  fi
}

prepare "$version" "$archive" "$signature"
held=$switching
if [ -f "$cache/hold" ] && [ "$current" -gt 0 ] &&
   printf '%s\n' "$current" | cmp -s - "$cache/hold"; then
  held=yes
fi
if [ ! -e "$cache/identity" ] && [ "$current" -gt 0 ] && [ "$current" -lt "$highest" ]; then
  held=yes
fi
if [ "$action" != switch ]; then
  # Migrate an older install only with a verified rollback path. The
  # previous release can be below the floor, but must match current.
  if [ "$current" -gt 0 ] && [ "$current" != "$version" ] &&
     ! verified "$current" "$cache/$current" 2>/dev/null; then
    prior="$source/$name-$current.tar.gz"
    [ -f "$prior" ] && [ -f "$prior.sig" ] ||
      fail "Provide signed build $current alongside the upgrade for rollback"
    prepare "$current" "$prior" "$prior.sig"
  fi
  if [ "$action" = check ]; then
    echo "$app current=$current held=$held verified=$version"
    exit 0
  fi
fi

# Publish cache entries before activation. Keep the durable release pair
# available for recovery even if the process stops before the final rename.
# Preserve an inferred rollback before the identity makes it indistinguishable
# from an interrupted upgrade, even during an explicit switch.
if [ "$held" = yes ]; then
  printf '%s\n' "$current" > "$stage/hold"
  sync "$stage/hold"
fi
if [ ! -d "$cache" ]; then
  mkdir "$stage/cache"
  if [ -f "$stage/hold" ]; then mv -T -- "$stage/hold" "$stage/cache/hold"; fi
  cp -- "$stage/publisher" "$stage/identity" "$stage/cache/"
  sync "$stage/cache/publisher" "$stage/cache/identity" "$stage/cache"
  mv -T -- "$stage/cache" "$cache"
  sync "$root"
elif [ "$switching" = yes ] || [ ! -f "$cache/identity" ]; then
  if [ -f "$stage/hold" ]; then mv -T -- "$stage/hold" "$cache/hold"; fi
  sync "$stage/identity" "$cache"
  mv -T -- "$stage/identity" "$cache/identity"
  sync "$cache"
  rm -f -- "$cache/switch-identity"
  switching=no
fi
remember() {
  if verified "$1" "$cache/$1" 2>/dev/null; then return; fi
  sync "$stage/$1/archive" "$stage/$1/signature" "$stage/$1"
  if [ -e "$cache/$1" ]; then
    mv -T -- "$cache/$1" "$stage/invalid-$1"
  fi
  mv -T -- "$stage/$1" "$cache/$1"
  sync "$cache"
}
if [ "$current" != "$version" ] && [ -d "$stage/$current" ]; then remember "$current"; fi
remember "$version"
if [ "$action" != switch ] && [ "$held" = yes ]; then
  fail "Build $current held. Cached verified build $version. Use switch $version to resume."
fi
if [ ! -e "$root/$version" ]; then
  mv -T -- "$stage/package-$version/bundle" "$root/$version"
  sync "$root"
fi
if [ "$action" = switch ] && [ "$version" -lt "$highest" ]; then
  printf '%s\n' "$version" > "$stage/hold"
  sync "$stage/hold"
  # No single hold number can cover both sides of a held-to-held switch.
  # Publish the transitional identity before replacing either number.
  if [ "$held" = yes ] && [ "$current" != "$version" ]; then
    sync "$stage/switching"
    mv -Tf -- "$stage/switching" "$cache/identity"
    sync "$cache"
    switching=yes
  fi
  mv -Tf -- "$stage/hold" "$cache/hold"
  sync "$cache"
fi
ln -s "$version" "$stage/next"
mv -Tf -- "$stage/next" "$root/current"
sync "$root"
if [ "$switching" = yes ]; then
  printf '%s\n1\n' "$app" > "$stage/identity"
  sync "$stage/identity"
  mv -Tf -- "$stage/identity" "$cache/identity"
  sync "$cache"
fi
if [ "$version" -eq "$highest" ]; then rm -f -- "$cache/hold"; fi
printf '%s\n' "$root/current/$name"

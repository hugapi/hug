# Compare two independent builds of a native wheel

A wheel can install correctly and still change bytes every time it is
built. Start with a single verified source archive. Use the same build
environment, Cargo cache, compiler, target, interpreter and compression
library for both builds. Give each build a fresh source directory,
temporary directory and empty Cargo target. Change the absolute paths,
including their length.

[The layout experiment](../tools/compare_wheels.py) compares different
distribution designs and omits the normal build hook. This check builds
the real wheel through `setup.py`, including its
[Rust path remapping](README.md). The comparison script uses the Python
standard library. It runs outside both build directories.

## Local Linux procedure

Prepare the build environment and Cargo cache first. Run from a clean
candidate checkout. Supply `SOURCE_DATE_EPOCH` from one recorded revision
timestamp for all jobs. Preserve the source archive and its digest.

```sh
set -eu
work=$(mktemp -d)
export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
export SOURCE_DATE_EPOCH

python -IB -m build --sdist --no-isolation --outdir "$work/input"
python -IB tools/check_wheel.py "$work/input/"*.tar.gz
sha256sum "$work/input/"*.tar.gz

for stage in a 'second build'; do
    (
        root="$work/$stage"
        mkdir -p "$root/src" "$root/tmp"
        export TMPDIR="$root/tmp" CARGO_TARGET_DIR="$root/target"
        tar --strip-components=1 -xzf "$work/input/"*.tar.gz -C "$root/src"
        cd "$root/src"
        python -IB -m build --wheel --no-isolation
        python -IB tools/check_wheel.py dist
    )
done
python -IB tools/check_reproducibility.py \
    "$work/a/src/dist/"*.whl "$work/second build/src/dist/"*.whl
```

[The comparison tool](../tools/check_reproducibility.py) returns 0 for
matching SHA-256 digests and 1 for differences. Both inputs must have
the same filename and refer to separate files. Invalid inputs, including
empty archives and duplicate member names, give status 2. It never
extracts or imports the wheel. Use `check_wheel.py` on each artifact
first to check package identity, RECORD, license files, architecture
and installation.

When a comparison fails, review the JSON output in this order.

1. Look for added, missing or changed members. Check the executable
   and extension hashes independently. A changed member may also change
   its entry in RECORD. For native differences inspect compiler flags,
   absolute source and target paths, linker build IDs and tool versions.
2. Check `zip_fields_changed` for timestamp, permission, compression
   method or other header changes. Check order and archive comments.
   Equal uncompressed member hashes alone cannot establish identical
   archives.
3. If all reported member comparisons match and the digests differ,
   inspect the remaining ZIP structures and compressed streams. The
   selected metadata fields do not account for every possible encoding.

## Linux trial on 2026-12-25

[Revision 121702ab](https://github.com/hugapi/hug/commit/121702abbc5dfcb2ce38ef34ce9ff80562160439)
was exported once from Git. Both builds used the same verified sdist,
two different absolute paths, and `SOURCE_DATE_EPOCH=1798227757`.
The second path contained a space. This revision predates adding the
third-party notice file to the wheel.

| Input | Version |
| --- | --- |
| Host | Linux x86-64, glibc 2.44 |
| Python | CPython 3.12.16 |
| Build tools | build 1.6.1, setuptools 84.2.1, setuptools-rust 1.14.0, wheel 0.48.0, packaging 26.4 |
| Compiler | rustc 1.100.1, Cargo 1.100.0, LLVM 23.1.6 |
| Compression | 1.3.1.zlib-ng |

The source archive SHA-256 was
`09862661cb4aaffed7e37b13729a4d96a6453267e1663a034cbf592cbe6c7f85`.

Both fresh wheels passed `check_wheel.py`, including the offline
installation, packaging tests and removal. A direct byte comparison
matched. Each had 32 entries and measured 5,676,018 bytes.

| Artifact | SHA-256 |
| --- | --- |
| Both wheels | `2cdbb3b0ba9c616e675ebca369c4386646989d7318acedcacc79e26cca2fcdd7` |
| CLI | `816f92ef673d4b68ac51175aba5937923603db1baabf93daaedbc5986a92287c` |
| Native extension | `66cd4fea342fc57288a3a98667f9cb92afacee15932e1df41292f7399f10d835` |

As a control, each build directory was reused once with
`SOURCE_DATE_EPOCH` unset. These warm rebuilds had the same 32 unpacked
member hashes. The two control archives differed by 14 bytes. The seven
entries with changed ZIP timestamps were the CLI, native extension,
LICENSE, METADATA, RECORD, WHEEL and top_level.txt. Masking just the
four timestamp bytes in each local and central ZIP header made all four
archives identical.

For a release rehearsal, pin the epoch alongside the build inputs and
keep the existing path remapping. Repeat this check on the actual
candidate, after any repair step and separately on each architecture.
This trial uses a shared Cargo home and one toolchain. It leaves
independent sdist generation, different hosts, builds with different
caches, portable wheel repair and signing unverified.

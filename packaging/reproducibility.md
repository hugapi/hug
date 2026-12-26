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

## Protocol 25 from two independent source archives

On 25 December 2026, the Linux x86-64 trial at
[768f1880](https://github.com/hugapi/hug/commit/768f1880c44cfa9d9513f46017bf2759c85c766d)
repeated the source build as well as the wheel build. This revision
includes the offline manual, license files and worker protocol 25.
The machine used the [earlier tool versions](#linux-trial-on-2026-12-25)
with rustc **1.100.0**, Cargo 1.100.0 and pip 26.1.2. Both builds shared
one preloaded offline Cargo registry. The two source trees, temporary
directories and Cargo targets were separate. One path contained a space.
The commands ran on logical CPUs 10–13.

To repeat this specific baseline, use a fresh output directory and a
prepared Python build environment. The timestamp was `1798233222`.

```sh
set -eu
revision=768f1880c44cfa9d9513f46017bf2759c85c766d
work=$(mktemp -d)
export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$revision")
export SOURCE_DATE_EPOCH
for stage in a 'second build'; do
    (
        root="$work/$stage"
        mkdir -p "$root/export" "$root/src" "$root/tmp"
        export TMPDIR="$root/tmp" CARGO_TARGET_DIR="$root/target"
        git archive "$revision" | tar -xf - -C "$root/export"
        cd "$root/export"
        python -IB -m build --sdist --no-isolation --outdir "$root/input"
        python -IB tools/check_wheel.py "$root/input/"*.tar.gz
        sha256sum "$root/input/"*.tar.gz
        tar --strip-components=1 -xzf "$root/input/"*.tar.gz -C "$root/src"
    )
    sleep 2
done
for stage in a 'second build'; do
    (
        root="$work/$stage"
        export TMPDIR="$root/tmp" CARGO_TARGET_DIR="$root/target"
        cd "$root/src"
        python -IB -m build --wheel --no-isolation
        python -IB tools/check_wheel.py dist
    )
done
python -IB "$work/a/src/tools/check_reproducibility.py" \
    "$work/a/src/dist/"*.whl "$work/second build/src/dist/"*.whl
```

### Source archive result

**The original source archives differed.** Both passed the source
inventory check. All 650 regular files had matching content and all 715
members had matching names, order and modes. The gzip headers recorded
build time. The tar modification times, related header checksums and PAX
timestamps differed for 65 directories and seven generated files. These
files were the top-level `PKG-INFO`, `setup.cfg` and five files under
`python/hug.egg-info/`. Every member also carried the local builder's
numeric IDs and user and group names.

| Original source archive | Bytes | SHA-256 |
| --- | ---: | --- |
| First | 1,170,746 | `10d2405b5379c2e7f70071f914bf42229fdb0932b9e0c7108c8370ccab02492a` |
| Second | 1,170,677 | `d5bb5b2300073b0b0235ef22f956caed4327e0c07a47aeeaec4a595827412282` |

A diagnostic repack in memory set each tar member's modification time
and the gzip timestamp to the revision epoch. It removed the PAX `mtime`
field, set both numeric IDs to zero, cleared user and group names and left
the gzip filename empty. With the original member order, both outputs
were 1,140,267 bytes with SHA-256
`63f9d5cd6e8682d7a6cccfe8e1b7dfadd8095261ec292c4ff84b9ff03bc992ab`.
The wheel builds below used the **original** archives.

### Wheel result

**Both wheels were byte-identical.** The comparison tool found 45
matching entries with identical ZIP metadata, ordering and comments.
`cmp` agreed. Each wheel passed its own offline installation, base-only
optional capability checks, 76-file manual export, forced reinstall and
removal. The wheels were built independently from distinct source archive
bytes, so their agreement cannot certify source archive reproducibility.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Linux x86-64 cp311-abi3 wheel | 5,791,771 | `ea61293f95467ed4766324ebfa68cf1acac3199591a20648752e1aa9e1bece05` |
| CLI | 9,864,104 | `127d44f492563ede4be3e6c8fd3f7f556b53df8b6fe9154e03d3a7e7ef151d82` |
| Native extension | 4,819,632 | `35200934aa9623bf781ec3c8ef3e4a86d60b839b3b2a19bc5bdb6d66662087d9` |

These results cover ordinary local builds on one Linux host. Repeat
with independent caches and hosts, on each release platform and after
wheel repair. No artifact was signed or published.

### Retest with deterministic source headers

[Revision e70af14a](https://github.com/hugapi/hug/commit/e70af14ae9b88a3d4f4daad78ccf24721e919f82)
normalizes the headers during source packaging. Repeat the two-tree
procedure above with `revision=e70af14ae9b88a3d4f4daad78ccf24721e919f82`.
The revision epoch was `1798233467`. After the source loop, compare
the two independent artifacts directly.

```sh
cmp "$work/a/input/"*.tar.gz "$work/second build/input/"*.tar.gz
```

Both source archives passed and matched byte for byte. A third fresh
export with `umask 077` and `find . -type f -exec touch -d @1712345678 {} +`
before the sdist build produced the same bytes. The gzip header omitted
the filename. Across all three archives, each of the 650 files had mode
0644 and each of the 65 directories had mode 0755. Every member had
the revision timestamp, zero numeric owner and group IDs, empty owner
and group names, and no PAX fields.

Two additional source-only controls checked the epoch input. With
`SOURCE_DATE_EPOCH` unset, the gzip and tar timestamps were zero.
A value of `4294967296` failed with an explicit gzip timestamp error.
Always pin the same valid epoch across the source and wheel stages.

The independently compiled wheels matched by `cmp` and by the wheel
comparison tool across all 45 ZIP members. The two offline installation
receipts also matched byte for byte, including `3.0.0-alpha.2+protocol.25`
and the digest of the 76-file installed manual. The manual digest covers
the sorted manifest of relative paths and file hashes.

| Artifact | Bytes or files | SHA-256 |
| --- | ---: | --- |
| Source archive | 1,144,153 bytes | `45f2fc6a59036faafe5a3d5d5298dbc54d5fe4aa1cff15e88985f0bb7ec256bd` |
| Linux x86-64 cp311-abi3 wheel | 5,791,533 bytes | `ae8c704083af937add7ab772a713e7c2159ac857f9b13d3063c53ab1d78479d8` |
| CLI | 9,864,328 bytes | `8f32dd351d1f0b602fbf5a96c3a8a425754e2156c3642daa331ed6c1d6f1d758` |
| Native extension | 4,819,632 bytes | `35200934aa9623bf781ec3c8ef3e4a86d60b839b3b2a19bc5bdb6d66662087d9` |
| Installed manual | 76 files | `206206ef968a808af35b123e61faa9851c3bbb4d029f77e1d30314212aedbd92` |

To repeat the receipt check on this revision, run after both wheels finish.

```sh
for stage in a 'second build'; do
    (
        root="$work/$stage"
        cd "$root/export"
        cp "$root/src/dist/"*.whl "$root/input/"
        python -IB tools/check_wheel.py "$root/input" --receipt "$root/receipt.json"
    )
done
cmp "$work/a/receipt.json" "$work/second build/receipt.json"
```

### Why another wheel from the same archive had a different digest

The shared build of `e70af14a` produced a 5,788,710-byte wheel from the
same source archive and epoch. Its receipt agreed on the source digest,
manual and protocol. The compiler patch release differed. The separate
builds above used Fedora rustc **1.100.0** (`0ef1bc386`). The shared
target recorded Fedora rustc **1.100.1** (`20ddd0171`). Both used Cargo
1.100.0 and LLVM 23.1.6.

To test that explanation, I extracted the same archive again and repeated
the wheel-only build with the 1.100.1 compiler and its matching standard
library. This run kept the independent build's CPU mask and used fresh
source, temporary and Cargo target directories. The wheel passed the
offline installation checks and matched the shared build byte for byte.
Reusing the shared target was unnecessary.

| Artifact with rustc 1.100.1 | Bytes | SHA-256 |
| --- | ---: | --- |
| Linux x86-64 cp311-abi3 wheel | 5,788,710 | `2e6014c55428ef582c81d1ee335098df2e549d2fc8f2f3d53a2191df6a22356f` |
| CLI | 9,859,576 | `b62a59296c696374ab734391af7afddc9f067c967f852e20f515c7a836f288d9` |
| Native extension | 4,818,840 | `0b04bb6e983363c1a2e454e79bd13b2bef6d37d60656eda886c18e5d325ad889` |

Across compiler versions, 42 of 45 unpacked members were identical.
Only the CLI, extension and their two rows in `RECORD` changed. Member
order and the ZIP metadata fields checked by the comparison tool matched.
Capture `rustc -vV` and `cargo -V` at build time with the artifact
receipt. Pin the compiler through the patch release for byte comparisons.

## Protocol 26 with shared, empty and warm Cargo targets

At [36f9d8ac](https://github.com/hugapi/hug/commit/36f9d8ac9a40fe4b1ab1aeb5cff9b4ca7bdaf313),
all three Linux x86-64 wheels matched byte for byte across 47 entries.
Both the shared-target build and the fresh build passed the offline
installation, removal and manual checks. Their receipts matched.

Use `SOURCE_DATE_EPOCH=1798248723` with Fedora rustc 1.100.1
(`20ddd0171`), Cargo 1.100.0, LLVM 23.1.6 and CPython 3.12.16. The
build environment used build 1.6.1, setuptools 84.2.1, setuptools-rust
1.14.0, wheel 0.48.0, pip 26.1.2 and zlib 1.3.1.zlib-ng.

1. The first build used a Git export, `python -IB -m build --no-isolation`
   and the existing verification Cargo target.
2. The second followed the [local procedure](#local-linux-procedure)
   with the first build's verified source archive, a new extraction
   path containing a space and empty temporary and target directories.
   A separate `git archive` export under `umask 077` also reproduced
   the compressed source archive exactly.
3. To exercise actual cache reuse, repeat the second wheel command
   with the same paths and `--outdir ../warm`. Compare both pairs
   with `tools/check_reproducibility.py`. Across the extension and CLI
   builds, both initial logs had 191 `Compiling` and 50 `Fresh` lines.
   The repeat had zero `Compiling` and 241 `Fresh` lines.

| Artifact | Size | SHA-256 |
| --- | ---: | --- |
| Source archive | 1,181,633 bytes | `908a307bb39739abc0bb9b8265f43fa871fe86cf9cf98fd0c017715ec4677b0b` |
| Linux x86-64 cp311-abi3 wheel | 5,808,216 bytes | `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f` |
| CLI | 9,887,352 bytes | `3d6bdc77bd79c5f52723b9c336d5baf2f5486cfc2fe77fb55ff179b99472e862` |
| Native extension | 4,827,208 bytes | `8c04c507e8ff3e2de18aa6dbfdaa7c504c627681b7ce5441318b1320eebcfa99` |
| Installed manual | 76 files | `089de7f74f121d393664f859da1cdcd41b75d9461c4001031646e297a72f9e61` |

The builds shared one machine, toolchain and offline Cargo registry.
This comparison covers the Linux wheels before any manylinux repair
or signing step.

### Hosted manylinux verification

[Run 51878060602](https://github.com/hugapi/hug/actions/runs/51878060602/job/160390636314)
passed at [79c44494](https://github.com/hugapi/hug/commit/79c44494470b3606510bd810c60fc5074f58824f).
The workflow built once on CPython 3.12.16 with rustc and Cargo 1.100.0,
then used auditwheel 6.8.2 to repair the wheel. The job logged the
following receipt and retained no downloadable artifacts.

| Output | SHA-256 |
| --- | --- |
| `hug-3.0.0a2.tar.gz` | `2ede0fe8eb23de5665005fe616b2bb9adf6954374f4f13ad4aaa84cbc13d417f` |
| `hug-3.0.0a2-cp311-abi3-manylinux_2_28_x86_64.whl` (5,553,677 bytes) | `c892b2c2e47f52ebf9a76a570901f1405c00ff23bffb7978b40434ec54eba4b6` |
| Installed manual (76-file manifest) | `089de7f74f121d393664f859da1cdcd41b75d9461c4001031646e297a72f9e61` |

The [portable script](portable.sh) checked the same repaired wheel in
a network-disabled container on CPython **3.11.18, 3.12.16, 3.13.18,
3.14.11 and 3.15.3**. All five receipts matched, including
`3.0.0-alpha.2+protocol.26`. Each interpreter passed six packaging
checks, three base-install checks, six `--forms` checks and the six
packaging checks again after reinstall. No tests skipped. The forms
checks covered missing Qt and Playwright before project import, two
file-input cases and two reader-filter cases over loopback. They did
not launch a desktop or browser.

The installed manual matches the local `98c4716d` wheel above. The
[revision changes](https://github.com/hugapi/hug/compare/36f9d8ac...79c44494)
affected the workflow, status and a research note included in the
source archive. The hosted epoch was `1798248770`. The different
compiler, build environment and repair step also limit the comparison.
Testing one repaired wheel five times leaves independent reproduction
of that wheel unverified.

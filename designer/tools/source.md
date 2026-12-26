# Build an editor wheel from a source archive

Use a trusted Git revision. The script packages the commit, ignoring local
edits. Creating the archive runs that revision's build code. Checking one
reads the archive without extracting it, importing apps or running setup.
Keep the checkout, tool versions and hashes with the result. The check
detects a difference from the requested sources. Authenticate the build
and provenance separately.

## Repeat on Linux

Start at the checkout root with the [wheel tools](README.md), Git,
CPython 3.12 and Rust. Install `build==1.6.1` in the build environment.
Cache locked Cargo dependencies for the root and the editor first.
The offline procedure uses a disposable tree for
[hug's normal build](../../packaging/README.md) and a separate target for
each wheel. Only extract source archives you have verified and trust.

```sh
(
  set -eu
  commit=$(git rev-parse --verify HEAD)
  work=$(mktemp -d)
  echo "Private build in $work"
  mkdir "$work/checkout" "$work/dist" "$work/unpacked"
  git archive "$commit" | tar -xf - -C "$work/checkout"
  export PIP_NO_INDEX=1 CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=2
  export CARGO_TARGET_DIR="$work/hug-target"
  python -IB -m build --no-isolation --outdir "$work/dist" "$work/checkout"
  python -IB "$work/checkout/tools/check_wheel.py" "$work/dist"
  python -IB designer/tools/source.py "$commit" --outdir "$work/dist"
  python -IB designer/tools/source.py "$commit" --check "$work"/dist/hug_studio-*.tar.gz
  export CARGO_TARGET_DIR="$work/editor-target"
  tar -xzf "$work"/dist/hug_studio-*.tar.gz --strip-components=1 -C "$work/unpacked"
  cargo test --locked --manifest-path "$work/unpacked/designer/Cargo.toml"
  python -IB -m pip wheel --no-deps --no-build-isolation --no-cache-dir \
    --wheel-dir "$work/dist" "$work"/dist/hug_studio-*.tar.gz
  python -IB "$work/checkout/designer/tools/check_install.py" "$work/dist"
  sha256sum "$work"/dist/*
)
```

## What travels with the editor

[The helper](source.py) selects tracked Rust and browser sources, both
Cargo manifests, the editor lockfile, the Python launcher, the shared
build helper and the board fixture used in native tests. The four local
crates are `hug-author`, `hug-core`, `hug-render` and `hug-source`. They
keep their original relative paths and inherit the workspace metadata.
The archive combines the editor and its four dependencies in one Cargo
workspace. The editor is the default member, its release profile applies
at the root, and its unchanged lockfile moves to the workspace root.
The four libraries omit their own test-only dependencies, which are
outside the editor lock. Staging checks that every other section survives.
Run framework crate tests in the full checkout.

The staged Python project points setuptools at `designer/Cargo.toml`.
A short root setup script delegates to the same editor build hook as
a checkout build. The original checkout stays untouched.

The archive excludes the hug CLI and Python extension, registry sources,
unrelated examples, research data, frontend dependencies and build outputs.
Developers still need Rust and the locked Cargo dependencies to compile it.
Users installing platform wheels need neither. The installed Python and
browser suites use the matching full checkout for fixtures.

The checker compares every staged file, verifies the manifest, checks the
generated metadata and rejects unknown files, links and duplicate names.
Normalized archives use fixed ownership, modes and timestamps. The editor
and hug license text must match, and both packages and all four local
crates must declare MIT. The installed checks verify wheel RECORDs and
look for checkout, temporary build and Cargo paths in the native payload.
These checks cannot identify every possible machine-specific string.
See [the regression tests](../tests/test_source_package.py).

## Private rehearsal on 25 December 2026

Both builds used `25ac88aec3ab88b97abaaec1481f38f2a3f2c83e` (hug
`8e5faade`), CPython 3.12.16, rustc 1.100.0, setuptools 84.2.1,
setuptools-rust 1.14.0 and build 1.6.1. The editor staging helper was
developed separately against this revision. Two fresh editor builds
produced identical 281,261-byte normalized source archives with 109
regular files. The SHA-256 of `SOURCES.txt` was
`7ce23865d2484003a9b9ee54958aadf31e1923f0ca73b400fe82c816b9524588`.
The original setuptools archives contained local account names in tar
headers. hug's unmodified source archive remains a private build input.
Its release process needs a clean builder. The editor executable differed
between a raw sdist build and a separate pip build from normalized
sources. The archive comparison establishes no binary reproducibility.

The unpacked editor passed 96 native tests. Both pairs passed 99 backend
tests each on the Linux host. The normalized rebuild used the
[glibc 2.28 sysroot and repair procedure](README.md#manylinux-x86-64-rehearsal-25-december-2026).
The resulting pair passed the same 99 cases on each of CPython 3.11.18,
3.12.16, 3.13.18, 3.14.11 and 3.15.3 in an offline container. All 495
checks passed without skips, including reinstall and removal coverage
in the harness. This was a development pair and a same-version reinstall.

| Private artifact | SHA-256 |
| --- | --- |
| hug source | `27bca1f7885a64043f5802fdadbd846eb8ca5bf76ed731c624691c8ec0a505e6` |
| hug studio source | `e8f939fb0e7b11ae2d6529ded41ee7a890bb941991806b05db5665620dc0bcde` |
| hug host wheel | `c5db28c3d007addc2d459b5b964fe14e298ee38b015527cb0f58fb09455ae446` |
| hug studio host wheel | `7897ba90b3967d8b35c1d6aee99c0b0098d77c5b70fe5ee1acd0cdc3691e2e02` |
| hug manylinux wheel | `f560f96d7cd78f34e7c512991eb40820424058a6c5b83850d318fbc1fd35c2d8` |
| hug studio manylinux wheel | `6a4248ab07527d77b6d01f5cc39710415d11b60fd360dd15a5f5bf4e74e7a85d` |

From the unpacked editor, `cargo metadata --frozen --format-version 1
--filter-platform x86_64-unknown-linux-gnu --manifest-path designer/Cargo.toml`
listed five local MIT declarations and 160 registry packages, including
test and build dependencies. Every package declared a license. The graph
includes `version-ranges` 0.1.3 under MPL-2.0 and packages with Unicode
and BSD declarations. Check the actual redistributed dependencies,
notices and source availability for every candidate and platform before
release. This metadata inventory cannot determine which code was linked.

## Protocol 23 source rehearsal

On Linux x86-64, the verified source archive at `e5265e00` passed 128
native tests in its unpacked directory. An offline wheel built from that
archive passed 154 installed checks on each of CPython 3.12.16 and 3.15.2,
including removal. The paired hug wheel came from `743e187a`. Keep the
test harness and source revision together. A previous run with an older
archive and newer tests failed on a subsequently added undo warning.

| Local artifact | SHA-256 |
| --- | --- |
| hug-studio source | `2e29e684abab1c466d6ada10e0fb80e72a70282b2400616b14f1b03e9756a79a` |
| hug-studio wheel from archive | `02ccec4cb018bc5b723ea368aa1f9e1fb59a6a5c03b57e0295782cc166c36e94` |
| hug wheel | `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe` |

## Check the editor's native dependency notices

The editor links a different set of crates from the hug CLI and extension.
Its wheel and source archive carry the project's [MIT license](../LICENSE)
and the [editor notices](../THIRD_PARTY_NOTICES.txt). The Linux CI job
checks the text against the editor lockfile. To reproduce from a complete
checkout, start in `designer/` and populate the Cargo cache once.

```sh
cargo fetch --locked
python -IB tools/studio_notices.py
```

After changing dependencies, review a candidate before replacing the file.

```sh
mkdir -p target
python -IB tools/studio_notices.py --write target/THIRD_PARTY_NOTICES.txt
git diff --no-index THIRD_PARTY_NOTICES.txt target/THIRD_PARTY_NOTICES.txt
```

The [editor command](studio_notices.py) uses the [shared notice collector](../../packaging/notices.md)
with the editor workspace, product and Cargo.lock. It reads verified
crate archives for Linux x86-64, Windows x86-64 and both Mac architectures.
The first inventory covers 137 registry dependencies with 107 distinct
texts. It describes normal build inputs, including alternative licenses.
Binary contents, redistribution obligations and any platform libraries
added during wheel repair still need separate release review.

## Protocol 26 double build on Linux x86-64

At `8e462314`, two fresh archives and two independent wheel builds matched
byte for byte. Both runs used one Fedora host, CPython 3.12.16, build 1.6.1,
setuptools 84.2.1, setuptools-rust 1.14.0, wheel 0.48.0, packaging 26.4,
rustc and Cargo 1.100.0, three Cargo jobs and `SOURCE_DATE_EPOCH=1798249596`.
The previous separate Cargo workspaces produced different local crate
identifiers across build directories. This result covers the staged workspace.

| Artifact | SHA-256 |
| --- | --- |
| hug studio source | `bdfc119208beb5fd3c163fe873dce49256b374d811bd376cedd46efe9a5871cb` |
| hug studio wheel | `96f1199d16aff0ced6a5488fb1efbcf13e38ac34bd5cb98b8f8224ab31c8d1ea` |
| paired hug wheel from `36f9d8ac` | `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f` |

Set `export SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$commit")`
before staging. Repeat the archive and pip wheel commands in two empty
directories with separate Cargo targets. Use `cmp` on each pair and
`python -IB tools/check_reproducibility.py FIRST.whl SECOND.whl` from
the repository root. All 33 entries matched including ZIP metadata and
order. The unpacked source passed 130 offline locked Rust tests.

The [installation exercise](README.md) ran 175 tests each on CPython
3.11.15, 3.12.16, 3.13.18, 3.14.10 and 3.15.2. Seven Qt tests skipped
per interpreter without Qt. The 3.13 executable path also exceeded the
test's portable shebang limit, skipping exact editor dispatch there.
Installation, removal and dependency checks succeeded on all five.

General discovery on 3.12 ran 327 tests with seven Qt skips. CPython
3.15.2 with PySide6 6.11.2 offscreen passed 205 Qt tests in one process
and all 12 native run checks. The [application exercises](../research/acceptance/README.md)
passed 14 native and 33 browser tests, with Chromium and a second Firefox
board reader. These automated local results apply only to this pair.

## Hosted installation path

The [studio workflow](../../.github/workflows/hug-studio.yml) builds the
editor wheel from the verified source archive on each runner. Git tree
entries and blob bytes come from the selected commit. A developer's
line-ending settings or export attributes cannot omit or rewrite files.
The separate `check_install.py --build` shortcut still uses the working
checkout for testing local changes.

On Linux, the two source builds at `8fe970cd` produced matching editor
wheels with SHA-256
`a9a0ac71debe3d367013b0df33499df86122e9782e0bf41fd09e32686ccd6406`.
The 175 installation checks ran on each of the five interpreters above.
The editor dispatch test now passes on all five, including the long
3.13 path. Seven checks per interpreter required a separate Qt environment.

The local rehearsal of the workflow's archive selection at `fe151837`
used the 157-file source archive and an empty offline Cargo target.
The editor wheel
`add8dc6fed353994166de155c8abd41d02580ccb9a912f65235e243377bd5341`
and hug wheel from `af06f3cd`
`5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727`
passed installation, reinstall and removal on CPython 3.12.16, with
the same seven Qt skips. Hosted results must be checked separately.

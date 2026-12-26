# Native wheel experiment

For [HOPE 321](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-321--Native-Packaging-and-Distribution.md)
we chose one platform wheel. Pip puts a real executable in the environment's
scripts directory alongside the matching Python package and PyO3 extension.
The CLI can print help without launching Python. The extension targets CPython's
3.11 stable ABI. Keep the PyO3 feature and the wheel tag in setup.cfg in sync.

## Repeat the checks

For [repeatable wheel builds](reproducibility.md), set
`SOURCE_DATE_EPOCH` to the revision timestamp before building. Both
the ordinary wheel workflow and the Linux container workflow now pass
that timestamp to the build. Only the ordinary Linux build has been
checked for byte equality across two independent target directories.

Run in a clean CPython 3.12 build environment with Rust, from the repository
root. Use an empty wheelhouse. The default build makes an sdist first, then
builds the wheel from that archive so missing source files surface early.

```sh
python -m pip install build "setuptools>=77" "setuptools-rust>=1.12"
python -m build --outdir wheelhouse
python tools/check_wheel.py wheelhouse
python tools/compare_wheels.py
```

The smoke test installs a local wheel into a temporary environment whose
path contains spaces. It disables index access and leaves the compiler off
PATH. It checks native help, version agreement, typing files and a Python
function using SQLite, repeats the checks after a forced reinstall and
verifies removal. Run the full installed test suite separately.

The checker prints the wheel SHA-256 and verifies both native files against
the filename and internal WHEEL tag before installation. Hug builds use
one explicit platform tag. The checker rejects `any` and combined claims
such as `any.linux_x86_64` even when pip accepts the local architecture.

When the directory also contains a matching source archive, the checker
compares its build files, workspace crates (including author fixtures),
Python package, tests, documentation, examples and exercise inputs against
the checkout. It allows setuptools to append generated egg metadata to
`setup.cfg`. Benchmark tests need their drivers at discovery time, so the
archive includes those scripts and their helpers without raw results.

To run just this preflight, start in a clean checkout and use a fresh output
directory. The checker reads the archive without extracting it or running
the packaged code. It checks required inputs and does not audit extra files.

```sh
python -m build --sdist --outdir wheelhouse
python -IB tools/check_wheel.py wheelhouse/hug-*.tar.gz
```

On Linux and Windows the wheel checker reads the
[ELF machine field](https://man7.org/linux/man-pages/man5/elf.5.html)
or [PE machine field](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format#machine-types).
These checks distinguish 64-bit x86 and Arm. They cannot establish library
compatibility or prove a binary works on another operating system. Keep
the digest and the output of the [two-version check](upgrade.md) with
the candidate.

## Run the installed suite outside the checkout

For an offline Unix rehearsal, start in a clean checkout with the build
tools above already installed and the locked Cargo dependencies cached.
Use a trusted source tree. The commands build and run native code and
application examples, including temporary loopback servers.

```sh
(
  set -eu
  work=$(mktemp -d)
  echo "Keeping artifacts in $work"
  export PIP_NO_INDEX=1 CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$work/target"
  python -IB -m build --no-isolation --outdir "$work/dist"
  python -IB tools/check_wheel.py "$work/dist"
  python -m venv "$work/env"
  cd "$work"
  export PATH="$work/env/bin:$PATH"
  unset PYTHONPATH HUG_BIN HUG_PYTHON
  python -IB -m pip install --no-deps dist/hug-*.whl
  mkdir archive
  tar -xzf dist/hug-*.tar.gz --strip-components=1 -C archive
  cargo build --manifest-path archive/Cargo.toml --locked -p hug-author --examples
  fixtures="$CARGO_TARGET_DIR/debug/examples"
  export HUG_ACTOR_FIXTURE="$fixtures/actor_fixture"
  export HUG_AUTHOR_FIXTURE="$fixtures/author_fixture"
  export HUG_INSERT_FIXTURE="$fixtures/insert_fixture"
  export HUG_MANAGE_FIXTURE="$fixtures/manage_fixture"
  export HUG_READERS_FIXTURE="$fixtures/readers_fixture"
  export HUG_REPAIR_FIXTURE="$fixtures/repair_fixture"
  export HUG_REPAIR_BATCH_FIXTURE="$fixtures/repair_batch"
  export HUG_REPEATED_TABLES_FIXTURE="$fixtures/repeated_tables"
  export HUG_SECTION_FIXTURE="$fixtures/section_fixture"
  export HUG_STUB_FIXTURE="$fixtures/stub_fixture"
  python -IB -m unittest discover -s archive/tests -v
)
```

The suite runs from the unpacked archive against the installed package.
Review skips for optional dependencies, feature builds and platform-specific
cases. Run browser tests separately from the checkout. Use the wheel in
`dist` with a previous trusted release for the [upgrade check](upgrade.md).

## Verify the installed core after adding Qt

Two development wheels can share the same Hug version and worker
protocol. With pip 26.1.2 on Linux, installing a second wheel with
`[native]` added Qt but kept the first core. Both `pip check` and
`hug --protocol` succeeded. The CLI and six package files still differed
from the requested wheel.

Start in a fresh environment with the trusted Hug wheel and compatible
PySide6 Essentials and shiboken6 wheels in `wheelhouse`. From the source
root in Bash, select exactly one candidate.

```bash
set -eu
wheels=(wheelhouse/hug-*.whl)
test "${#wheels[@]}" -eq 1
test -f "${wheels[0]}"
export HUG_TRIAL_WHEEL="${wheels[0]}"
python -IB -m pip install --no-index --find-links wheelhouse --only-binary=:all: "${HUG_TRIAL_WHEEL}[native]"
python -IB -m pip check
python -IB tools/check_wheel.py --installed "$HUG_TRIAL_WHEEL"
```

The checker locates the installed command and files through the distribution's
`RECORD` and compares their bytes with the selected wheel. It excludes
installer-generated files and the rewritten `RECORD`. It cannot identify
unrecorded files left in the environment. Use a clean environment for
release checks. Keep the original verified digest with the results
and check Qt startup separately.

## macOS architecture checks

An installed test on Apple Silicon can succeed even when the wheel
incorrectly advertises Intel support. In [the earlier macOS build](https://github.com/hugapi/hug/actions/runs/51753072698/job/159990251240)
the filename said `universal2`, but the log showed only one host Rust
build of each binary. Rebuild such artifacts before distribution.

The [wheel build hook](../setup.py) now runs `/usr/bin/lipo -archs` on
both the staged `hug` executable and Python extension. It preserves the
deployment target from setuptools and uses the architectures present
in both binaries. A single architecture produces `arm64` or `x86_64`.
Only a matching pair of dual-architecture binaries produces `universal2`.
Different architectures fail the build. No extra environment variables
are needed for a native build with Apple's command line tools installed.

Run `python tools/check_wheel.py wheelhouse` on macOS. Before installation
it inspects both archived binaries and requires agreement with the filename
and the internal WHEEL tag. Verify the target architecture on a matching
runner before claiming support. This check does not establish the oldest
macOS version on which the executable will run.

## Why one wheel?

A development snapshot of 3.0.0a1 on Linux x86-64, CPython 3.12.16,
rustc 1.100.0, setuptools 84.2.1, setuptools-rust 1.14.0 and pip 26.3.1
gave these results. Each layout started from the same source copy with
an empty Cargo target and a populated dependency cache.

| Layout | Wheel bytes | Unpacked bytes | Stage and build | Offline pip install |
| --- | ---: | ---: | ---: | ---: |
| Combined | 2,185,623 | 5,064,683 | 18.06 s | 306 ms |
| Exactly pinned pair | 2,187,592 | 5,066,453 | 18.04 s | 281 ms |

These single runs check feasibility. Timings include process startup and
shouldn't be used to rank the layouts. Unpacked sizes sum archive members,
excluding installer-generated files. On Linux, nm found 270,473 bytes of
same-name, same-size text symbols in both binaries in each layout. This
estimate misses inlined code and doesn't establish byte identity.

Both layouts passed the same installed tests. Splitting saved no native
payload and produced a CPython 3.12-specific tag on the standalone CLI wheel
with this backend configuration. Combining avoids resolving two distributions
and keeps one artifact for compatible CPython versions on the same platform.
The split experiment uses temporary files only.

These are host builds. Release work still includes broader platform
coverage, [cross-version upgrades](upgrade.md) beyond Linux host wheels, free-threaded evaluation
and repeated timing with cold and warm caches.

## Historical source archive check

At `5da79b96`, an offline Linux x86-64 build with CPython 3.12.16 and
rustc 1.100.0 produced the following local artifacts. The hashes identify
one run. Archive timestamps and toolchain inputs can change them.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `hug-3.0.0a1.tar.gz` | 272,360 | `370d9e3404258853486d9c7f0ba29f6d17445a5a2658a5e22d257e57db28c1bf` |
| `hug-3.0.0a1-cp311-abi3-linux_x86_64.whl` | 4,682,643 | `82d88b1410e0701c7581d828a1291a056444f60239cee3a7299262ac1e4956e3` |

The unpacked archive contained all 51 crate files and all 45 test modules
imported. Seven reload and six lifespan tests passed on 3.12. The same
wheel passed five packaging tests on CPython 3.11.15, 3.12.16, 3.14.10
and 3.15.2. The clean install check also returned `45.0` for shipping,
passed after a forced reinstall and verified removal. The Windows dependency
tree excluded the Unix reload crate. Windows execution was untested in
this experiment. Auditwheel reported a glibc 2.39 floor, motivating a
separate build for older Linux hosts.

## Linux portability check

From the root of a clean checkout on x86-64 Linux, run either command
with a new destination directory. Omit the argument to discard artifacts
after testing, as the [workflow](../.github/workflows/portable.yml) does.
It runs manually or when the workflow, packaging scripts, Cargo.lock
or pyproject.toml change on
`codex/hug-3`. Nothing is published.

```sh
bash packaging/portable.sh ./wheelhouse
CONTAINER_ENGINE=podman bash packaging/portable.sh ./podman-wheelhouse
```

The first container downloads Rust and build dependencies and builds the
wheel from the source archive in a digest-pinned
[PyPA AlmaLinux 8 image](https://github.com/pypa/manylinux#manylinux_2_28-almalinux-8-based).
It uses the Cargo lockfile and checks the Rust installer checksum. The
[platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/#manylinux)
targets x86-64 Linux with glibc 2.28 or later. Auditwheel inspects the raw
wheel, repairs it for that policy and inspects the result. A newer glibc
symbol requirement needs a rebuild. [Auditwheel cannot lower that requirement
or detect every dynamically loaded library](https://github.com/pypa/auditwheel#limitations).

A fresh container runs without network access. It checks the same wheel
against the staged source and exercises install, invocation, reinstall
and removal on standard CPython 3.11 through 3.15. Each interpreter writes
a temporary receipt with the protocol, wheel and source archive identities,
and a digest of the exported manual. The check compares every receipt with
3.11 and prints the matching JSON in the job log. Only the original build
outputs go to the requested wheelhouse. Success covers those
interpreters in this image. Other distributions, architectures, musl
and free-threaded builds need their own evidence. When refreshing the
image digest, confirm those interpreter paths still exist and rerun
the checks before accepting the new image.

### Exercise the installed forms offline

The portable check runs four HTTP tests after the first installation
on each interpreter. To repeat this step with a trusted local wheel
without building a container, run

```sh
python -IB tools/check_wheel.py --forms wheelhouse
```

The temporary environment imports the installed Hug before loading the
test helpers. Each test starts the installed executable on loopback.
The checks send binary and empty files, reject missing and oversized
selections, and submit a form with two independently filtered tables.
Invalid selections must leave the readers and writer untouched. These
tests use only the standard library and Hug. They need loopback access
but no package index, browser, Pillow or compiler.

The protocol 16 Linux x86-64 host wheel passed the four checks on
CPython 3.11.15, 3.12.16, 3.14.10 and 3.15.2. This trial left 3.13
and the manylinux container run unverified. For a standalone Python
installation linked from another directory, invoke its actual interpreter
path if the temporary environment cannot find `encodings`.

### Local portability evidence

The first rootless Podman trial used the image pinned in `portable.sh`,
rustc 1.100.0 and auditwheel 6.8.2. Both audits reported a glibc 2.28
floor. The wheel unpacked to 13,098,237 bytes. All five packaging tests
passed before and after reinstall on CPython 3.11.18, 3.12.16, 3.13.18,
3.14.11 and 3.15.3. Each shipping and removal check passed. This was a
local development snapshot separate from the historical build above.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `hug-3.0.0a1.tar.gz` | 289,134 | `5d59048faf08a4a96cf4247c3bda79563ef6b8fbd8aaec2159ad96b9d1b37e4f` |
| `hug-3.0.0a1-cp311-abi3-manylinux_2_28_x86_64.whl` | 4,704,469 | `3d6574367898a70ec1d859b4abaaf746cabfce3fbb30688a7353ce78fc08b7ed` |

The historical artifacts above predate the PyO3 update in the
[dependency review](dependencies.md). Keep them as test evidence only.
Use a fresh build for verification and distribution.

## Build paths in native files

Rust can embed the compiler's input paths in panic locations. A Linux
build of the protocol 12 adapter and CLI contained 225 and 326 references
respectively to an absolute Cargo cache directory. The wheel build now
uses [rustc path remapping](https://doc.rust-lang.org/rustc/remap-source-paths.html)
for the build root, Cargo home and target directory. The stable labels
are `hug`, `cargo` and `target`. The compiler still reads the original files.

Use a clean release build environment. The hook preserves explicit
`CARGO_ENCODED_RUSTFLAGS` or `RUSTFLAGS` in
[Cargo priority order](https://doc.rust-lang.org/cargo/reference/config.html#buildrustflags)
and supports paths with spaces. Target-specific Cargo settings can
override global build flags. Check the actual candidate on each platform.
The wheel checker looks for the local checkout and Cargo cache prefixes in
both native files, including the standard `.cargo/registry/src` path
component. It reports a failure without printing the local paths.
This check covers recognizable Rust source locations. It cannot establish
byte-for-byte reproducibility or detect every path a linker might embed.

### Separate macOS runners

Run the wheel suite independently on Apple silicon and Intel. The Apple
silicon job for run 51832921914 ended before a runner was allocated.
[Run 51835752801](https://github.com/hugapi/hug/actions/runs/51835752801)
subsequently passed on both architectures at `33103e71`.
Intel coverage gives a second native Mach-O build and a separate check of
macOS application behavior. Each architecture requires its own passing
artifact and evidence. See [GitHub's standard hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

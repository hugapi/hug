# Rehearse installation and removal

Use a clean checkout and a disposable CPython 3.12 build environment. The
editor wheel contains an isolated Python launcher and the native editor
with embedded browser assets. hug is a separate wheel. Build from the
entire checkout so Cargo can find the shared framework crates. For a
standalone source archive, use [the source distribution helper](source.md)
to stage the required crates from a single Git revision.

With a stable Rust toolchain installed, run from the checkout root.

```sh
python -m pip install --only-binary=:all: setuptools==84.2.1 setuptools-rust==1.14.0 wheel==0.48.0 packaging==26.4
python -IB designer/tools/check_install.py --build designer/wheelhouse
```

The build uses the locked Cargo dependencies and may need network access
to obtain crates. Both native build hooks remap local source, Cargo and
target paths, including when building the editor wheel separately from a
full checkout. Choose a fresh output directory for every build. Omit
`--build` to check an existing pair. Keep exactly one current hug wheel
and one current editor wheel together. In particular, keep older
`cp312-cp312` editor builds separate. Use artifacts built from trusted
source. A matching RECORD can detect accidental corruption but cannot
authenticate the builder.

The checker verifies the wheel contents and metadata, including the two
launcher files, a native script and the MIT license. It compares the Linux
ELF64 or Windows PE32+ header, or the macOS Mach-O slices, with the wheel
platform tag before installation. This catches mismatches even if the
archive has an internally consistent RECORD. It installs into two fresh
virtual environments from local files with pip's indexes disabled. It
saves a shipping design, reinstalls the editor, opens the same design and
runs [form](../docs/runtime.md) and [page](../docs/layout.md) checks first.
It then runs each remaining backend suite in its own process. Each one has
a separate hug-only Python available for checking the saved application.

Name a new backend suite `test_*_runtime.py` in [tests](../tests). The
checker picks it up automatically. The browser-only
`test_signature_runtime.py` is explicitly excluded and runs with
`test_editor.py` in Chromium. Use the complete checkout for tests.
The suggestions suite reads the [tool library fixture](../research/acceptance/library.py).
The clean test environments contain neither test code nor Playwright.

After removing hug studio, the checker confirms that the launcher module
and executable are gone, the project bytes are unchanged and hug still
reads the button.

## Test one pair on several interpreters

hug studio runs Rust as a separate process. Its standard-library launcher
loads no Python extension, so the editor wheel uses `py3-none` and keeps
its native platform tag. `Requires-Python` sets a 3.11 floor. hug supplies
the CPython extension in its own `cp311-abi3` wheel. Both packages must
be compatible with the destination interpreter, OS and architecture.

Repeat `--python` for each trusted interpreter installed on this machine.
The checker creates a new pair of environments for each one. Without
`--python` it uses the interpreter running the checker.

```sh
python -IB designer/tools/check_install.py designer/wheelhouse \
    --python python3.11 --python python3.12 --python python3.13 \
    --python python3.14 --python python3.15
```

### Linux x86-64 rehearsal, 25 December 2026

A private build of `b434a49a` (hug `e90cdcf6`) with the new editor
tag and installer changes passed on CPython 3.11.15, 3.12.16, 3.13.18,
3.14.10 and 3.15.2. Each used the exact pair below. All 78 backend tests
passed on each interpreter, 390 in total. Each run checked the hug-only
and paired installs, a same-version reinstall and removal. A separate
negative check changed the native script bytes in a copy of the editor
wheel and kept its original RECORD. Verification rejected the copy
before installation.

| Development wheel | SHA-256 |
| --- | --- |
| `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` | `865c50992d0fa888a24411e61306c0c3ec1902445d82d1d1ddfe2888a91b783f` |
| `hug_designer-0.1.0a1-py3-none-linux_x86_64.whl` | `b0f407dd2c508c2cdbb7ced8927fba0022de58b1a640b11f59d22bc9da82a2a8` |

These local native wheels exercise one Linux host. This run did not
check manylinux compatibility, other operating systems, other CPU
architectures, browser behavior or later source changes.

### manylinux x86-64 rehearsal, 25 December 2026

Start with the build image pinned in
[hug's portable driver](../../packaging/portable.sh). That driver builds
hug alone. For a pair, use the full checkout and the two-wheel build above
with the image's glibc 2.28 development libraries. Verify both wheels before
and after repair, using a new output directory. In a shell with
`auditwheel` available, run the following from the checkout root.

```sh
set -eu
mkdir designer/wheelhouse/portable
for wheel in designer/wheelhouse/*.whl
do
    auditwheel show "$wheel"
    auditwheel repair --only-plat --plat manylinux_2_28_x86_64 \
        -w designer/wheelhouse/portable "$wheel"
done
for wheel in designer/wheelhouse/portable/*.whl
do
    auditwheel show "$wheel"
done
```

In a fresh, network-disabled copy of the image, mount only the trusted
test sources and the repaired pair as read-only inputs. Use the
`--python` command above with `designer/wheelhouse/portable` and the image's
`/opt/python/cp311-cp311/bin/python` through
`/opt/python/cp315-cp315/bin/python` interpreters. The checker verifies
the repaired RECORDs. It accepts explicit empty directory entries only
when they contain expected files.

For this rehearsal the host's native wheels required glibc 2.39. We
rebuilt from `831893bc` (hug `8a729bb7`) offline with rustc 1.100.0 and
GCC 16.2.1. The host linker used a private sysroot containing
`usr/include`, `usr/lib64` and `lib64` from the pinned image. It used
that sysroot's startup objects and `libgcc_s.so.1`. All 94 backend
tests passed twice on the host, once with LF examples and once with
CRLF examples.
In the image, auditwheel 6.8.2 reported `manylinux_2_28_x86_64` for each
wheel. Only WHEEL and RECORD changed. No shared libraries were bundled.

| Repaired development wheel | SHA-256 |
| --- | --- |
| `hug-3.0.0a2-cp311-abi3-manylinux_2_28_x86_64.whl` | `8a70493dc42718faf828eb311fd2fc99e5a83d55c79d23623307cd405a1ddce3` |
| `hug_designer-0.1.0a1-py3-none-manylinux_2_28_x86_64.whl` | `0a7b71bf33937ace163dfd3ef72aeaa1a8601ab17494c2b1846b2030fb011f8c` |

The repaired pair passed all 94 backend tests on each of CPython 3.11.18,
3.12.16, 3.13.18, 3.14.11 and 3.15.3, totaling 470 checks without skips.
The checker included the directory validation above. Each run exercised
a separate hug-only installation, reinstall and removal. This verifies a
development pair on AlmaLinux 8.10 in an offline container. The build used
a host compiler and a local sysroot. A release candidate still needs its
own isolated build, provenance, matrix and upgrade checks.

## Compare two editor versions

When an older compatible editor wheel is available, supply it separately.

```sh
python -IB designer/tools/check_install.py designer/wheelhouse --previous "$OLDER_EDITOR_WHEEL"
```

This requires an earlier editor version that works with the same hug wheel
and supports the shipping review and save operations. It checks the older
wheel's RECORD before installation and runs `pip check` after each install.
Without `--previous` the check is a same-version reinstall. A passing
reinstall supplies no evidence about upgrades between releases.

### Private upgrade rehearsal on 25 December 2026

Both revisions declare `0.1.0a1`. In an isolated copy of the second
revision we added a local version identifier to the editor's Python
metadata so pip would see a newer wheel. No checkout version changed.
The earlier build predates connected-group copying and the Vim adapters.
Both builds use the same hug `3.0.0a2` from `9716e626`. This checks an
upgrade between development builds with compatible data formats.
The separate [paired upgrade check](paired-upgrade.md) changes both
packages, exercises the protocol handoff and falls back to the earlier
pair. Neither test establishes a release migration or a change to the
receipt format.

To repeat the installed checks on Linux, start at the repository root
in the build environment above with the locked Cargo dependencies
cached. The temporary directory retains the private artifacts.

```sh
(
  set -eu
  work=$(mktemp -d)
  echo "Private output in $work"
  mkdir "$work/old" "$work/new" "$work/before" "$work/after"
  git archive 55f3a383 | tar -xf - -C "$work/old"
  git archive a002676d | tar -xf - -C "$work/new"
  python -I - "$work/new/designer/pyproject.toml" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
source = path.read_text()
old = 'version = "0.1.0a1"'
assert source.count(old) == 1
path.write_text(source.replace(old, 'version = "0.1.0a1+trial.ga002676d"'))
PY
  export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=2
  python -Im pip wheel --no-index --no-build-isolation --no-deps --no-cache-dir \
    --wheel-dir "$work/before" "$work/old/designer"
  python -Im pip wheel --no-index --no-build-isolation --no-deps --no-cache-dir \
    --wheel-dir "$work/after" "$work/new" "$work/new/designer"
  python -IB "$work/new/designer/tools/check_install.py" "$work/after" \
    --previous "$work"/before/hug_studio-*.whl
)
```

All 125 backend tests passed without skips on Linux x86-64 with
CPython 3.12.16. The installer verified the saved form and removed the
editor. These SHA-256 values identify this run. A rebuild can differ.

| Private wheel | SHA-256 |
| --- | --- |
| hug `3.0.0a2` | `0c32d7d4982c48dc5191ff81763791e644a53921659c2183a4f7c8a428f00d7c` |
| hug studio `0.1.0a1` at `55f3a383` | `f60fe4b2f2d6b1556cf4edf49a0c7b607d51ca07d82b031ac4304df308557f69` |
| hug studio `0.1.0a1+trial.ga002676d` | `ff39be14214476467ade79717720552a139f553f25463a65610f80e3d303f419` |

A separate [restart history](../docs/history.md) exercise used the same
three wheels and the [shipping fixture](../tests/test_history_runtime.py).
To repeat it, use a disposable project and private history directory.
Stop the editor between package changes and use pip with `--no-index`
and explicit wheel paths. Keep hug unchanged throughout.

1. With the earlier build, save the button label **Estimate shipping**,
   create the fixture's **Shipping quotes** page with history enabled
   and review undo without saving it. Record the file bytes.
2. Upgrade the editor with `--upgrade --no-deps`. Verify unchanged project
   bytes and the version 1 receipt. The new session rejected the old
   review digest. Review again and undo the page creation.
3. Install the earlier editor with `--no-deps`, review redo and restore
   the page. Compare it byte for byte with the original.
4. Upgrade again, forget the receipt and remove only `hug-studio`.
   Verify that hug can still inspect the saved button. This exercise
   preserved the Python and TOML bytes and removed only the receipt
   when asked to forget history.

## Continuous integration

The [workflow](../../.github/workflows/hug-studio.yml) has read-only
repository permissions and no publication step. It tests CPython 3.12 on
Linux, Windows, Intel macOS and arm64 macOS using
[standard hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
Each platform checks [suite discovery and build flags](../tests/test_installer.py).
A queued macOS run can finish after a later revision starts. Match its
commit to the build under review. Linux also checks
formatting, lint, Chromium, axe, [editing](../benchmarks/browser.md),
[startup](../benchmarks/startup.md) and [session](../benchmarks/session.md)
smoke checks. A green run on one architecture
does not certify other architectures, Python versions or portable Linux
compatibility. Retain the commit, platform and logged wheel hashes
alongside each result.

### Four-platform rehearsal on 25 December 2026

[Draft run 51827129778](https://github.com/hugapi/hug/actions/runs/51827129778)
built and tested development wheels at `974fe203`. Each job passed
14 checks for installer behavior, source packaging and scoring. Linux
also passed 72 Chromium and watcher tests plus the smoke workloads.
The [companion hug run](https://github.com/hugapi/hug/actions/runs/51827129753)
passed all six jobs. The table separates native Rust tests from the
installed backend tests. The platform labels identify the runners.

| Hosted job | CPython | Native passed | Installed passed | Installed skipped |
| --- | --- | ---: | ---: | ---: |
| [Ubuntu 24.04](https://github.com/hugapi/hug/actions/runs/51827129778/job/160227227921) | 3.12.16 | 125 | 133 | 0 |
| [Windows](https://github.com/hugapi/hug/actions/runs/51827129778/job/160227228255) | 3.12.10 | 110 | 123 | 10 |
| [Intel macOS 26](https://github.com/hugapi/hug/actions/runs/51827129778/job/160229820117) | 3.12.10 | 125 | 133 | 0 |
| [arm64 macOS](https://github.com/hugapi/hug/actions/runs/51827129778/job/160231038686) | 3.12.10 | 125 | 133 | 0 |

Windows skipped nine private Unix history tests and one jump test
that uses a POSIX executable script. The wheel tags below identify the
build targets. This rehearsal does not test the minimum macOS versions
in those tags or establish Linux portability.

| Wheel platform tag | hug SHA-256 | hug studio SHA-256 |
| --- | --- | --- |
| `linux_x86_64` | `5bda585809acd06d41a23677a1ac1e470c851fdb70d1e3c3e5294a7b972ff4fb` | `70aafa1a392453dc55e680b2e436899bbbdb50a84c68c29b87d1d0cf4a74afdd` |
| `win_amd64` | `54bde705c7af6decc6f322ae9138092f870d75db9e20fc94707a456f25df6073` | `ac4652a565a97f975428f4525128989c2edb3446911a521faba5d59df7e05cd8` |
| `macosx_10_13_x86_64` | `903b6c83e2020756524a6056a1d24cb2bfa0dab0b0f451d43fbe3b1125e486da` | `2dd0f067dccf7081dcddf028d59fccb51060e48dc4e8a90b2dadb857d01d524e` |
| `macosx_11_0_arm64` | `125cea5e8570e2b37ada146d1e2147f3dd5a70fc269f69773460bac5a868e5e5` | `2116d5f7dd0d2d50ef8308326c5bcd6f0b3b652b1f947c6c238c2ad75e3d50a6` |

This revision precedes the [paired launch check](paired-upgrade.md)
and [Windows rejection fix](../docs/runtime.md). A [later Windows run](https://github.com/hugapi/hug/actions/runs/51828587131/job/160231881845)
at `5e3f4d62` lost the connection while expecting a 403. Check the
specific candidate's own run before relying on this coverage.

## Moving from the earlier editor name

Use a fresh environment for hug studio. The earlier development wheel
installed `hug-designer` and the Python module `hug_designer`. Package
installers treat these as separate distributions. Stop old processes,
keep your project files and install the matching hug and hug-studio
wheels together. For an in-place replacement on the same development
version, run these commands from the checkout root to remove the old
editor and explicitly replace hug.

```sh
python -m pip uninstall hug-designer
python -m pip install --no-index --find-links designer/wheelhouse --pre --force-reinstall "hug[studio]"
python -m pip check
hug design --no-open
```

Existing Python and presentation files keep their names. Recovery
markers and `Designer:` docstring keys are unchanged. Historical
benchmarks and hashes refer to the wheels built at their named revisions.

## Pack a local walkthrough

After the [installation checks](check_install.py), keep the matched
wheels together. On the same build platform, use the trusted wheel
directory and a new ZIP path outside the checkout. The following command
runs both native programs in a disposable environment.

```sh
python -IB designer/tools/walkthrough.py "$WHEELS" "$RUN/try-studio.zip"
```

The [builder](walkthrough.py) checks wheel records, metadata, native
platforms and selected files including the launcher and license. It cannot
establish binary provenance. It installs offline and asks the editor to inspect shipping,
the post board and both [studio pages](../examples/studio/app.py)
without importing the examples. It checks that project
files stay unchanged. It writes only the wheels, their SHA-256 sums,
local task cards, setup instructions, an empty project and the three
example sources. The checksums identify the files. Use a trusted channel
for the kit itself. These are private native development builds.

Extract the ZIP in an empty location on the matching platform. Start
with README.md. The included commands assume a POSIX shell and CPython
3.12 with venv and pip. Keep the application local. See the [owner
walkthrough](../research/trials/owner.md) for how to separate prior
experience from a new observation.

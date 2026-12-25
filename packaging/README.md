# Native wheel experiment

For [HOPE 321](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-321--Native-Packaging-and-Distribution.md)
we chose one platform wheel. Pip puts a real executable in the environment's
scripts directory alongside the matching Python package and PyO3 extension.
The CLI can print help without launching Python. The extension targets CPython's
3.11 stable ABI. Keep the PyO3 feature and the wheel tag in setup.cfg in sync.

## Repeat the checks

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

These are host builds. Release work still includes portable wheel builds
and audits, cross-version upgrade tests, separate free-threaded evaluation
and repeated timing with cold and warm caches.

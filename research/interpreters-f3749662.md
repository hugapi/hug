# One Linux wheel on CPython 3.11 through 3.15

On Linux x86-64, the same local wheel from
`f3749662fbbd81872d239a6732c18d41730c9614` passed
[`check_wheel.py --forms`](../tools/check_wheel.py) on CPython **3.11.15,
3.12.16, 3.13.18, 3.14.10 and 3.15.2**. All five receipts were byte-identical
and reported `3.0.0-alpha.2+protocol.28`.

| Input or output | SHA-256 |
| --- | --- |
| `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` | `0449eea9123832b5b6b2e40c479e25d4f97d7b4905d9cafaacebec4c533df11a` |
| `hug-3.0.0a2.tar.gz` | `bdc5bae2a21b19d02a2b12f95eced91955be838ee08834e48167a1958fd38077` |
| Exported manual manifest, 78 files | `8b00e6f438641fdad1d006bfbc16a15ec41abe0f03b1843aa91ab367e8c90f88` |
| Receipt JSON including final newline | `0081dfa69b86a8c6e67eda80774ce13cac260f582f8f02288e8a8b26717547c0` |

Each run passed six packaging tests on install and again after reinstall,
three base distribution tests and all nine selected checks for missing UI
dependencies, HTTP forms, storage, docs, uploads and reader filters. It also
verified the shipping quote and clean uninstall. The checker's isolated
environment omits `HUG_TRIAL_WHEEL`, so one additional test for mismatched
bytes at the same version skipped on each run. In separate fresh environments
with the wheel path supplied explicitly, all four base distribution tests
passed on every interpreter with zero skips.

## Repeat offline

Run from a clean archive of the revision above. Set `dist` to the absolute
directory containing the two artifacts and `py` to each installed interpreter
with pip. Use resolved paths for relocatable Python installations. The local
3.13 build needed its own `lib` directory on `LD_LIBRARY_PATH` for SQLite.
Allow loopback for the form tests.

```sh
work=$(mktemp -d)
"$py" -IB tools/check_wheel.py "$dist" --forms --receipt "$work/receipt.json"
wheel="$dist/hug-3.0.0a2-cp311-abi3-linux_x86_64.whl"
"$py" -IBm venv --without-pip "$work/base"
"$py" -IBm pip --isolated --disable-pip-version-check --no-cache-dir \
    --python "$work/base/bin/python" install --no-index --no-deps --only-binary=:all: "$wheel"
HUG_TRIAL_WHEEL="$wheel" "$work/base/bin/python" -IB tests/test_native_distribution.py --base-only -v
sha256sum "$work/receipt.json"
```

This exercise covers base installations on one host. It does not establish
manylinux portability, optional GUI operation or free-threaded Python support.

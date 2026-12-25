# Free-threaded CPython 3.14 trial

**Experimental, Linux x86-64 only.** On 2026-12-25 UTC, a separate native
wheel built from a temporary archive of `74e96ed2` ran with the GIL disabled.
This is local feasibility evidence for HOPE 321. It leaves the ordinary
release build unchanged.

## Wheel compatibility

Both interpreters were CPython 3.14.10. Pip selected different artifacts
as expected from [CPython's 3.14 extension build guidance](https://docs.python.org/3.14/howto/free-threading-extensions.html#building-extensions-for-the-free-threaded-build).

| Wheel for Hug 3.0.0a2 | Standard CPython | Free-threaded CPython |
| --- | --- | --- |
| `cp311-abi3-linux_x86_64` | Accepted in a dry run | Rejected by pip |
| `cp314-cp314t-linux_x86_64` | Rejected in a dry run | Installed offline |

The experimental wheel contained `hug/_native.cpython-314t-x86_64-linux-gnu.so`.
Both its name and its internal WHEEL metadata carried the native tag.
It weighed 4,831,258 bytes and had SHA-256
`4ac828c9d8c5358db0163fcb7028321ce1c9049c80bc74e4eea82774f46854cd`.
This hash identifies one host build. Renaming the ordinary wheel would
leave its compiled extension incompatible.

## What ran

In a clean test environment, [`sys._is_gil_enabled()`](https://docs.python.org/3.14/howto/free-threading-python.html)
returned `False` at startup and after each import of `hug`, `hug._native`,
`hug._worker`, `hug._async`, `hug.store`, `sqlite3` and `asyncio`. The
interpreter used its default GIL mode. No flag forced the result.

- Installed tests ran 302 cases. **285 passed, 17 skipped**, with no errors
  or failures. Skips covered four template tests, five script requirement
  tests, two Pillow examples, five experimental editor tests and one
  optional comparison stack. Coverage included admission limits, provider
  cleanup, concurrent expense approvals, reloads and stream disconnects.
- [Concurrent storage writes](../tests/test_store.py) passed 50 additional
  repetitions. Each repetition used four threads to append 20 records to
  each of memory and SQLite, verifying unique IDs and exact record contents.
  The GIL remained disabled.
- A temporary `hug dev` app received ten batches of eight simultaneous
  GETs. A barrier forced eight distinct callback threads per batch. A
  lock protected a shared set of request IDs. All 80 replies returned the
  matching ID and reported the GIL disabled.
- The same process served 160 async GETs from eight clients. A provider
  set a `ContextVar` from a distinct test header, yielded across awaits
  and reset the token on exit. Each handler saw its own provider value
  and context value and reported the GIL disabled.
- `pip check` and all five installed packaging tests after forced reinstall
  passed. Uninstall removed the executable and importable package.

## Repeat the build and installed tests

Start at the repository root with `PY314T` pointing to the free-threaded
interpreter. The trial used rustc 1.100.0, locked PyO3 0.29.3, pip 26.3
and locally cached build dependencies. The example below installs the
same build tools in an isolated environment and assumes a populated
Cargo cache. Only the temporary archive loses the two stable ABI settings.

```bash
set -euo pipefail
work=$(mktemp -d)
mkdir "$work/source"
git archive 74e96ed2 | tar -x -C "$work/source"
"$PY314T" -m venv "$work/build"
"$PY314T" -m venv "$work/trial"
cd "$work/source"
sed -i 's/"abi3-py311", //' crates/hug-python/Cargo.toml
sed -i '/^\[bdist_wheel\]/,$d' setup.cfg
export PATH="$work/build/bin:$PATH"
export PYO3_PYTHON="$work/build/bin/python"
python -I -m pip install build==1.6.1 setuptools==84.2.1 setuptools-rust==1.14.0 wheel==0.48.0
CARGO_NET_OFFLINE=true python -I -m build --no-isolation --outdir "$work/dist"
unset PYO3_PYTHON
export PATH="$work/trial/bin:$PATH"
python -I -m pip install --no-index --no-deps "$work"/dist/*-cp314-cp314t-linux_x86_64.whl
python -I -m pip check
python -I -B - <<'PY'
import importlib, sys
assert not sys._is_gil_enabled()
for name in ("hug", "hug._native", "hug._worker", "hug._async",
             "hug.store", "sqlite3", "asyncio"):
    importlib.import_module(name)
    assert not sys._is_gil_enabled(), name
PY
python -I -B -m unittest discover -s tests -v
```

The extra HTTP probe was a one-off experiment. This run cannot establish
race freedom or a throughput gain. Optional extensions may change the GIL
state. Before claiming support, add a dedicated wheel validation path,
automate the concurrency probe, repeat with supported extras and test
every proposed platform. The existing release verifier intentionally
requires the ordinary stable ABI.

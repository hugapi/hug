# Verify development reload on Windows

The [previous Windows 3.12 job](https://github.com/hugapi/hug/actions/runs/51830056944/job/160236558618)
at `c6c3e147` passed 11 of 16 reload tests and skipped five. Three skips
concerned application stdin, a save during import and requests during
startup. Two concerned symlinks.

[Revision 3b4bf418](https://github.com/hugapi/hug/commit/3b4bf4187bd2679f7996fff28cc13f5f284a0460)
adds a per-launch local named pipe for readiness, approval and shutdown.
It removes the first three skips and adds two tests. An import can still
run application code before the supervisor notices a second edit. Avoid
import-time writes. The grant governs permission to serve requests.

## Evidence so far

- Both the CLI and the Python extension passed an offline cross-target
  check on Linux with upstream Rust 1.100.0, `PYO3_CROSS=1`,
  `PYO3_CROSS_PYTHON_VERSION=3.12` and
  `cargo check --locked --offline --target x86_64-pc-windows-msvc -p hug-cli -p hug-python`.
  This checked compilation without linking or exercising Windows IO.
- All 18 tests passed on Linux x86-64 with CPython 3.12 and a local
  protocol 17 debug build. Linux uses the existing Unix socket handoff.

- [Windows CPython 3.12 on a616f64d](https://github.com/hugapi/hug/actions/runs/51830813965/job/160238978564)
  passed all 16 applicable reload tests. The two symlink cases skipped.
  The installed run completed 662 tests including 110 skips. This was
  a hosted headless runner. The offline
  install took 1,216.1 ms for the 4,584,667-byte win_amd64 wheel.
  SHA-256 `a23aa1b51c03693c3907df826d032a4c0cb88feb79226c15dd4d02ec7a0f1bb7`.

## Windows runner check

The [wheel job](../.github/workflows/hug3.yml) runs the full suite on
Windows. Check the exact revision and the individual test lines. A green
job can include skips. For an independent repeat, install the same Windows
wheel into a clean CPython 3.12 virtual environment. Run the following
from the checkout root in PowerShell with that environment active.

```powershell
Remove-Item Env:HUG_BIN -ErrorAction SilentlyContinue
python -IB -c "import hug._native as native, sys; print(sys.executable, native.PROTOCOL)"
python -IB -m unittest discover -s tests -p test_reload.py -v
```

Require 16 passes at this revision. Only the two tests that create symlinks
may skip. Repeat from an interactive console and the hosted headless runner.
Check the following outcomes with the [process tests](../tests/test_reload.py).

1. Application stdin reaches EOF. A worker losing its designated port
   during import exits without announcing another URL.
2. A second edit or a recovery marker during import prevents an intermediate
   URL announcement. Failed imports stay unavailable until the next edit.
   A request during that interval cannot result in a deferred write.
3. The slow write completes once before the replacement starts. Its flushed
   and synced ticket log contains exactly `pending 1` and `next 2` in order.
   The stuck handler stops before the fixture writes anything. The second
   save case records only `fresh 3`.
4. Check that the supervisor and any Python venv redirector exit after
   cleanup. Record the runner, wheel digest, commit, test counts and any
   pending Windows-specific behavior alongside the results.

Windows clients may see a transport failure while there is no listener.
The tests do not promise a 503, uninterrupted ownership of the port, or
that a network failure implies rollback. The test log records fixture
writes only. Reconcile uncertain application outcomes before retrying.

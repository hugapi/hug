# Native worker lifecycle review

Reviewed [HOPE 302](https://github.com/hugapi/HOPE/blob/74fd4541ac1914c38a2d1edd415e8ce2ed7aad39/all/HOPE-302--Native-Tooling-and-Python-Execution.md)
and [HOPE 304](https://github.com/hugapi/HOPE/blob/74fd4541ac1914c38a2d1edd415e8ce2ed7aad39/all/HOPE-304--Function-Description.md)
against the development runtime. The main new finding concerns shutdown
before the app reaches its first request.

## Fixed a surviving Unix helper

A trusted test app blocked at import in `subprocess.run`. Ctrl+C reached
the development supervisor, its two-second drain expired, and it killed
and reaped the Python worker. The helper process was still running. It
observed a file created **after** the supervisor returned 0 and continued
working. A Linux test harness adopted and waited for this bounded helper.

[Worker launch](../crates/hug-cli/src/reload/endpoint.rs) already assigns
a fresh Unix process group. [Forced drain](../crates/hug-cli/src/reload.rs)
now checks that the unreaped worker leads that group before signaling it.
It excludes PID 1, falls back to stopping just the child if verification
or group signaling fails, and waits for the child. In the repeated Linux
probe the helper exited by signal 9 without acting after shutdown.
[Two regression cases](../tests/test_worker_exit.py) check immediate port
reuse and worker disappearance before test teardown. They also verify one
lifespan exit on normal stop and release of the helper's file lock when
import blocks before readiness.

This covers the forced deadline in `hug dev`. A hard stop can skip finally
blocks and leave a write outcome uncertain. An application must still
close its own resources, supervise independent sessions and join helpers
before normal exit. The supervisor cannot promise to recover descendants
that changed groups or survived a worker that already exited. The Windows
tree-stop path is unchanged and needs its own hosted evidence.

## Boundary and evidence

- The [Python bootstrap](../python/hug/_worker.py) compares protocols
  before application import, resolves live signatures by callable identity
  and prepares plans per registration. The [generation counters](reload-plans.md)
  measure ordinary repeated page requests. The [page adapter](../python/hug/_pages.py)
  compiles on first use and bounds its caches at 256 entries. Dynamic
  callables and cache eviction preclude an unconditional claim of zero
  reflection on all warm requests.
- [Resource scopes](../python/hug/_lifespan.py) unwind entered hooks in
  reverse order. The [async bridge](../python/hug/_async.py) waits for
  actual task completion on cancellation. Tests cover partial startup,
  provider release, disconnects during stream production and an interrupted
  write. Forced termination does not imply rollback.
- No handwritten unsafe Rust was found in the workspace. The Linux
  production targets passed the compiler lint below. This does not audit
  dependencies, PyO3 macro expansions, CPython or inactive target code.
  The new Unix CLI dependency uses the existing locked rustix version.
  The third-party notices checker passed unchanged.

The original Linux x86_64 CPython 3.12 wheel had SHA-256
`0ab182a7515d3cd89f82361bf5e7c8a6778a4e49602ee8f9ae791fefbbfb78a4`.
The corrected local native CLI paired with that wheel's Python package
and extension passed 47 cases. Repeat on each release candidate in an
isolated environment with the matching checkout.

```sh
cargo clippy --locked --offline --workspace --no-deps -- -F unsafe_code -D warnings
python -IB tools/check_notices.py
for suite in worker_exit lifespan async_interrupts callback_scope reload_plans streams reload
do
    python -IB -m unittest discover -s tests -p "test_${suite}.py" || exit 1
done
```

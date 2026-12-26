# Worker protocol 25 → 26 → 25

The offline upgrade and rollback passed on Linux x86-64 with CPython
3.11.15, 3.12.16, 3.14.10 and 3.15.2. Protocol 26 makes the renderer
choice explicit between CLI and worker as the default UI moves to native.
Both development wheels install as `hug==3.0.0a2`. Keep the wheels in
separate directories and use `hug --protocol` to identify an installation.

| Build | SHA-256 of the Linux wheel |
| --- | --- |
| Protocol 25, f36dd98f trial | `a6eeb20472e2f42f000b462d48edb2412c6e748a2992f3e4637e30b518cf6d18` |
| Protocol 26, desktop32 | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |

The [hosted migration matrix](https://github.com/hugapi/hug/actions/runs/51851276357)
used `fbe5a2c1` and `a9ac8a21` instead. Both directions and rollback
passed on Ubuntu 24.04 with CPython 3.12 and 3.13, Windows with 3.12,
and Intel and Apple silicon Macs with 3.12. The jobs used the locally
built wheels on each platform. They did not install hug studio or Qt.

## Repeat the round trip

With the trusted local wheels above and a Python interpreter with
pip and packaging installed, run from the checkout. Each wildcard should
match one wheel. The [driver](../tools/check_upgrade.py) creates and
removes a fresh virtual environment and project for each invocation.

```sh
python -IB tools/check_upgrade.py --protocol-upgrade \
    target/trial-f36dd98f/dist/hug-*.whl target/desktop32-wheel/hug-*.whl
```

Each interpreter used pip 26.1.2 and packaging 26.4. Installation used
no index, dependency resolution or cache. Wheel records, package and
protocol identities and `pip check` passed at each installation. Forced
reinstallation was necessary because the package version was unchanged.

- Protocol 25 saved a shipping rate of 4.50 to SQLite. The original
  application returned 45.0 for weight 10 before replacement, on 26
  and after rollback.
- The saved 25 CLI refused the 26 worker before importing the project.
  The saved 26 CLI likewise refused the restored 25 worker. Both exits
  were 1 with the CLI, adapter and extension identities and guidance
  on `HUG_PYTHON`.
- Source inspection on 26 reported the single `weight` field without
  creating the module's import marker. After uninstall, the environment
  had its original file inventory and Python could no longer find Hug.

## Mismatches during UI startup

A separate CPython 3.12 check used two disposable installations of the
same wheels with `--no-compile`. For each CLI, point `HUG_PYTHON` at the
other installation. Then switch back to the matching interpreter and
replace just one wheel member at a time with the other build's copy,
restoring the original after each test. Use an application with an
import marker and a single `quote(weight: float)` function. Run both
`hug ui --native quote` and `hug ui --web --no-open quote` for each
configuration.

| CLI | Python adapter and extension pairs, in order | Refusals |
| --- | --- | --- |
| 25 | 26/26, 26/25, 25/26 | 6 of 6 |
| 26 | 25/25, 25/26, 26/25 | 6 of 6 |

The individual members were `hug/_worker.py` and `hug/_native.abi3.so`.
All twelve attempts returned 1 with the expected component identities,
empty stdout and no project import.

A separate [CPython 3.13.18 trial](../benchmarks/native_default.md)
covered the source-archive wheel at `a9ac8a21` and the same protocol 25
baseline.

These checks cover a single Linux host and an unchanged application
schema. They exclude other platforms, a running-process
handoff, matched Studio builds and live native or browser rendering.

## Registered form and manual at 36f9d8ac

On Linux x86-64 with CPython 3.12.16, repeat the round trip above
with `target/trial-36f9d8ac/dist/hug-*.whl` as the second wheel. The
[reproduced build](../packaging/reproducibility.md#protocol-26-with-shared-empty-and-warm-cargo-targets)
has SHA-256 `98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f`.
The SQLite quote remained 45.0, both mismatched pairs refused before
import and uninstall restored the original file inventory.

For the additional check, use another fresh environment and stop each
loopback server before replacing the wheel.

```sh
set -eu
trial=$(mktemp -d)
python -IB -m venv --without-pip "$trial/env"
for stage in before after rollback; do
    wheel=target/trial-f36dd98f/dist
    if [ "$stage" = after ]; then wheel=target/trial-36f9d8ac/dist; fi
    python -IB -m pip --isolated --disable-pip-version-check --no-cache-dir \
        --python "$trial/env/bin/python" install --force-reinstall --no-index --no-deps "$wheel"/*.whl
    "$trial/env/bin/hug" --protocol
    "$trial/env/bin/hug" docs --manual --build "$trial/$stage"
    "$trial/env/bin/python" -IB -m unittest discover -s tests -p test_runtime.py -k test_registered_timer -v
done
diff -qr "$trial/before" "$trial/rollback"
```

The [timer test](../tests/test_runtime.py) passed at 25, 26 and 25.
Two minutes returned 125 via the CLI override and 120 via JSON and the
registered `/timer` form. Adding five seconds returned 125 via both HTTP
interfaces. Each export contained 76 files. The upgraded manual matched
the protocol 26 receipt and rollback restored every original file byte
for byte. The form check used HTTP requests without a browser or Qt.

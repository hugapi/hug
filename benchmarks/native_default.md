# Protocol 26 desktop default on Linux

## Upgrade and rollback

The offline [upgrade check](../tools/check_upgrade.py) passed on CPython
3.13.18 with SQLite 3.54.1 and pip 26.3.1. We used a project-local copy
of the interpreter from a cached manylinux image with host SQLite on
Linux x86-64. Both wheels were frozen `3.0.0a2` builds for
`cp311-abi3-linux_x86_64`. The local protocol 25 baseline was
`f36dd98f`. The [CI workflow](../.github/workflows/protocol-upgrade.yml)
uses a different baseline, `fbe5a2c1`, whose wheel was unavailable locally.

| Source | Protocol | SHA-256 of wheel |
| --- | ---: | --- |
| `f36dd98f` | 25 | `a6eeb20472e2f42f000b462d48edb2412c6e748a2992f3e4637e30b518cf6d18` |
| `a9ac8a21` | 26 | `d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b` |

The driver installed protocol 25 into an empty environment, replaced it
with 26 and restored 25. Both mismatched CLI and worker combinations
refused execution before importing the project. The installed CLI read
the original SQLite rate and returned 45.0 at all three stages.
Protocol 26 inspected the function without importing it. Uninstall
restored the initial file inventory.

```sh
python3.13 -IB tools/check_upgrade.py --protocol-upgrade \
    target/trial-f36dd98f/dist/*.whl target/trial-a9ac8a21/dist/*.whl
```

## Desktop startup

Both `hug ui calculate_shipping` and `hug ui --native calculate_shipping`
opened an offscreen Qt window with usable controls and returned a visible
45.0 for an international 10 kg package. Separate smoke checks passed
on CPython 3.12.16 and 3.13.18 with PySide6 Essentials and shiboken6
6.12.1 from local wheels. Each environment installed the exact protocol
26 wheel above.

A third isolated environment on 3.13.18 installed only the core wheel.
`hug run calculate_shipping 10` returned 12.5. Both desktop invocations
exited 2 with guidance to install `hug[native]` or explicitly use
`hug ui --web FILE.py:FUNCTION`.

### Method

Use [native_startup.py](native_startup.py) at `a9ac8a21`. Its
`project(root, False)` copies [shipping](../examples/shipping/file.py)
unchanged into a temporary package. The package initializer starts
QApplication and installs a timer to find the visible window. Use
`sample(root, env, False)` as written for the explicit command. For
the default command, omit only `"--native",` in the subprocess argument
list. Use the same temporary package and environment from `main` for
each pair. Alternate which command runs first. Set `HUG_PYTHON` to the
installed interpreter, `QT_QPA_PLATFORM=offscreen` and `PATH` to the
empty string. Clear display variables and other Hug, Python and Qt
overrides as in the driver.

### Timing smoke check

On CPython 3.13.18, 20 alternating pairs gave 40 correct, visible
results. Each row uses 20 fresh processes with nearest-rank
percentiles in milliseconds. The same shipping project served all pairs.

| Command | Ready p50 | Ready p95 | Launch to result p50 | Launch to result p95 |
| --- | ---: | ---: | ---: | ---: |
| `hug ui calculate_shipping` | 142.283 | 155.020 | 144.922 | 157.865 |
| `hug ui --native calculate_shipping` | 146.726 | 155.201 | 149.865 | 157.629 |

The two commands shared the same interpreter, Qt 6.12.1, wheel and
CPU mask (5 and 21, SMT siblings on a Ryzen AI Max+ 395). Other host
work continued. One-minute load average rose from 11.53 to 12.53.
These short smoke timings establish that both launches work. Twenty
observations put p95 at the second-slowest sample. A speed difference
or release target would need a larger run on a quiet host.

Readiness runs from just before launching the installed CLI through
the first event-loop check of the visible, enabled input and submit
controls. Launch to result includes filling the form, clicking Submit
and observing the visible result with the button enabled again.
These fresh processes share filesystem caches. The measurements include
the probe and Qt initialization. They do not measure a cold system boot,
screen painting, assistive technology or perceived usability.

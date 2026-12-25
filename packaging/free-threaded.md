# Free-threaded Python release decision

**Keep free-threaded CPython experimental.** At `ebbfefe2` the ordinary
wheel requires `cp311-abi3`. The release checker, portable Linux build and
hosted install jobs all exercise this ABI. They provide no free-threaded
coverage. Keep the existing wheel and verifier unchanged.

## What an installation can use

The following offline trial used Linux x86-64, Hug 3.0.0a2 protocol 13
and pip 26.3. The standard and free-threaded interpreters were both
CPython 3.14.10. The only installed CPython 3.15 was a GIL build.

| Interpreter | Ordinary wheel | Separate native wheel |
| --- | --- | --- |
| CPython 3.14 | Accepted in a dry run | Rejected `cp314-cp314t` |
| CPython 3.14t | Rejected by pip | Installed `cp314-cp314t` |
| CPython 3.15t | Excluded by tag analysis | `cp315-cp315t` is a candidate, untested |

Building from an unmodified source archive also failed on 3.14t.
Setuptools 84.2.1 rejected `py_limited_api = cp311` before compiling.
[CPython's extension guide](https://docs.python.org/3.14/howto/free-threading-extensions.html#building-extensions-for-the-free-threaded-build)
describes the need for separate builds. Changing only the filename leaves
the wrong extension in the archive.

For 3.15t, [PEP 803](https://peps.python.org/pep-0803/) introduces a
separate stable ABI. With packaging 26.4, the simulated `cp315t` tag set
accepted `cp315-abi3.abi3t` and excluded `cp311-abi3`. There is a second
problem for source installations. On the free-threaded interpreter,
setuptools-rust 1.14.0 resolved Hug's current `cp311` setting to
`pyo3/abi3t-py311`. Locked PyO3 0.29.3 only offers `abi3t-py315` as a
versioned free-threaded stable ABI feature. Confirm this build configuration
on a real 3.15t installation before attempting release builds.

## Installed 3.14t trial on 2026-12-25

A disposable archive removed the PyO3 stable ABI feature and the matching
wheel tag setting. The native wheel built through the modified sdist
weighed 5,155,341 bytes with SHA-256
`61bc4c3f3b4301da4c77e9cf26d721d1228b18f430289988f3edeb259e21eda4`.
The filename and WHEEL metadata both said `cp314-cp314t-linux_x86_64`.
Python imported `hug/_native.cpython-314t-x86_64-linux-gnu.so` from the
fresh environment. The sdist parity check and `pip check` passed.

The installed suite passed 445 tests and skipped 56. Building the matching
Rust author fixtures and rerunning the two affected groups passed all 30
additional cases, for **475 of 501 tests exercised**. The remaining 26 skips
covered nine experimental editor cases, six template cases, five script
requirements cases, two Pillow cases, three optional comparison cases and
one Windows-specific path case.

The [worker probe](free_threaded_probe.py) observed the GIL disabled
after imports and inside sync and async callbacks. Eight clients completed
80 synchronized ticket requests, 160 identity checks across awaits, 60
intentional callback interruptions and 20 interleaved GIL checks. All
40 acquired async resources were released. The worker remained available.
Five packaging tests passed on initial install and after a forced reinstall
in a second environment. Uninstall removed the executable and importable
package.

## Repeat offline

Use Bash on Linux x86-64. Set `PY314T` to an absolute interpreter path
and `BUILD` to a prepared free-threaded 3.14 virtual environment with
build 1.6.1, setuptools 84.2.1, setuptools-rust 1.14.0, packaging 26.4 and
wheel 0.48.0. The trial used rustc 1.100.0 and a populated Cargo cache.
The worker tests need loopback sockets. Start at the checkout root.

```bash
set -euo pipefail
work=$(mktemp -d)
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$work/target" PIP_NO_INDEX=1
unset HUG_BIN HUG_PYTHON
mkdir "$work/source"
git archive ebbfefe2 | tar -x -C "$work/source"
"$PY314T" -m venv "$work/trial"
cd "$work/source"
export PATH="$BUILD/bin:$PATH" PYO3_PYTHON="$BUILD/bin/python"
python -IB -c 'import sysconfig; assert sysconfig.get_config_var("Py_GIL_DISABLED")'
sed -i 's/"abi3-py311", //' crates/hug-python/Cargo.toml
sed -i '/^\[bdist_wheel\]/,$d' setup.cfg
python -IB -m build --no-isolation --outdir "$work/dist"
python -IB tools/check_wheel.py "$work"/dist/*.tar.gz
unset PYO3_PYTHON
export PATH="$work/trial/bin:$PATH"
python -IB -m pip install --no-deps "$work"/dist/*-cp314-cp314t-linux_x86_64.whl
python -IB -m pip check
python -IB packaging/free_threaded_probe.py
python -IB -m unittest discover -s tests -v
```

For the second pass, run `cargo build --locked -p hug-author --examples`
from that same temporary source folder. Set `fixtures="$CARGO_TARGET_DIR/debug/examples"`
and use the ten fixture exports in the [installed suite instructions](README.md#run-the-installed-suite-outside-the-checkout).

```bash
python -IB -m unittest discover -s tests -p 'test_generated_*.py' -v
python -IB -m unittest discover -s tests -p test_page_management.py -v
```

Before proposing support, verify a real 3.15t interpreter and a separate
native wheel for each selected interpreter and platform. Gate the tags,
extension suffix, binary architecture, import-time GIL state and optional
dependencies. Exercise the same installer and upgrade checks as ordinary
builds. Consider a dual-tag 3.15+ stable ABI only after both interpreter
variants load the same artifact and pass those checks. These probes cannot
establish race freedom or performance gains. See the
[previous trials](freethreaded.md) for earlier protocols.

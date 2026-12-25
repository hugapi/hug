# Rehearse installation and removal

Use a clean checkout and a disposable CPython 3.12 build environment. The
editor wheel contains an isolated Python launcher and the native editor
with embedded browser assets. Hug is a separate wheel. Build from the
entire checkout so Cargo can find the shared framework crates. A standalone
editor source distribution still needs those sources staged.

With a stable Rust toolchain installed, run from the checkout root.

```sh
python -m pip install --only-binary=:all: setuptools==84.2.1 setuptools-rust==1.14.0 wheel==0.48.0 packaging==26.4
python -IB designer/tools/check_install.py --build designer/wheelhouse
```

The build uses the locked Cargo dependencies and may need network access
to obtain crates. Both native build hooks remap local source, Cargo and
target paths, including when building the editor wheel separately from a
full checkout. Choose a fresh output directory. Omit `--build` to check
an existing pair. The checker expects exactly one current Hug wheel and
one current editor wheel for this interpreter. Use artifacts built from trusted source. A matching RECORD
can detect accidental corruption but cannot authenticate the builder.

The checker verifies the wheel contents and metadata, including the two
launcher files, a native script and the MIT license. It checks the Mac
architecture tag against the staged binary. It installs into two fresh
virtual environments from local files with pip's indexes disabled. It
saves a shipping design, reinstalls the editor, opens the same design and
runs [form](../docs/runtime.md) and [page](../docs/layout.md) checks first.
It then runs each remaining backend suite in its own process. Each one has
a separate Hug-only Python available for checking the saved application.

Name a new backend suite `test_*_runtime.py` in [tests](../tests). The
checker picks it up automatically. The browser-only
`test_signature_runtime.py` is explicitly excluded and runs with
`test_editor.py` in Chromium. Use the complete checkout for tests.
The suggestions suite reads the [tool library fixture](../research/acceptance/library.py).
The clean test environments contain neither test code nor Playwright.

After removing GuiBuilder, the checker confirms that the launcher module
and executable are gone, the project bytes are unchanged and Hug still
reads the button.

## Compare two editor versions

When an older compatible editor wheel is available, supply it separately.

```sh
python -IB designer/tools/check_install.py designer/wheelhouse --previous "$OLDER_EDITOR_WHEEL"
```

This requires an earlier editor version that works with the same Hug wheel
and supports the shipping review and save operations. It checks the older
wheel's RECORD before installation and runs `pip check` after each install.
Without `--previous` the check is a same-version reinstall. A passing
reinstall supplies no evidence about upgrades between releases.

## Continuous integration

The [workflow](../../.github/workflows/guibuilder.yml) has read-only
repository permissions and no publication step. It tests CPython 3.12 on
Linux, macOS and Windows. It checks [suite discovery and build
flags](../tests/test_installer.py) on all three. Linux also checks
formatting, lint, Chromium, axe, [editing](../benchmarks/browser.md),
[startup](../benchmarks/startup.md) and [session](../benchmarks/session.md)
smoke checks. A green run on one architecture
does not certify other architectures, Python versions or portable Linux
compatibility. Retain the commit, platform and logged wheel hashes
alongside each result.

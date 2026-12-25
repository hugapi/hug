# Replace hug and hug designer together

These private builds share version numbers across incompatible protocols.
Stop both processes, preserve your project and retain both matched wheels
before replacing them. Check `HUG_PYTHON` and use the intended environment.
For these builds, force replacement of both packages from trusted files.

```sh
python -I -m pip install --no-index --only-binary=:all: --force-reinstall \
    "$HUG_WHEEL" "$DESIGNER_WHEEL"
python -I -m pip check
hug --protocol
```

The guarded pair below prints `3.0.0-alpha.2+protocol.16`. The older
launcher lacks this command. To fall back, repeat installation with both
earlier wheels. Keep newer project features with their matching pair.
For example, the earlier editor opens a filtered table read-only. Restore
the newer pair to resume editing it. Replacing wheels does not convert
Python, TOML or data files.

## Repeat the installed check

Use the [build environment](README.md), a trusted checkout, cached Rust
dependencies and a private output directory. From the repository root,
build three pairs in separate directories. The test uses the current
checkout's helpers and fixtures. Omit `--compare` and the middle build
to test only the earlier and guarded pairs.

```sh
(
    set -eu
    work=$(mktemp -d)
    echo "Private output in $work"
    export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=2
    for rev in 51b57cf6 974fe203 6121c27b
    do
        src="$work/$rev/source"
        mkdir -p "$src" "$work/$rev/wheels"
        git archive "$rev" | tar -xf - -C "$src"
        python -Im pip wheel --no-index --no-deps --no-cache-dir \
            --no-build-isolation --wheel-dir "$work/$rev/wheels" "$src" "$src/designer"
    done
    python -IB designer/tools/paired_upgrade.py \
        "$work/51b57cf6/wheels" "$work/6121c27b/wheels" \
        --compare "$work/974fe203/wheels" \
        --python python3.11 --python python3.12 --python python3.13 \
        --python python3.14 --python python3.15
)
```

Choose available interpreters with `--python`, or omit it to use the
driver's interpreter. The [check](paired_upgrade.py) verifies RECORD
checksums before installation, compares both installed commands against
their wheels and uses only disposable environments and project copies.
It reads static projections over loopback. For execution it explicitly
tests the shipping fixture and a separate mismatch probe with markers
for importing and calling the module.

## Linux x86-64 results on 25 December 2026

Both comparisons ran on CPython 3.11.15, 3.12.16, 3.13.18, 3.14.10 and
3.15.2. The driver used CPython 3.12.16 with pip 26.1.2. Each comparison
started at protocol 14, upgraded both packages to 16, fell back to 14,
restored 16 and removed the editor. All pairs used hug `3.0.0a2` and
hug designer `0.1.0a1`. Each SHA-256 identifies one local development
wheel. A rebuild can differ.

| Stage | hug SHA-256 | hug designer SHA-256 |
| --- | --- | --- |
| Earlier `51b57cf6` | `0c32d7d4982c48dc5191ff81763791e644a53921659c2183a4f7c8a428f00d7c` | `6882e24ab8c4721ffa008b076bc9ea3a1dcc53411b25053944b9359e3db5f419` |
| Before launch check `974fe203` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` | `f09fb5460a18f045b79bef2ff007c548b0fc6a9297562321c3b953932ce99754` |
| Guarded `6121c27b` | `d828daefcdd76eeecc449010d6df757f40aed70bb32a2ac319c9e0bfd5fddd24` | `b668976b35246103a7b51dafd174bc7ef392d099d02f407690425ba3f7397f0e` |

- **Before the launch check**, all four incompatible combinations opened
  an editor on each interpreter. This covered pointing `HUG_PYTHON` at
  the opposite installation in either direction and swapping just one
  package in either direction. Both partial installations passed `pip check`.
- **With the launch check**, all 20 incompatible launches failed before
  printing a session link and explained how to reinstall. The newer CLI
  detected the older adapter or the missing editor handshake. The newer
  editor detected the missing protocol tag. In both comparisons the
  separate `hug run` check rejected crossed workers before project import.
- **With matched pairs**, the title changed to **hug designer** and the
  project API stayed at version 1. Form and board edits reopened byte
  for byte, repeated saves with stale revisions failed, and fallback
  preserved the new table filter while refusing edits to that page.
  Recovery restored editing. After removal, hug still read the saved
  button and returned `45.0` for the international shipping example.

Two extra checks on CPython 3.12.16 found that `pip install --upgrade`
alone kept both earlier commands byte for byte and that changing a
launcher file without updating RECORD stopped the check before installation.
These are development replacements on one Linux host. Release-version
migrations, other platforms, optional history and application data
migrations require separate evidence.

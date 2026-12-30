# Check an upgrade between local Hug 3 wheels

Use two trusted platform wheels for different Hug 3 releases. Stage them
before going offline. The checker executes both artifacts. A valid wheel
RECORD checks file integrity and cannot establish who built the wheel.

Run from the checkout root with a compatible CPython, SQLite, `packaging`
and pip supporting `--python` in the driver environment. The target
environment starts empty. Replace the example paths with the matching
wheel files, older first.

```sh
python -IB tools/check_upgrade.py \
  previous/hug-3.0.0a1-cp311-abi3-linux_x86_64.whl \
  candidate/hug-3.0.0a2-cp311-abi3-linux_x86_64.whl
```

The checker rejects a reinstall or downgrade. It verifies both wheel
records and uses a temporary project and virtual environment with spaces
in their paths. Child commands see only the environment's scripts on
PATH. Pip uses local wheels, disables indexes, dependency resolution,
caches and version checks, and performs an ordinary in-place upgrade.

At each installation, including rollback, the driver runs
`tools/check_wheel.py --installed WHEEL` with the target interpreter.
This [compares the installed files](README.md) even when two development
builds have the same package version.

1. Check the installed version and protocol across the adapter and native
   extension, run `pip check` and compare the CLI version with the package.
   Save a copy of the working CLI outside the environment. Use that copy
   to persist a rate of 4.50 in a local SQLite database.
2. Upgrade and repeat the identity checks. Point the retained CLI at the
   upgraded interpreter. It must report both versions and a remedy, exit
   unsuccessfully and leave the project's import marker untouched.
3. Use the upgraded CLI to inspect the shipping function without importing
   it. Run the function with weight 10 and require 45.0 from the existing
   database. This invocation must create the import marker.
4. Uninstall Hug. Check that Python cannot locate the package and that the
   environment's file and symlink inventory matches its initial state.

Preserve the two printed wheel digests, host platform, Python and pip
versions with the result. Repeat for each supported platform and Python
version. This complements the [single-wheel checks](README.md) and covers
the installed pair only. No distribution is uploaded.

## Local verification

These Linux x86-64 host wheels passed the full sequence on five interpreters.
Both builds used protocol 6. The retained executable therefore exercised
the release version check even though the protocol matched.

| CPython | pip | Driver packaging |
| --- | --- | --- |
| 3.11.15 | 26.2.1 | 26.4 |
| 3.12.16 | 26.3.1 | 26.4 |
| 3.13.18 | 26.3 | 26.4 |
| 3.14.10 | 26.3 | 26.4 |
| 3.15.2 | 26.1.2 | 26.2 |

The 3.11, 3.13 and 3.14 drivers loaded the pure Python `packaging` module from
the local build environment. All target environments started empty.

| Wheel | SHA-256 |
| --- | --- |
| `hug-3.0.0a1-cp311-abi3-linux_x86_64.whl` | `226d2f41fd36b22afa8021a607ac09e7e4e6ae417781481e167f6aca04af65a1` |
| `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` | `883232c6f27ab4ed38ce308ef72d585936bb57169cc698a1f0ab90e96ec3a82c` |

### Protocol change on Linux x86-64

Repeated with the same alpha 1 wheel (protocol 6) and a fresh alpha 2
build from 49ab5cbc (protocol 8, SHA-256
`a400bb748a890ede58734120c7732d1789a5807ee2f1acd18ceef2d80a8052d3`).
The five CPython patch versions above passed stale CLI rejection, static
inspection, persisted SQLite quote and uninstall checks. These are local
host wheels. Repeat on the actual release artifacts.

After adding the private worker, repeated the same five upgrades from
protocol 6 to 11 with local alpha 2 wheel SHA-256
`2f6a470898ef9685f542d15de2ec280bc350ae99dcd93925e8d4e97d2431a4c7`.
All five rejected the stale launcher, inspected the function, read the
stored quote of 45.0 and uninstalled cleanly.

## Rebuild a pair across platforms

The [upgrade workflow](../.github/workflows/portable-upgrade.yml) runs
when its own file changes on `codex/hug-3` or by manual dispatch where
available. It checks out the candidate and
[alpha 1](https://github.com/hugapi/hug/commit/ab11130492b02ae6a91fd92b38dfab3dcdbc343a)
in separate directories. It builds both wheels through their source
archives with read-only repository permissions. Results stay in the logs.
The jobs neither upload artifacts nor publish packages.

- **Linux x86-64** builds both wheels in the pinned PyPA image. A separate
  container with networking disabled exercises the candidate and the
  upgrade on each standard CPython from 3.11 through 3.15.
  A second Linux job substitutes the [protocol 22 checkout](https://github.com/hugapi/hug/commit/50bbe65e5f4890df7b7853c3ade0d2fb9547ee54)
  from 3.0.0a2. It checks both crossed worker selections and rollback
  with 3.0.0a3. To repeat locally, append `--release-rollback` after the
  previous wheel path. Reserve `--protocol-upgrade` for a newer protocol
  within one release.
- **Apple silicon, Intel macOS and Windows** build and check native wheels on CPython 3.12.
  The historical macOS checkout receives the candidate's `setup.py`
  and `tools/check_wheel.py` before building. This applies the same
  [Mach-O checks](README.md#macos-architecture-checks) to both releases.
  The rebuilt baseline retains its original application, CLI and protocol.
  Windows builds the pinned checkout directly.

For a local portable check, run from the candidate root with a trusted
older manylinux wheel. Choose a destination that does not exist. The
script copies the driver's pure Python `packaging` module and the old
wheel only into the offline verification stage. It saves the new wheel
and source archive after all five interpreters pass.

```sh
python -m pip install packaging==26.4
bash packaging/portable.sh ./verified ../previous/dist/hug-3.0.0a1-cp311-abi3-manylinux_2_28_x86_64.whl
```

Set `CONTAINER_ENGINE=podman` for rootless Podman. For an already built
pair use the command at the top of this page on every target system.
Match hashes to the planned distribution. A rebuild from the same source
can produce a different artifact.

### Offline manylinux evidence

On 2026-12-25 UTC, a local rootless Podman run used two clean source
archives, Rust 1.100.0, pip 26.3.1 and packaging 26.4. Both wheels carried
`cp311-abi3-manylinux_2_28_x86_64`. Fresh installation, forced reinstall
and removal passed for the candidate. Upgrades from protocol 6 to 11
passed on CPython 3.11.18, 3.12.16, 3.13.18, 3.14.11 and 3.15.3 with
networking disabled. The previous CLI stopped before importing the
application, the new one returned 45.0 using the persisted rate, and
removal restored the original file inventory.

| Version | Source | Wheel SHA-256 |
| --- | --- | --- |
| 3.0.0a1 | `ab111304` | `c5a4e2c74d56ff775341e50f7f681166388789a6ad72b8aba7e8d6a3a3f8a192` |
| 3.0.0a2 | `19b927b3` | `b067681fc562ce8129557dc5970666bd3c21b7683765ea0882214adbf7771728` |

The extended `portable.sh` driver repeated all five upgrades with the
same baseline and a second candidate build using the new verification
tools. The candidate archive SHA-256 changed to
`097da1a679a68537faf6d19a3ea2c019c1ab1e682e7ba45e6f70aed1a97c3cce`.
All 31 file names and uncompressed file hashes were unchanged. Both
runs cover Linux only. Track hosted macOS and Windows upgrade results
independently for each candidate.

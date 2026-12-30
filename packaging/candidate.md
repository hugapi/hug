# Verify one candidate across upgrade and Studio

Use [check_candidate.py](../tools/check_candidate.py) from a trusted checkout
on each target OS, architecture and Python. It combines the existing
[installed wheel receipt](README.md), [upgrade and rollback](../.github/workflows/protocol-upgrade.yml)
and [paired previews](../tools/verify_pair.py) using one exact core wheel.
It does not publish anything. Only run it with trusted inputs. It installs
native code, starts loopback services and exercises Flutter on an isolated Linux display.

## Inputs

Use CPython 3.11 or later with pip supporting `--python` and `packaging`.
Supply the platform's core wheel and matching source archive in one directory,
an older wheel in a separate directory,
and compatible local wheels for Flutter Studio and hug-flutter.
Use a host with the Flutter Linux runtime libraries. The command needs no
compiler or package index.

For the local 3.0.0a3 candidate, pass `--release-upgrade` with the verified
3.0.0a2 protocol 28 wheel. Check the report's `upgrade_mode` is `release`.
The older launcher field `protocol_upgrade_and_rollback` records that
crossed CLI checks and rollback passed. This pair has the same protocol
number and different release tags. Omitting the flag instead requires a
same-release pair with an increasing protocol number.

For historical protocol 27, use the previous protocol 26 core built at
`70157f9e8bf908bcd3c269dd57e47e44a82a3684` and a protocol 27 editor.
The [upgrade workflow](../.github/workflows/protocol-upgrade.yml) checks the
core pair independently of Studio. Verify the editor separately with
the command below before preparing an [owner kit](owner-guide.md).

At build time, from the source revision that produced the core, retain
the distribution directory and its original receipt together. If the
receipt already exists, reuse it.

```sh
python -IB tools/check_wheel.py dist --receipt wheel.json
```

From a checkout containing this candidate driver, replace each example
wheel path below with its actual filename. These arguments work without
shell wildcard expansion. Choose a new output path for every trial.

```text
python -IB tools/check_candidate.py dist --receipt wheel.json --previous old/core.whl --studio editor/studio.whl --flutter renderer/hug_flutter.whl --output candidate.json
```

When build records identify a source revision, add `--core-commit`,
`--previous-commit` or `--studio-commit` with the full 40-character lowercase
Git SHA. The driver records these as caller declarations. It never infers
them from HEAD, a wheel filename or a protocol.

## Compare platforms

The [platform workflow](../.github/workflows/hug3.yml) retains each successful
job's verified JSON receipt for 14 days. Its final job compares all six
receipts for one revision. To repeat this from that checkout, download the
receipt artifacts into separate directories under `receipts`, keeping each
artifact name as its directory name. Then run

```sh
GITHUB_SHA=$(git rev-parse HEAD) python -IB tools/check_matrix.py receipts
```

The check requires the expected release, ABI and platform per job,
a consistent protocol and a matching exported manual. It permits
source archive compression and binary differences. The files record
test results and cannot authenticate the source of a separate binary.
No wheels or source archives are uploaded by this step.

Append `--platform-receipt windows.json --platform-receipt macos.json`
to the candidate command to compare the original `check_wheel.py --receipt`
records from other builds. Use the final wheels and the same core revision.
Before running the upgrade or editor, the driver checks the package release,
protocol and exported manual file count and digest. Different wheel hashes,
platform tags and source compression are expected. See the
[Windows line-ending example](../research/platform-evidence.md).

The report records the supplied wheel names and hashes in
`compared_platform_wheels`. These are claims from the supplied receipts.
The comparison cannot prove that a remote binary matches a receipt, that
the source revision was the same, or that every intended platform was
included. Verify each binary on its own host and retain the original receipts.
Omitting this option checks only the local candidate.

## What a pass means

1. The candidate wheel and source archive matched the original receipt.
   The earlier source check belongs to that receipt's build checkout.
2. The upgrade checker installed the previous wheel, candidate and previous
   wheel again. It compared installed bytes, tested stale CLI refusal before
   application import in both directions, read the saved SQLite quote and
   verified removal.
3. The candidate's native CLI exported its embedded manual from a fresh
   directory. File count and content digest matched the receipt.
4. The pair checker installed the exact core, editor and Flutter app wheels in a
   separate clean environment. Both web and isolated desktop previews
   opened without importing or changing the shipping project.
5. All input artifact hashes were checked again. The driver wrote a new
   JSON report with filenames, hashes, platform, Python and outcomes.
   Keep the file with the job logs. Console output can include unrelated
   process cleanup messages on Windows.

A failed check exits nonzero. Never reuse a prior report for different
bytes, even at the same version and protocol. Run again on the final
repaired wheels. This check leaves [trusted application edits](../research/authoring/roundtrip.md),
physical desktop checks and the installed regression suite separate.

## Local rehearsal

Linux x86-64, CPython 3.12.16, pip 26.1.2 and packaging 26.4 passed the
25 → 26 → 25 round trip with both previews. The 76-file manual matched.
The table records local development artifacts. Windows and both Mac
architectures need their own run of this combined command.

| Input | SHA-256 |
| --- | --- |
| Previous core at `f36dd98f` | `a6eeb20472e2f42f000b462d48edb2412c6e748a2992f3e4637e30b518cf6d18` |
| Candidate at `af06f3cd` | `5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727` |
| Source archive | `6250564d55734c381e3705df228b512705662c2c640f91955f4f700943326ea4` |
| Manual manifest | `28cce5db73dae83ea54b4c85983dc44ef6a3f75cbf59b90c1e95cecfc0666bcd` |
| Studio at `8e462314` | `96f1199d16aff0ced6a5488fb1efbcf13e38ac34bd5cb98b8f8224ab31c8d1ea` |
| PySide6 Essentials 6.12.1 | `a00502f8690532b30eb5a40fc2b9268cb43448c668030812f29b542c09f5cec2` |
| shiboken6 6.12.1 | `d03e14ac31e1c14929ac3962120000165a14d87ffef518c6b06457786c1b6f03` |

Two runs in separate temporary environments produced byte-identical
result files with all three source revisions supplied. The JSON SHA-256
was `e4ce59add48d451efabf2fee9651981522df311b0e3e036042102bcd0024faee`.

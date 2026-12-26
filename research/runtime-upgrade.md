# Upgrade and roll back the Python worker protocol

Can a developer keep a working app after replacing Hug with a newer build
of the **same package version**? The CLI and worker must still agree.
A clean install of each wheel alone cannot establish this.

## Repeat on a trusted local pair

Use two separate directories because the wheel filenames can be identical.
The [driver](../tools/check_upgrade.py) executes both wheels. Check their
provenance and hashes beforehand. Wheel RECORD verification checks integrity
only. Use a compatible CPython with SQLite, `packaging` and pip supporting
`--python` in the driver environment. Keep the application environment
untouched. The driver creates and removes its own temporary environment.

```sh
python -IB tools/check_upgrade.py --protocol-upgrade old/*.whl current/*.whl
```

The driver checks the distribution metadata, worker, native extension and
CLI on each installation. It passes `HUG_PYTHON` explicitly and removes
`VIRTUAL_ENV` in this mode. Installation uses local wheels only, with no
index, dependencies or pip cache. The candidate must have the same package
version and a strictly higher protocol. A same-version upgrade needs
`--force-reinstall`. A plain pip upgrade could leave the old build in place.

| Phase | Expected result |
| --- | --- |
| Matched old CLI and worker | Persist a rate of 4.50 in SQLite and quote 45.0 for weight 10. |
| Retained old CLI with upgraded worker | Exit 1 before importing the app. Identify both protocols, report the extension identity and suggest setting `HUG_PYTHON`. No standard output. |
| Matched candidate | Inspect the weight input without importing the app. Then run it and read 45.0 from the existing database. |
| Retained candidate CLI after rollback | Refuse before import with both protocol identities reversed. |
| Matched restored pair | Read the original rate and quote 45.0 again. Uninstall Hug and verify the initial file inventory and absence of the package. |

A module-level marker distinguishes an import from a refusal. A matched
invocation must create the marker, which is cleared before the next check.
This is a process-by-process replacement trial. It does not cover upgrades
under active traffic, data migrations or compatibility with an old editor.

For the [regression suite](../tests/test_upgrade.py), select exact files.
Omitting both paths skips the live pair. A partial selection fails.
The suite also rejects a backwards protocol
pair and a same-version pair in ordinary release mode.

```sh
export HUG_UPGRADE_PREVIOUS_WHEEL=old/hug-3.0.0a2-cp311-abi3-linux_x86_64.whl
export HUG_UPGRADE_CANDIDATE_WHEEL=current/hug-3.0.0a2-cp311-abi3-linux_x86_64.whl
python -IB -m unittest discover -s tests -p test_upgrade.py
```

## Linux x86-64 evidence, 2026-12-25

Both development wheels were named `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl`.
These are local host builds. No manylinux or hosted platform claim follows.

| Protocol | SHA-256 |
| --- | --- |
| 22 | `bbf7498b7e2c278f84fbc4df10295dcc244d81bc37fc65054a8163306805271e` |
| 23, candidate at `743e187a` | `fe99cfc399d7d43125b95342225efb72db719a6241230422c67752920960a55d` |

The candidate metadata declares `hug-studio==0.1.0a1` only for the
`studio` extra. No Studio files were bundled. All four declared dependencies
were conditional on extras. The core-only install and `pip check` ran
without those extras. This trial does not launch Studio.

| CPython | Driver pip | 22 → 23 → 22 |
| --- | --- | --- |
| 3.11.15 | 26.2.1 | Passed |
| 3.12.16 | 26.1.2 | Passed |
| 3.14.10 | 26.3 | Passed |
| 3.15.2 | 26.1.2 | Passed |

The drivers used a local copy of `packaging` 26.4 alongside both check
scripts as in the [portable driver](../packaging/portable.sh). CPython
3.13 was unavailable. The first 3.11 attempt through a launcher symlink
could not find the standard library in its copied virtual environment.
Running the underlying interpreter directly fixed that setup failure.
The three regression tests including the real pair passed on 3.12.

## Hosted protocol checks

The [protocol upgrade workflow](../.github/workflows/protocol-upgrade.yml)
runs on a push to `codex/hug-3` changing that workflow, or manual dispatch
where available. It builds
[the protocol 25 baseline](https://github.com/hugapi/hug/commit/fbe5a2c1d5c71d2324b181d34f3d4422fab54cee)
and the selected protocol 26 candidate in separate directories. Both
builds use their own source archives, native wheel checks, installed
packaging tests and bundled manual. The candidate driver tests that
exact pair without installing extras. A separate installation then tests
native corrections and fixtures with the same candidate wheel and Qt.
After rollback and native checks, both distributions
must still match the hashes from the clean installs. The [combined
rehearsal](../packaging/candidate.md) includes hug studio separately.

| Host | CPython |
| --- | --- |
| Ubuntu 24.04 x86-64 | 3.12 and 3.13 |
| Windows x86-64 | 3.12 |
| macOS Arm and Intel | 3.12 on each |

The Mac jobs check the interpreter architecture. These are host wheels,
including on Linux. The build can download dependencies. The upgrade
steps install local files with index access disabled. Jobs record the
checked-out revisions, platform, Python, pip and Rust versions, wheel
hashes, protocols, refusal and rollback results in their logs. They do
not upload distributions or publish to an index.

Keep the baseline pinned until deliberately changing the compatibility
question. A new package version needs the release workflow below. For a
new same-version pair, choose a trusted older commit with a lower protocol
and `hug --protocol` support, then recheck its packaging inputs and tests.

### Local rehearsal of the new workflow

The workflow parsed locally with five matrix entries. The Bash steps passed
syntax checks for each entry. On Linux x86-64, CPython 3.12.16 and Rust
1.100.1, the two builds from source archives passed the wheel checks
and the full upgrade and rollback sequence. The inputs were exports of
`50bbe65e` and `743e187a` with the candidate upgrade driver and tests
added separately. These are fresh builds of the host wheels.

| Revision | Rebuilt wheel SHA-256 |
| --- | --- |
| `50bbe65e` | `95290f9d57008f418881f3e1514fb4dc567d3490639daa83fab4500630840630` |
| `743e187a` | `453170c3d6ae0a644bb47947ebee231b7262f7189bd9f2040417cf52b1d8886d` |

The hosted jobs pin Rust 1.100.0. This local trial did not exercise
GitHub Actions, Windows, macOS or Python 3.13.

## Release and hosted evidence still needed

The [release upgrade trial](../packaging/upgrade.md) exercises an ordinary
version increase. [Revision 74e96ed2](https://github.com/hugapi/hug/commit/74e96ed2a05a2958060b3ec321263810dbfc3640)
recorded alpha 1 to alpha 2 on Linux. The project status records
[Windows and Linux upgrades](https://github.com/hugapi/hug/actions/runs/51759547855)
at `5935a8c7` and [single-candidate jobs](https://github.com/hugapi/hug/actions/runs/51835752801)
at `33103e71` across Linux, Windows and both macOS architectures. None
tests the exact pair above. This review used the repository's existing
records. It did not independently inspect the hosted logs.

1. Collect each protocol job URL and result at the candidate revision.
   A skipped, expired or queued architecture still needs a completed job.
2. Run [portable-upgrade.yml](../.github/workflows/portable-upgrade.yml)
   against the candidate and its pinned historical checkout. It runs on
   changes to that workflow or manual dispatch where available. A push
   changing only the checker will not trigger it. Track Intel macOS
   separately for that workflow. Keep optional Studio installation and
   paired launcher checks separate.
3. Preserve the job evidence and record any baseline patches. A fresh
   build may change the bytes. Before release rerun the relevant checks
   on the actual files selected for distribution. For portable Linux
   protocol checks, stage both manylinux wheels read-only in a verification
   container with networking disabled and repeat with CPython 3.11–3.15.

## Hosted protocol evidence for 121702ab

These four jobs rebuilt the protocol 22 baseline at `50bbe65e` and
protocol 23 candidate at `121702ab`. Each verified both crossed worker
selections and a rollback to the original digest. These are native host
wheels, separate from both portable Linux wheels and the fresh install jobs.

| Job | Protocol 22 SHA-256 | Protocol 23 SHA-256 |
| --- | --- | --- |
| [Linux 3.12](https://github.com/hugapi/hug/actions/runs/51838520064/job/160263614249) | `e04634e3e7843904d0ec9d528f88e184fa4976f62a02df06d37eb686b0844db9` | `25d284a84d1cef02b6a57b93ecd700439eb591d3b74e512687a6af7503afa6aa` |
| [Linux 3.13](https://github.com/hugapi/hug/actions/runs/51838520064/job/160263614045) | `b45713fe1eb747653011d301aa3e24d31b5c48f45cdec29cb82fa75c0ee6d69b` | `641763f9cc8186d67453f8c7022590a1db363ba2739f05966f731a366c6930a7` |
| [Windows 3.12](https://github.com/hugapi/hug/actions/runs/51838520064/job/160263614474) | `73228f94722c2ae5a8afc36f1f89497af829a96256a4fab6d03c281b33275941` | `de0072e217203b8fcf4fdd2e9a6f89e25173eeaa19ac0cb9c5c3e5f103ed9677` |
| [Intel macOS 3.12](https://github.com/hugapi/hug/actions/runs/51838520064/job/160263614494) | `04cd35c03ed822a64e067cf725dadf7cc9228651048fd2093ed6934cd272cf8f` | `e38b313e9c0bcf5634e1c52410fa075313393d1701800e012576c90137de20d4` |

The [Apple silicon job](https://github.com/hugapi/hug/actions/runs/51838520064/job/160263614602)
was still queued at the time of this review.

# Upgrade rehearsal with the original alpha verifier

The [portable upgrade job](../.github/workflows/portable-upgrade.yml) builds
[alpha 1](https://github.com/hugapi/hug/commit/ab11130492b02ae6a91fd92b38dfab3dcdbc343a)
as the baseline for a release upgrade. On macOS the candidate's build
hook checks the architectures of the executable and extension before
choosing a wheel tag. Alpha 1 needs that hook under universal Python.

The previous workflow also replaced alpha 1's verifier. That meant we
lost its original installation checks. An initial concern that the
candidate verifier would reject the old archive for lacking
`packaging/owner-guide.md` did **not** reproduce. The source list uses
globs relative to the checkout. Files absent from that checkout do not
enter the list.

The macOS step now gives the build helper a separate name,
`tools/build_wheel.py`, and includes it in the historical source
archive. The job checks that tracked Rust, Python, tests and the original
verifier are unchanged. It runs both verifiers on the baseline distribution.
The first exercises the original release contract. The second checks the
archive, native architecture, wheel tags, RECORD and installed bytes
against the historical checkout. The candidate still has its own checks.
The Linux and Windows paths are unchanged.

## Local evidence

On Linux x86-64 with CPython 3.12.16 and Rust 1.100.0, an isolated
`git archive` of alpha 1 received the workflow's macOS build inputs.
The source archive contained both helper files byte for byte. Building
the wheel through that archive offline, running both verifiers and
upgrading to the [local protocol 28 wheel](platform-6258079f.md) passed.
The old launcher refused the new worker before project import. Static
inspection, a persisted SQLite quote of 45.0 and clean removal passed.

| Artifact | SHA-256 |
| --- | --- |
| Historical source with the separate build helper | `31f9d889b5f3758e44b6d941aa91efc31e7c79f87d31db169fd087080db683b9` |
| Alpha 1 protocol 6 host wheel | `a444e787765b9df1cf03b612265d15ac4dd27c117756f77dfe6ed4b16da4c65a` |
| Alpha 2 protocol 28 host wheel at `6258079f` | `cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1` |

To repeat after preparing the sibling `previous` and `candidate`
directories and historical helper as in the workflow, use a build
environment with the pinned dependencies and an existing candidate
distribution.

```bash
(cd previous && python -I -m build --no-isolation)
(cd previous && python -IB tools/check_wheel.py dist)
(cd previous && python -IB tools/build_wheel.py dist)
python -IB candidate/tools/check_upgrade.py previous/dist/*.whl candidate/dist/*.whl
python -IB -m unittest discover -s candidate/tests -p test_wheel_hygiene.py
```

All 11 [wheel hygiene tests](../tests/test_wheel_hygiene.py) passed,
including simulated `lipo` output for arm64, x86-64, matching universal
binaries, false universal tags and mismatched slices. This local build
exercised ELF binaries. Both macOS architectures still need their
hosted runs. No workflow was dispatched.

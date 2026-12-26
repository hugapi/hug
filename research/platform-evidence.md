# Hosted protocol 28 evidence

[Run 51895495792](https://github.com/hugapi/hug/actions/runs/51895495792)
built core `2ab625034a579f6f18963fe61bebe1557b046070` from checkout-specific
source archives. [Rust and editor checks](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577255)
passed. The table counts **passes / skips** for separate installed, offscreen
desktop and native fixture runs. The latter two rerun subsets after installing Qt.
A dash means the job did not run that step.

| Job and Python | Installed | Desktop | Native fixtures | Wheel SHA-256 |
| --- | ---: | ---: | ---: | --- |
| [Linux 3.11](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577509) | 957 / 253 | — | — | `5894766d0d61290356585098c9a23e1547e975ef640a49789f5759a97eb5b444` |
| [Linux 3.12](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577415) | 979 / 231 | 151 / 5 | 13 / 1 | `258b7611ca9bcc05d4564105243bb77d01b454238b2724d4156104a3c03cfc43` |
| [Linux 3.14](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577442) | 958 / 252 | — | — | `5894766d0d61290356585098c9a23e1547e975ef640a49789f5759a97eb5b444` |
| [Windows x64 3.12](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577527) | 921 / 289 | 143 / 13 | 13 / 1 | `66a0ee7a0156d5078c7e866503ef065c64b9f0458955f8302257537c5a248aa1` |
| [macOS arm64 3.12](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577371) | 948 / 262 | 148 / 8 | 13 / 1 | `3848dad597ac2ce0af72d8bcab416062855d2421a6bcc535e8d24d8ce9551d72` |
| [macOS x86-64 3.12](https://github.com/hugapi/hug/actions/runs/51895495792/job/160446577438) | 948 / 262 | 148 / 8 | 13 / 1 | `9ed39b53078730164dd80fa9cf62a1b78015f0cc7685e75f1ddb4397c7d15ce9` |

Linux 3.12 alone ran the generated applications stage. All 35 generated
cases, 3 management cases and 19 desktop page checks passed. Chromium
passed 114 of 118 with four skips. Firefox passed seven shipping checks,
WebKit passed six with one [expected failure](webkit-keyboard.md), and
both shared board checks passed. The other platforms still need distinct
generated and browser coverage for any corresponding claims.
For example, Windows passed the installed `math.sqrt` correction and
desktop submit checks, but skipped the file-backed extension picker
because its Python lacked a separate math extension. Linux passed the
generated form using a trusted signature in the later fixture stage.

## One commit, different distributions

The [job receipts](../.github/workflows/hug3.yml) identify the exact
tested files. Every 3.12 job checks the installed wheel again after adding Qt.
The SHA-256 values for Linux and both Macs are
`9d22dd94b3af14332de67080a661a8b1479cba3a690af957b32ec15b62c27a94`
for the source archive and
`b502112d8af61a0dc6d300dc7845ec79cb63c57a16c56923f9a325940a8db617`
for the exported 78-file manual. The [local source archive](release-evidence.md#protocol-28-compiled-function-rehearsal)
had different compressed bytes. Decompressing that archive and recompressing
the untouched tar stream via Python `gzip.GzipFile` with the original
timestamp, empty filename and default compression under zlib 1.3.2 and
1.4 reproduced the hosted source digest. The local build used zlib-ng.

Windows recorded
`1f0c681365b156ddad5ecd433d472b814e9460c9cc9a6229e3a165f4593f0c63`
for the source archive and
`5b726a3df637d8b5034ad85b6f556c24813b9427944115503a960550c52c0a32`
for the manual. On the same Linux wheel, changing only the root README
from LF to CRLF in a disposable copy and running `hug docs . --build`
with a fresh output directory reproduced the Windows manual digest via
[manual_identity](../tools/check_wheel.py). Only `index.html` changed.
A line break in inline code became two spaces in `hug docs calculate_shipping`.
The embedded and checkout versions previously agreed on both platforms
because they shared the same input. We now [pin the root README](../.gitattributes)
and [check its line endings](../tests/test_manual.py). An isolated checkout
with `core.autocrlf=true` preserved LF. A fresh Windows build must confirm
manual parity. The full Windows archive difference remains unverified.

## Before selecting release artifacts

The [candidate comparison](../packaging/candidate.md#compare-platforms)
now accepts repeated `--platform-receipt` arguments. Replaying the hosted
receipts against the local Linux receipt accepted Linux and both Macs
and rejected Windows with `Platform manual differs from the candidate.`
The Windows mismatch stopped the command before upgrade or preview and
wrote no success report. A separate Linux rehearsal with all five matching
receipts repeated protocol 27 → 28 → 27 and both Studio previews. Its report
matched the original local report after removing the added list of compared
wheels. The new report SHA-256 was
`0bd40111ee9d7014bf1cdac365caee9fc93b4e4537e962e4dea92a2ee017180b`.
Only the local binaries ran in that rehearsal. Repeat the comparison with
all intended builds because platform jobs verify their outputs independently.

The Linux wheels carry the local `linux_x86_64` tag. Recheck the
[repaired manylinux wheel](../packaging/portable.sh) at the chosen commit,
including exact install, exported manual digest, upgrades and rollback.
The [portable workflow](../.github/workflows/portable.yml) has path filters.
A green core run does not imply that it ran. Record each final wheel digest
after any repair or signing step and verify those same bytes against one
chosen source archive. The platform jobs record receipts without retaining
their wheels for later distribution.

## Manual follow-up at 3b507cb2

[Run 51897652382](https://github.com/hugapi/hug/actions/runs/51897652382)
built `3b507cb29e2cd045eeb46aef745735f9165df063`, including the README
line-ending fix and three updated guides. Compare each manual against
the **same revision**, since the guide changes also affect the digest.
The local Linux wheel had SHA-256
`f2bbaf69fb5efbf3d2ce3a6f04ef41363f64231b9376d194251156fed206be1e`.
Its 78-file manual digest was
`edfe8210bc682a82d34bae489e0b335bbc4d818c3f9ade4e073fce3382e82c9b`.
The exported manual, a build from LF sources and a fresh checkout of
the manual inputs with `core.autocrlf=true` agreed. The latter checkout
used CRLF for the shipping module and LF for the README and guides.

The [candidate verifier](../tools/check_candidate.py) compared the release,
protocol and manual fields of the hosted receipts against the local
receipt. The [native job](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453460947)
passed. The table separates matching receipts from installed test outcomes.

| Platform | Manual | Installed tests | Wheel SHA-256 |
| --- | --- | --- | --- |
| [Linux 3.11](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461233) | Match | 1 failure | `c573ce118620ec1fcc644a41211c4a5c1a8c819ff0d317da79e07de2d4f8e146` |
| [Linux 3.12](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461196) | Match | 1 failure | `6eab693f53d818562ee65e43e352237d77724ce4bbee979d771ae8e143ca1afa` |
| [Linux 3.14](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461200) | Match | 1 failure | `c573ce118620ec1fcc644a41211c4a5c1a8c819ff0d317da79e07de2d4f8e146` |
| [Windows x64 3.12](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461184) | Match | 1 failure | `e602c461e1edf08439391081937c248a79cc217de0102c8069230210fdc78ba8` |

**Windows manual parity confirmed.** All four jobs passed the installed
manual comparison, including the LF assertion. Their source archives
still differed. Recompressing the local tar stream with zlib 1.3.2
reproduced the hosted Linux digest. We did not establish the cause of
the Windows archive difference. At 04:45 UTC on December 26, the
[Intel Mac](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461248)
was testing and the [Apple Silicon job](https://github.com/hugapi/hug/actions/runs/51897652382/job/160453461301)
was queued.

**Hold this build.** The [static CLI test](../tests/test_static_cli.py)
expected a numeric control for an unannotated `key` parameter with an
integer default. The source inspector left that control unresolved.
The failure reproduced on the frozen local CLI. The same test passed
on the later desktop111 CLI after [the type inference fix](https://github.com/hugapi/hug/commit/efb6400209a3db91e6f5ded7c1f8beb48e984689),
which preserves default redaction. The Linux generated application,
Qt and browser steps were skipped after the installed suite failed.

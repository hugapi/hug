# M6 and M7 release evidence

**Hold the release candidate.** The earlier full Linux rehearsal used the
development build at `36f9d8ac`. A local install with Qt and browser
support passed 939 of 1,014 checks with 75 skips. The [rebuild record](../packaging/reproducibility.md#protocol-26-with-shared-empty-and-warm-cargo-targets)
identifies the source, binary and manual by digest. The repaired
manylinux build at `79c44494` passed 21 checks on each of CPython
3.11 through 3.15, with the same manual and its own wheel digest.

## Numeric correction and recovery

The [platform run](https://github.com/hugapi/hug/actions/runs/51883311901)
at `61e59c94` passed all seven jobs including the Windows Qt startup checks.
For the later [local pair](studio-pair26.md#numeric-correction-kit) the
Linux x86-64 core came from the source archive at `70157f9e`.
The [verification driver](../packaging/candidate.md) checked the same
wheel through protocol 25 → 26 → 25, both inert studio previews and an
export of the embedded manual. The [proxy exercise](interruptions.md#protocol-26-replay)
then checked the same installation through interrupted commits.

| Local artifact | SHA-256 |
| --- | --- |
| Source archive | `b1558488ab135e037f78d6d995e19d0679a3fc267d564584f9c90d864bf5ef0d` |
| Wheel | `910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d` |
| 76-file manual | `0cb18309192db0814b54b7faa7b07be9337e90d9f2dcf010b9c8377419b2e655` |
| Candidate report with core and previous commit IDs | `a52c892769a522886238f9bacab587dcccdc477afa267ba942d0382a94b02e76` |

On CPython 3.12 the installed suite passed 995 of 1,062 tests with 67
skips. Each browser ran 114 cases. Chromium skipped 10, Firefox 13 and
WebKit 12. Only the [script-free WebKit probe](webkit-fragments.md)
had an expected failure. The keyboard test uses the Tab sequence from
`c55a7d4c`. An earlier test directly selected each input and once
observed a lone plus sign instead of the complete draft. The cause was
unconfirmed. The new test checks focus and the full value before sending.
The workspace passed 437 Rust tests plus 23 Python extension tests.

## From a fresh install to a working board

The [portable check](https://github.com/hugapi/hug/actions/runs/51880828349)
passed for `af06f3cd`. The separate local Linux x86-64 wheel from that
revision had SHA-256
`5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727`.
It passed all 138 desktop and 14 native fixture cases across the Linux
base, Qt and optional dependency environments, including two coexistence
cases with Chromium. CPython 3.15.2 passed protocol upgrade and rollback
with the same file. The [first result](../benchmarks/empty_project.md)
and [editor round trip](authoring/roundtrip.md#recheck-with-the-reproduced-editor)
use this wheel. Neither is a human trial.

The subsequent Linux desktop64 wheel, SHA-256
`7b157c75f01c7226a3938e92ee6393ed91f2cab807a1a92a63c45a5e898bd635`,
passed 987 of 1,054 installed checks with 67 skips. Tests included
shipping receipts, adapter pagination, the protocol 25 rollback
and kit creation. The first run with desktop63 caught three mismatches
when the Python annotation for CLI output changed during testing.
Rebuilding and checking the exact files resolved those errors. The
desktop64 SDK passed mypy checks for all four CI examples. A 320-pixel
offline Chromium scan of all 72 manual pages found no overflow or
axe-core 4.10.3 violations. The desktop64 manual predates the separate
desktop and web keyboard instructions.

The desktop63 browser run exercised 112 cases in each engine.
Chromium skipped 10, Firefox 13 and WebKit 12. WebKit still had one
[expected failure](webkit-fragments.md). All other cases passed.
The workspace passed 436 Rust tests and the Python extension passed 23.
No production candidate has been selected.

## Protocol 26 verification on Linux

The installed CPython 3.12.16 run used the archived checkout with
`HUG_COEXISTENCE=1`, `HUG_TEST_INTERRUPTION=1` and Caddy on PATH.
The two proxy interruptions returned 502. The earlier write survived,
the incomplete insert rolled back, the completed insert persisted and
no request was replayed. The [SQLite overlap check](../benchmarks/board_overlap.md#what-can-another-reader-see-between-commits)
also passed with this wheel.

| Local check | Outcome |
| --- | --- |
| Browser suite, 107 cases per engine | Chromium skipped 9, Firefox 12 and WebKit 11. WebKit reproduced one [expected keyboard failure](webkit-fragments.md). All other cases passed. |
| Opt-in browser checks | Five generated table cases passed on each engine. Three tab zoom checks passed on full Chromium 141 with a disposable profile. |
| Additional installed checks | Generated applications, page management, desktop board, archive headers, retention, CPU, SQLite lock and the HTML and JSON comparison suites passed separately. These suites overlap the main run. |
| Experimental editor | The separate Rust build with the LSP feature passed 19 language server cases, seven editor benchmark checks and eight route checks. The wheel lacks this feature. |
| Optional environments | The type checks and four SDK examples passed on 3.12. Deferred annotation checks passed on 3.14 and 3.15. [Upgrade and rollback](protocol26.md#registered-form-and-manual-at-36f9d8ac) restored the earlier manual. |
| Editor | Both previews passed with the [matched studio wheel](studio-pair26.md). The combined Qt run passed 185 tests with the editor test cleanup at `d3b5c77b`. |

These results precede the desktop keyboard paging change. Physical
display and speech checks, owner feedback and candidate artifact
verification remain open.

## Desktop platform rerun

All seven [hosted jobs at 59914a06](https://github.com/hugapi/hug/actions/runs/51879380263)
passed. The Python 3.12 matrix exercised Qt offscreen on Windows,
Ubuntu, Intel macOS and Apple silicon macOS. The fix supplies the
Windows system directory during isolated startup and lets the Python
thread execute while Qt processes events. The two other Linux wheels
used Python 3.11 and 3.14. The [portable Linux run](https://github.com/hugapi/hug/actions/runs/51879380344)
checked the repaired artifact separately.

A later local Linux x86-64 build, SHA-256
`f393237b18824dc2bfe111a1dde621c3dfd40bf4603a2404d156a88a618ebe66`,
passed 249 of 253 targeted checks on CPython 3.12.16. Four skips
covered missing Qt twice, a source archive and an external wheel pair.
All nine browser fixture tests passed on each of Chromium, Firefox and
WebKit. The [two-zone example](../docs/fixtures.md#test-a-field-inside-a-record)
distinguishes the destination from the origin even after relabeling.
A JSON boolean supplied to a text choice failed without invoking the
function. The empty text choice submitted successfully.

A separate offline installation verified the installed bytes on initial
install and forced reinstall. A one-byte change in a copy of the wheel
failed comparison. The [protocol 25 baseline](protocol26.md) upgraded
to this wheel and rolled back with byte comparisons, pre-import
refusals, the stored quote and clean removal checked independently.
The later changes still need platform and repaired-wheel verification.

## Earlier review

The previous 25 December 2026 review covers
`c36c5871` against the [roadmap](../ROADMAP.md) and
[accepted HOPEs through 326 at f488691](https://github.com/hugapi/HOPE/tree/f488691924e21f4afa7265550ded2b1d96ee46e2/all).
The corrected protocol 25 wheel passed
offline manual export and both Studio previews. The candidate platform matrix and
performance checks remain open. Keep earlier results attached to the builds that earned them.

## Desktop-default follow-up

The [current private kit](studio-pair26.md) uses protocol 26. See the
[upgrade evidence](protocol26.md), [accessible selection checks](native-combo.md)
and [startup trials](../benchmarks/native_default.md). The separate
[portable Linux run](https://github.com/hugapi/hug/actions/runs/51851276295)
at `a9ac8a21` verified the repaired wheel on CPython 3.11 through 3.15.

| Portable artifact | SHA-256 |
| --- | --- |
| Source | `be918a2ea29b82f471d3f2732a7da7a16ad04f80771503763dc6f1009b5ba316` |
| manylinux_2_28_x86_64 wheel | `ec38da495fd52a2c02df77862e8be8a93a423e7b5b8967d341774e10838f2382` |
| 76-file manual manifest | `93326b6fa1f10809939e0c3a0d18fc809e6ba332225f07b56238b0d3dc32e4fe` |

The [Windows job](https://github.com/hugapi/hug/actions/runs/51851276353/job/160304464859)
lost part of a long selected filter caption at 320 pixels. The updated
layout puts the label above its control. In the Linux offscreen trial at
18 points, available width increased from 236 to 294 pixels with the Qt
Windows style and 234 to 292 with Fusion. Both retained the full caption
and the original value. The [Windows runner at c1f04aa4](https://github.com/hugapi/hug/actions/runs/51852843430/job/160309497434)
then passed the installed suite including offscreen Qt. This does not
establish high-DPI display behavior on a physical Windows desktop.

The [mixed trial](../benchmarks/mixed.md) and [rising rates](../benchmarks/capacity.md)
now provide local measurements. Repeat on release artifacts before claims
about capacity. The earlier review follows for traceability.

## What can be run

| Artifact or gate | Verified scope | Remaining boundary |
| --- | --- | --- |
| Frozen `c36c5871`, Hug 3.0.0a2 | Linux x86-64 wheel built through the source archive. Clean CPython 3.12.16 install reports `3.0.0-alpha.2+protocol.25`. Digests below. | This is a local development wheel. The rebuilt manual passed the checks below. |
| Packaging and migration, 321 | [Hosted wheel tests at 9a390ecb](https://github.com/hugapi/hug/actions/runs/51845787164) passed on Windows, both Mac architectures and Linux. [Portable Linux at 4fcfcd49](https://github.com/hugapi/hug/actions/runs/51842890805) passed. [Local protocol 24 → 25 → 24](protocol25.md) covered four interpreters and two development builds. | Recheck the rebuilt candidate against the [wheel](../.github/workflows/hug3.yml), [portable](../.github/workflows/portable.yml), [protocol](../.github/workflows/protocol-upgrade.yml) and [earlier alpha](../.github/workflows/portable-upgrade.yml) matrices. The local host wheel carries no manylinux portability claim. |
| Installation boundaries | [Base installation](../docs/installation.md) uses standard CPython and needs neither Studio nor Qt. [Native installation](native-install.md) needs Qt Essentials, shiboken6 and platform libraries. | Exclude [free-threaded Python](../packaging/free-threaded.md) from the standard ABI claim. Linux ARM and musl lack this [portable build](../packaging/README.md). No Qt redistribution in the [owner kit](studio-pair.md). |
| Applications, 309–312 and 326 | [Shipping](native-shipping.md), [CSV](native-csv.md), [board coexistence](native-coexistence.md) and [guarded library](../examples/library/README.md) exercise ordinary Python in two interfaces. The library tests compare desktop (`7d29a570:tests/test_desktop_library.py`) and [web](../browser_tests/test_library.py) saves, permissions and refreshed rows. | Earlier development builds. Browser sessions share the catalog. Each desktop launch starts fresh. [Images and typed links](native-destinations.md) need the newer runtime. Native templates and arbitrary web styling are outside the adapter. |
| Studio, 313, 325 and 326 | The [protocol 25 kit](studio-pair.md) opened both shipping previews offline and passed 12 partner runtime tests. [New preflight](protocol25.md) rejected two older Studio wheels in both modes. | Preview readiness does not exercise edit, conflict, recovery or a trusted run. Pair the exact core and editor wheels by digest. |
| Accessibility and operations, 311 and 323 | [Qt accessible tree](native-accessibility.md), [browser keyboard correction](webkit-fragments.md), [proxy interruption](interruptions.md) and [tracker recovery](issue-recovery.md) have local evidence. | WebKit still needs a keyboard workaround. Recheck operations on the release binaries. Offscreen checks cannot establish spoken output. |
| Performance, 315 and 326 | [Nine local targets](../benchmarks/release-review.md) on an earlier build, [native startup](../benchmarks/native_startup.md) and [overload recovery](../benchmarks/sustained.md) answer separate questions. | No candidate throughput ceiling, matched cross-platform baseline or proof of responsiveness under mixed async and slow-client traffic. |
| Dependencies and reproducibility | [Rust audit](../packaging/dependencies.md), [notices](../packaging/notices.md) and [Linux rebuild](../packaging/reproducibility.md) have prior evidence. The lockfile gained four dependency edges since `a012a71a`. | Refresh the exact lock, Studio and resolved extras inventory. Recheck the [Pillow finding](../packaging/python-audit.md) for the optional image exercise. Keep advisory review separate from license inventory. |

### Frozen artifact identity and documentation retest

The first two files came from `target/trial-c36c5871/dist/`. SHA-256 identifies
the bytes even when another artifact has the same name and protocol.

- `hug-3.0.0a2.tar.gz` — `e61c7d7ccc8758a0a774f4a7ce5e8d0b3db42087f5b5a54aad28e13c4bf7d524`
- `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` — `04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33`
- `hug_studio-0.1.0a1-py3-none-linux_x86_64.whl` — `2b05a0643bdbf0b0c7464fe8216cfac26b64a530529036e1789696fe99115658`

On CPython 3.12.16 the [offline pair check](../tools/verify_pair.py)
installed these exact two wheels with [Qt Essentials and shiboken6
6.12.1](native-install.md). It verified a real loopback preview response
and visible, disabled controls in offscreen Qt. Neither preview imported
or changed the shipping project.

The previous wheel from `3c0635de` exited 2 on a broken link in
`docs/routes.md:238`. After `ff097f63` corrected the [guide](../docs/routes.md)
and `c36c5871` added a [workspace check](../crates/hug-cli/src/docs/manual.rs),
the rebuilt wheel exported 76 files with `HUG_PYTHON=missing`.
The [site checker](../tools/check_docs.py) passed all 72 pages, local assets,
anchors and search. Both [manual tests](../tests/test_manual.py) and four
[reference tests](../tests/test_docs_release.py) passed against the frozen
source. The embedded and source sites matched byte for byte. This is a
local export. No public site was deployed.

## Installed checks on the same Linux wheel

The first installed suite found a test wrapper that still called
`_native.dev` with five arguments. The new sixth argument controls opening
a browser. With the [wrapper corrected](../tests/test_reload_plans.py) and
a [board launch exercise](../tests/test_web_application.py) added, 883
tests passed and 76 skipped on CPython 3.12 with Qt available. No runtime
code changed for the rerun. Later CLI guidance for a file containing a
single page and later desktop navigation changes require a newer build.

Each browser discovered 102 cases against the frozen checkout. Chromium
skipped one, Firefox skipped four and WebKit skipped three. WebKit also
reproduced the [expected failure](webkit-fragments.md) typing immediately
after a script-free anchor jump. All other cases passed. The studio team
reported 103 passing Linux offscreen and pipe checks on the exact pair
with `60406956`, including board round trip, conflict and recovery.

The [local proxy replay](interruptions.md) checked lost access, interrupted
submissions and graceful restart. The [tracker restore](issue-recovery.md)
kept the revoked account out. The two exercises used separate projects.

## Later platform and accessibility checks

The [portable Linux build at fbe5a2c1](https://github.com/hugapi/hug/actions/runs/51849496283)
used rustc 1.100.0 and built from a source archive with normalized
timestamps and ownership. After wheel repair, CPython 3.11.18, 3.12.16,
3.13.18, 3.14.11 and 3.15.3 each checked the same distribution offline.
The five receipts matched. The inventory below identifies the files by
SHA-256. These are distinct from the earlier private host kit.

| Component | SHA-256 |
| --- | --- |
| Source | `c02d9ccf2800c47571e8201734f6f9337ae1748d9fc38903cfea5b40db99cfe3` |
| manylinux_2_28_x86_64 wheel | `22097d0822e4550bb31b57b98ce4face937591ae23a55ba89f83a161fa27f454` |
| 76-file manual manifest | `206206ef968a808af35b123e61faa9851c3bbb4d029f77e1d30314212aedbd92` |

The [Chromium keyboard trial](browser-zoom.md) used real 200% tab zoom
on the earlier host build. Both shipping corrections and the board refresh
passed at 320 CSS pixels. Safari, desktop screen readers and the owner's
own walkthrough remain separate checks.

## Next engineering work in priority order

1. **Tie the platform results to the distributed files.** Record the
   commit, sdist, wheel, Studio and site digests alongside each environment
   and test result. Install the same bytes for clean, upgrade and rollback
   checks. Require base-only operation without Qt, optional-extra checks
   with Qt, stale-worker refusal, manual parity and clean removal. Repeat
   after Linux wheel repair. Reject accidental same-name replacements and
   flag missing or skipped platform evidence.
2. **Repeat the [cross-editor board exercise](authoring/roundtrip.md) on the chosen pair.**
   Both directions passed with offscreen Qt and all three Linux browser
   engines. The other editor refused a stale change, reopened the external
   edit and preserved it through disconnect and undo. The saved board
   remained usable with only Hug installed. Keep a trusted run separate
   from [inert preview verification](../tools/verify_pair.py).
3. **Repeat the [mixed-load trials](../benchmarks/mixed.md) on the chosen build.**
   Confirm progress under delayed calls and slow stream readers. Check
   scheduled sends against actual dispatch before attributing any late
   responses to the server. The [multi-client comparison](../benchmarks/multi_client.md)
   found high sensitivity to client scheduling.

The [owner walkthrough](usability/owner.md), human review, screen-reader
observations and authorized deployment remain separate release gates.
No hosted service or public distribution is implied by these local checks.

## Local protocol 27 browser command rehearsal

The Linux x86-64 source archive at `d59518ad` built and installed offline
on CPython 3.12. The earlier base-only assertion expected the previous
browser flag. The corrected check verifies the complete suggested
`hug web FILE.py:FUNCTION` command. A mixed pre-bump build had imported
the selected module before detecting an incompatible page handoff.
The new pair rejected the prior worker before import and completed
26 → 27 → 26 with the SQLite quote intact.

| Artifact | SHA-256 |
| --- | --- |
| Source archive | `c99edccb660c8c58573d5e50c4c9e7e7aa133ee7c44678a138acec28b89c825e` |
| Core wheel | `8e70776e76a696a6edf0fc8a1286a9bcb5a422e8d5a29c4bab4b3db34b6069bf` |
| Studio wheel at 6c1ff656 | `6c7922b95706a0bc203ef23a66e1d8578843f4facf93ded18c08f8edeaac798c` |
| Paired candidate report | `5cff9ab59d936d6f4b8f2fd800a8ec7432eb1a81f6b24368576b001d6bed2660` |

The installed suite passed 1,027 of 1,095 tests with 68 skips including
platform-dependent checks. Each browser ran 115 cases. Chromium skipped
10, Firefox 13 and WebKit 12. The separate WebKit fragment probe remained
an expected failure. Both studio previews started with the matched wheels.
The extracted owner kit passed its integrity checks before and after
testing shipping, including a native fixture on a separate edited copy.
This pair predates the first-class example and library work.

## Protocol 28 development rehearsal on Linux

At core `cf3948c1`, the offline source build produced the x86-64 wheel
`6a68e3109d30a16e95df48187f05e4a86a418da2f1b14f0beb5747d9422c9729`.
With CPython 3.12.16 and Qt 6.12.1, the installed suite ran 1,164 cases
including 69 skips. Chromium, Firefox and WebKit ran 117 cases each,
skipping 10, 13 and 12 respectively. The existing expected WebKit failure
remained. All four suites reported OK. An earlier build placed the
Examples disclosure before the first input. The CSV keyboard regression
caught it on all three engines. The disclosure now follows the form.

The candidate checker paired studio `97f2d17a` (wheel
`3a16900d579a161ae4ad731775601b72269e4268755d7b49295dc0c9201c9941`)
with that core, opened the native and browser previews, built the
77-file manual and exercised upgrade and rollback with `d59518ad`.
These results predate the change to require explicit selection for
dotted local library launches. Recheck on the next pair.

## Protocol 28 owner kit

The Linux x86-64 rehearsal paired core `dd81e78b` with hug studio
`78e3df72` on CPython 3.12.16 and Qt 6.12.1. Both previews started.
The [candidate check](../tools/check_candidate.py) verified an upgrade
from `d59518ad` and rollback. This private kit predates saved library
bindings and trusted signature inspection. No owner outcome is recorded.

| Artifact | SHA-256 |
| --- | --- |
| Core wheel | `7cb2a9f159f1f6235d4d926b38aa5027f77e3da76d859961bebbaf63d570f28f` |
| Studio wheel | `88d4fdc79f44feb28daea8ae0d1d6ca0c7c0413605188bc42de3542602111230` |
| Private archive | `e2a0894fa9deb017c10822c401996289aefdfea5d0dd5fafc597dbd961b1f1c8` |

## Protocol 28 compiled-function rehearsal

Core `2ab62503` and hug studio `3333a104` on Linux x86-64 used CPython
3.12.16 and Qt 6.12.1 offscreen. The archive passed the offline install
check and both editor previews. The verifier checked protocol 27
(`d59518ad`) → 28 → 27, including startup refusal before project import
on crossed versions. The exported manual contained 78 files.

| Check | Passed | Skipped | Expected failures |
| --- | ---: | ---: | ---: |
| Rust workspace | 515 | 0 | 0 |
| Python extension unit tests | 23 | 0 | 0 |
| Installed tests including Qt | 1141 | 69 | 0 |
| Chromium | 109 | 9 | 0 |
| Firefox | 106 | 12 | 0 |
| WebKit | 105 | 12 | 1 |

The [WebKit keyboard comparison](webkit-keyboard.md) accounts for the
expected failure. Tests ran against an unpacked Git archive with the
authoring example executable available. Skips include optional dependencies,
other platforms and separate generated fixture binaries. Rust formatting
and Clippy passed. See the [hosted matrix](https://github.com/hugapi/hug/actions/runs/51895495792)
for distinct platform builds. This pair predates the [stricter library
binding check](library-relocation.md) and native import cancellation.

| Artifact | SHA-256 |
| --- | --- |
| Core source | `ea04a3b3c833d08103a24752bc555c5651437f52434cb4ee75365d5b825efa75` |
| Core wheel | `adee6505762c8434b0ae332412e833a7dfa78d901f763b553cde2f9354f98bad` |
| Studio wheel | `eb4494c6a6282cdbb2e53a9d2588e72ecca6174973cac3fba2aec90e49624da6` |
| Candidate report | `93a313050787c104cec6ada21255f8fa63e1134596b22fefa2c78bf9d6f231ec` |

## Protocol 28 selected checks at 6258079f

The [platform record](platform-6258079f.md) separates the manylinux
artifact and hosted wheels from the local Linux x86-64 archive below.
The earlier [manual comparison](platform-evidence.md) exposed an input
control regression in `3b507cb2`. Keep that build out of trials.

The local CPython 3.12.16 run used the wheel built from the source archive,
Qt 6.12.1 offscreen and the Rust authoring fixture executables. Tests ran
from a Git archive. Counts below exclude skips and expected failures.

| Check | Passed | Skipped | Other outcomes |
| --- | ---: | ---: | --- |
| Rust workspace plus extension | 518 + 23 | 0 | |
| Installed, including generated apps | 1214 | 37 | |
| Chromium | 119 | 4 | |
| Firefox, first run | 115 | 7 | 1 failed |
| Firefox, separate repeat | 116 | 7 | |
| WebKit | 115 | 7 | 1 [expected failure](webkit-keyboard.md) |

Firefox once retained the filled note without displaying the confirmation
after a filtered, script-free submission. Ten isolated case repetitions
and 72 independent script-free trials passed. The cause remains open.
The [regression](../browser_tests/test_page_query.py) now checks the draft,
a single POST 303 and its GET 200, preserving both filters and the cursor.

Separate checks passed for the experimental editor protocol (20), routes
(8), editor benchmarks (7), SDK typing (2) and mypy on four example files.
The [loopback proxy](../tools/check_proxy.py) verified denial, submission,
restart, snapshot restoration and a fresh write. All three
[interruption checks](../tests/test_interruption.py) passed. These use
disposable data and a private Caddy instance.

Two editor builds passed offline installation and both inert previews.
The later pair uses hug studio `7859bf1f`. It verified the protocol
27 → 28 → 27 round trip with `d59518ad`, refusal before import for a
mismatched worker and a 78-file manual export. In a separate extraction,
the two shipping prices were 12.5 and 45.0. All ten declared quote
checks passed. The selected HTTP check passed independently and the
reviewed International assertion returned 45.0 with disclosure enabled.
The private kit omits Qt wheels. Their separate installation is required
for desktop use. These are automated trials, with no owner outcome.

| Local artifact | SHA-256 |
| --- | --- |
| Core wheel | `cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1` |
| Studio wheel | `65df97219059e33537559c044bab9bbb26b9a23464c055ad3cbf25a855ca4004` |
| Paired report | `7a931a321be50dca9600b931772d25c5fd24c2358bf23802514e5347354e2d01` |
| Private archive | `f47414d5992ca116dce01267000f2cf3d4fe3fd3e76a03a91a799d218cf34bb2` |

## Private beta 1, Linux owner installation

The [shared checklist](../PRIVATE_BETA.md) separates owner feedback from
release qualification. The initial 6258079f and 7859bf1f pair changed to
1b32536c and 3622566d. Both use CPython 3.12, Qt 6.12.1 and protocol 28.
The package versions remained 3.0.0a2 and 0.1.0a1.

| New local artifact | SHA-256 |
| --- | --- |
| `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` | `e165979b296b6db9f7e6add2c34999bc22c8cbf9270b065df0a426e72b7c4d63` |
| `hug_studio-0.1.0a1-py3-none-linux_x86_64.whl` | `a71ec06ce2fab19b127b83656482a8a82c845c065256a9ad8deb2ff96ff86516` |
| `hug-3.0.0a2.tar.gz` | `160842321ccb980be1ed7cd3bbeb7dfd2d606f428a4bd69d99729852af058c48` |
| `beta-update.json` | `351d59da2e2016f5219c16380c6a4a894e77206da0c58ee15bd6dd1d0f6634f9` |

The core passed the offline install and 78-file manual checks. The
candidate driver verified protocol rollback with d59518ad as the protocol
27 baseline. A disposable installation passed 105 checks without skips
across static commands, library controls, generated apps, relocation,
guarded access, shipping, composed pages, samples, launcher and completion.
Formatting, Clippy, 520 workspace and 23 extension tests passed.
Reload checks needed local socket access.

[The update rehearsal](../tools/beta/rehearse.py) switched between the
two protocol 28 pairs and back. Bash completed a shipping command and
printed 45.0. A process from the old environment kept returning 12.5
while a project edit survived. The same update twice did not allocate
another slot. A mismatched protocol failed before activation. Separate
runs verified changing only core and only studio. The owner launcher
switched to the new pair and retained the initial pair for rollback.

The studio team independently matched both wheel hashes for 1b32536c
and 3622566d. They reported 108 passing Qt checks and 14 Chromium and Vim
checks, plus shipping launches in Chromium, Firefox and WebKit. The
unsaved draft prompt appeared on foreground Ctrl+C. The first background
shell invocation ignored SIGINT, so it could not exercise that prompt.
These counts describe separate suites and may overlap earlier trials.

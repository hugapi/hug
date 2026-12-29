# Protocol 28 platform checks at 6258079f

**The repaired Linux wheel passed offline installation on CPython 3.11
through 3.15.** The [portable job](https://github.com/hugapi/hug/actions/runs/51898623827/job/160456576224)
built `6258079f1b38ada4bde4a425b14b79ccacb01024` with rustc 1.100.0
and auditwheel 6.8.2. It checked the same 6,109,946-byte
`hug-3.0.0a2-cp311-abi3-manylinux_2_28_x86_64.whl` five times inside
a container with networking disabled. This covers glibc Linux on x86-64.
The local host wheel and the wheels from the [platform workflow](https://github.com/hugapi/hug/actions/runs/51898623906)
are separate builds.

| Verified item | SHA-256 |
| --- | --- |
| Repaired manylinux wheel | `fe309181033177be0489ce50184d2ad3c80cb071bde7993206995f45fbde01de` |
| Portable source archive | `72a47e3779526971d52e7f139f01764f08fdf07a19ca420a53f7d71195aa7496` |
| Exported manual, 78 files | `02bf8073eb616ac0d505e4695fe5533ffa50e397f6aa0b32ad6dec369f9bf5a9` |
| Local Linux wheel | `cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1` |
| Local source archive | `e76f40296074ece4490808951245bbc26e6996b7d6318763cc6c92e47fc679a3` |

## What ran

- **Portable.** CPython 3.11.18, 3.12.16, 3.13.18, 3.14.11 and 3.15.3
  produced identical receipts. Each ran six installed package tests before
  and after reinstall, three base dependency checks and the nine [optional
  checks enabled by `--forms`](../tools/check_wheel.py). These cover missing
  browser and native dependencies, HTTP validation, SQLite, example sites,
  file inputs and table filters. The test requiring a separately supplied
  wheel to simulate same-version drift skipped. The driver also checked
  shipping output and removal.
- **Local.** The same command on the local wheel produced identical receipts
  across CPython 3.11.15, 3.12.16, 3.13.18, 3.14.10 and 3.15.2. We used
  the resolved executable paths for relocatable Python installations and
  supplied the local 3.13 library directory for SQLite. In separate clean
  environments with `HUG_TRIAL_WHEEL` set, all four distribution checks,
  both manual tests and 18 static CLI checks passed on each interpreter.
- **Upgrade.** The [upgrade driver](../tools/check_upgrade.py) verified
  protocol 27 (`d59518ad`) → 28 → 27 on all five local interpreters.
  Each run checked refusal before project import in both directions, a
  stored SQLite rate and clean removal. The local 3.12.16 [paired
  check](../packaging/candidate.md) also verified desktop and web previews
  with Studio `10f314f9`.

## Source and manual comparison

The [staging script](../packaging/portable.sh) now includes the
[owner guide](../packaging/owner-guide.md). Running the staging step
locally, capturing the input directory and building its source archive
with the commit timestamp reproduced the local archive byte for byte.
Recompressing the unchanged tar stream with zlib 1.3.2, the original
timestamp, empty gzip filename and default compression reproduced the
portable archive digest. This separates compression differences from the
earlier missing guide.

The [candidate comparison](../tools/check_candidate.py) checks the release,
protocol and exported manual against each platform receipt. These receipts
identify tested bytes but cannot verify a later rebuild. The Windows source
archive digest was `139dd280f9074fe5f310f8a08d1ad78d5f2d80428fe9f5a4137f01bccd0fb4de`.
Its exported manual matched the other platforms. Substituting the Windows
receipt at `3b507cb2` failed the comparison on its earlier manual digest.

## Hosted checks after the previous failure

At [3b507cb2](platform-evidence.md#manual-follow-up-at-3b507cb2)
an installed test failed because a redacted numeric default no longer
selected a number input. This build includes [the inference correction](https://github.com/hugapi/hug/commit/efb6400209a3db91e6f5ded7c1f8beb48e984689).
The [Rust and editor job](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576552)
passed. Each row below passed both that specific static CLI test and the
installed manual comparison. Counts refer to the base installed suite,
before adding Qt.

| Job | Passed | Skipped | Wheel SHA-256 |
| --- | ---: | ---: | --- |
| [Linux 3.11](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576945) | 987 | 264 | `51514ccbf6a89cba19c4edd55910005b45080ac6dddd75f87bc26f92a8c87a47` |
| [Linux 3.12](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576727) | 1009 | 242 | `9a09a26495c194e1992f911fecb4a927b1caf12ae3ae3abc687cb451685e2ac1` |
| [Linux 3.14](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576774) | 988 | 263 | `51514ccbf6a89cba19c4edd55910005b45080ac6dddd75f87bc26f92a8c87a47` |
| [Windows 3.12](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576861) | 947 | 304 | `9415cff1d5618f3aaa0658ff4ae1263f1f646332288eece67ac8e284495451af` |
| [Apple silicon 3.12](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576753) | 978 | 273 | `93fd63d432eba9a97fb179567ff6848c949e2f9154972ae05f93768f3cdf2715` |
| [Intel macOS 3.12](https://github.com/hugapi/hug/actions/runs/51898623906/job/160456576662) | 978 | 273 | `6dba6adfbf02fdec626efce2fa58d0bf08871926b2067badddc417864146f75c` |

All six wheel jobs finished successfully. For each job, we matched the
clean-install wheel hash to the receipt in its final log. A later local
[comparison](../tools/check_matrix.py) of those six logged receipts
confirmed the expected platform tags, release `3.0.0a2`, protocol 28
and identical 78-file manual digest. The Linux and macOS source archives
matched the portable archive above. Windows produced the distinct source
digest recorded above. This comparison used historical logs without
downloading or executing the hosted wheels.

After adding Qt, the Intel Mac passed 149 desktop tests with eight skips,
13 native fixture tests with one skip and three selected UI fixture tests
with one skip. The Linux 3.12 job passed all 36 generated cases, 3 page management
cases, 19 desktop page cases and 2 shared board checks. Chromium passed
119 with four skips. The seven shipping checks passed in Firefox and
six passed in WebKit with one [expected keyboard failure](webkit-keyboard.md).

## One reviewed example

The instrumented fixture (`7d29a570:benchmarks/named_example.py`) checks a
step missing from the [initial startup trial](../benchmarks/native_default.md).
Given two named examples on an ordinary shipping function, review
`International` without importing, run just that assertion on trusted
code, then load and submit the same case in a fresh desktop process.
The driver checks exactly one invocation in each trusted process and
none during static inspection or desktop selection. Loading the case
must populate the weight and checkbox before submission.

Run `taskset -c 6,7 python -IB benchmarks/named_example.py --samples 5`
with the local core wheel and Qt installed. This smoke used CPython
3.12.16 and PySide6 6.12.1 offscreen on a shared Linux workstation.
Each row summarizes five fresh processes or an interval within one.
Filesystem caches were warm. A separate `--interfaces --plan` selected
the second case by revision, then ran it separately with `--adapter cli`
and `--adapter native`. These reviewed checks use explicit inputs for the
same 45.0 quote because the native fixture needs control values. Each
command starts a fresh process. Durations exclude time reading the plan.

| Observed interval | Median ms | Range ms |
| --- | ---: | ---: |
| Launch through static JSON review output and exit | 2.313 | 1.339–2.442 |
| Launch through one trusted named assertion and exit | 40.759 | 37.484–50.734 |
| Launch until the assertion enters the handler | 34.744 | 32.388–41.965 |
| Desktop launch until the example selector is focused | 120.950 | 115.040–123.552 |
| Desktop launch until the example populates both fields | 121.735 | 116.012–124.378 |
| Down, Tab and Space through field checks | 0.827 | 0.785–0.972 |
| Submit through visible result of 45.0 | 1.714 | 1.448–2.050 |
| Launch through the import-free interface plan and exit | 45.648 | 44.407–50.464 |
| Launch through the reviewed CLI case and exit | 83.251 | 75.730–84.838 |
| Launch through the reviewed native case and exit | 310.356 | 288.343–319.726 |

About 82–86% of the trusted assertion time and 88–91% of the reviewed
native case elapsed before the marker near handler entry. Desktop startup
dominated the path to loaded inputs. The longest wait was for the fresh
native case, including its offscreen dependency check and isolated run.
A useful next experiment would time those processes separately, including
interpreter launch, package imports and the first Qt layout. This smoke
includes a test hook in the temporary package and a local audit file. Automated focus, simulated keystrokes
and an offscreen widget cannot measure reading, trust decisions, physical
display latency or whether a wait feels acceptable.

## Remaining release checks

The portable job leaves a log and receipt. To select a distributable
candidate, keep the repaired bytes, perform the [upgrade and rollback](../.github/workflows/portable-upgrade.yml)
on that exact wheel and rerun the Studio checks on every intended target.
The [protocol workflow](../.github/workflows/protocol-upgrade.yml) and
earlier alpha upgrade matrix did not run for this push. The local optional
board, HTML, CPU and retention suite passed 22 cases after correcting a
[shared benchmark helper](../benchmarks/profile.py). The original source
archive still contains the incompatible helper. Repeat these checks on a
new source build.

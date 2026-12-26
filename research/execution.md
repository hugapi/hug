# Independent execution trial · 26 December 2026

[Start here](../MORNING.md) · [Design](../EXECUTION.md) ·
[Deployment](../DEPLOYMENT.md) · [Performance](execution-bench.md) ·
[Native clients](execution-mobile.md) · [Packaging](lambda-package.md) ·
[Lifecycle](lambda-lifecycle.md)

The draft in hugapi/HOPE on codex/execution at 3b10d5da is a proposal.
The installed subset targets one operation per worker or function.
No general hosting platform, browser-distributed AWS keys, persistent
cloud database, API publication, scheduler provisioning, production SLA
or deployment UI is part of this trial.

## Acceptance record

Numbers follow the execution goal. Pass applies to the tested subset.
A partial result identifies a gap in the criterion.

| Criteria | Result | Observation |
| --- | --- | --- |
| 1–2 | Pass | Two-line greeting. Rust inspection and ZIP discovery work without application import. Rebinding and changed source are refused. |
| 3–7 | Pass | Local CLI, Qt and browser forms. The same shipping code works through a private Unix socket. Interface and destination flags are separate per command. |
| 8–11 | Pass | Deterministic ZIP, manifest and hashes. Local Lambda runtime emulator. Separate live plan describes the exact action, caller, role and existing versions. |
| 12–15 | Pass on trial build | Private Lambda through CLI, offscreen Qt and loopback browser. No Function URL. Final numbered invocation path checked offline only. |
| 16 | Pass | Flutter web through Lambda. Linux and Android emulator through a local bridge to a separate worker. No physical device or iOS claim. |
| 17–20 | Pass | Negative weight, zero, inconsistent result, named return example, stale identity and changed source. Strict source comparison includes comments. |
| 21–22 | Pass | Lost reply after a SQLite insert yields one row. Client reconnect and SDK timeout tests find no automatic replay. No local fallback. |
| 23 | Pass | Empty client directory, explicit remote-only mode, local UI from public description. Same client still needs Hug and transport authorization. |
| 24–25 | Pass | Explicit helper module, pure Python six and native MarkupSafe wheels exercised in the emulator. No automated dependency closure. |
| 26–29 | Pass on trial build | Repeated plan unchanged, v2 changed price, v1 restored, function and temporary role removed. |
| 30 | Partial | Explicit allowlist, path and archive checks, credential-file and literal detection. Cannot guarantee selected code or wheels contain no embedded secrets. Human review required. |
| 31 | Pass | Offline clean wheel and normal local suite. Local flag collisions have an explicit escape. |
| 32 | Partial | Terminal destination, inspection ID and source digest, STS caller in status and plans. No complete per-call audit or actor display across renderers. OS user or IAM supplies coarse authority. |
| 33–34 | Pass | Previous pair rehearsed through update, rollback and reactivation. Existing beta, new examples, terminal guide and smoke test from a disposable copy. |

## Actual AWS, one bounded trial

Explicit identity and resource approvals applied only to this completed trial.
No authorization carries forward. We verified the expected account and
unused names, created a temporary service-trust role without permission
policies, then used one managed Python 3.12 x86-64 ZIP Lambda, 256 MiB,
10 seconds and alias live. No trigger, application logging grants or
public route. Fictional shipping inputs only. No reusable cloud identifiers
or account receipts in the repository.

* Trial wheel SHA-256 `b4179cbac15a1cee31e4694d0f09ea1d0337ffeebebf9890481091c23d84600a`.
  First ZIP `973c50eb6d4d9e848129b6af72c98cb601d20236ebe14f2f4c8be8a0f0dc00ad`.
* First deployment took about 6.93 s. First CLI call took about 1.87 s
  including discovery and client startup. These are wall times from one
  session. They cannot isolate cold-start or billed duration.
* v1 returned 45 for international weight 10. International passed.
  Qt returned 0 and 45, HTML returned 45. Direct invalid input gave
  outside_bounds. An initial Qt wait expired. A longer wait allowing
  the worker thread to run succeeded.
* Repeated plan recognized no change. Source drift refused. v2 returned
  47.5 and failed the independent example as intended. Its deliberately
  negative result for weight 7 was withheld. Old execution ID refused.
* Rolled back to v1. Empty-directory CLI returned 45 and Flutter web
  returned 12.5 domestic using accessibility controls after an initial
  selector timeout. Removed the entire function and confirmed absence.
  Checked the temporary role identity before deletion and verified absence.
  No intended infrastructure remains. Audit and billing records may persist.
  Estimated Lambda usage under one cent at example rates. No bill queried.

Subsequent hardening includes alias recheck and numbered invocation,
argument collisions, duplicate JSON keys, socket replacement, output
filtering, source rebinding and literal credentials. See the SDK fixture
tests and [version selection caveat](lambda-lifecycle.md). The final wheel
has not contacted the account.

## Candidate evidence

Core ce4d314b2ea992426bad6447e0715efbd557e8e0 from an archive, built
through its sdist. Linux x86-64 wheel SHA-256
`1279e8dd09b24eabaa48040b3fa79046d7b27c269e7d9b06cbdd029b2e6eb897`.
Pair manifest `e01e7f1f3d0857c8c2799e46978f2bbc2ae2393945aceea6a036e2b45727cf31`.
Flutter manifest `2d5062306556acc52084cc19cc1cd4d8b93c3330a84e7b526d9c72668e4dc3ac`.
Studio and Flutter client builds retained. The bridge changed.
The optional offline SDK set includes boto3 1.45.8 and awscrt 0.38.3.

* Formatting and lint including Clippy and Ruff. Rust workspace 588 passed.
* Installed suite 1,380 passed, 91 skipped in the foreground. A parallel background-shell run inherited
  ignored interrupt signals and failed shutdown tests. Use foreground
  unittest discovery for those checks.
* Chromium suite 159 passed, 11 skipped. Four destination checks each
  on Firefox and WebKit. Flutter runtime 24 passed plus paired preview,
  journal and worker browser checks.
* Network-disabled Lambda emulator on the final wheel returned Hello
  Timothy and 0.0. Greeting with dependencies was 1,850,961 bytes and
  shipping was 1,817,014 bytes. Separate from the real deployment.
* Clean install and removal, stale CLI refusal, previous protocol rollback,
  SDK presence and absence, earlier workshop file preservation, refusal
  to replace an examples directory and launcher guide checks. The new
  candidate restored after rehearsal rollback. Existing shells retain
  their environment. The activation changed no existing project files.

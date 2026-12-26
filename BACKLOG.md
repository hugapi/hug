# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | Release evidence | Track the [frozen Linux trial](research/release-evidence.md), platform jobs and next build separately |
| Access | Existing libraries | Keep arbitrary library output separate from browser readiness and verify cleanup |
| Parity | Example publication | Explain the example set before docs export without printing example inputs |
| Numbers | Library changes | Bound trusted inspection time and output and reject malformed receipts |
| hug studio team | Native workspace and browser editor | Share inert widgets, review, save, rollback, run and verify both interfaces |

Next native gates include desktop accessibility on each platform,
platform packaging, and replaying the [editor round trip](research/authoring/roundtrip.md) with candidate builds. Require
explicit support before enabling a composition. Keep unsupported pages closed.

[Offline studio pairing](research/studio-pair26.md) and
[worker migration](research/runtime-upgrade.md) have local evidence.
The [SQLite trial](benchmarks/storage_http.md) found a read latency
regression with serialized admission. Retain direct writes.

[Recovery](research/issue-recovery.md), [snapshot comparison](research/legacy-review.md)
and [wheel reproduction](packaging/reproducibility.md) now have local
results. The [board rehearsal](research/usability/board-walkthrough.md)
records how the second, fifth, ninth and tenth changes affect page and
command output.

## Ready to assign

See [core](research/core-readiness.md) and [application](research/application-readiness.md)
reviews for reproductions. Never infer access from a provider count.

1. Extend the [release evidence](research/release-evidence.md) from the local
   protocol 26 kit to repaired wheel and cross-platform artifact identities.
2. Verify exact wheel and upgrade evidence for Windows, Linux and macOS.
   Preserve platform limits in the release checklist.
3. Recheck the WebKit keyboard issue and screen reader behavior.
   Track owner feedback on offline help and follow-up changes.

## Requires owner input

The [owner walkthrough](research/usability/owner.md), manual
screen-reader checks and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
or material spending without authorization. Do not recruit participants.

# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | [Private beta 1](PRIVATE_BETA.md) and M7 | Keep the owner's active pair separate from platform and editor changes |
| Access | Project browser | Verify reviewed module launches and stale refusals across three engines |
| Parity | Inherited layout | Distinguish a folder named project from project-wide preferences |
| Numbers | Native project navigation | Verify duplicate names, separate forms and retained state across workers |
| hug studio team | Both editors | Review scoped layouts, run a selected module and compare with both renderers |

Keep platform, soak, comparative benchmark and release automation work
separate from beta updates. The owner is the only human participant.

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
   protocol 28 kit to repaired wheel and cross-platform artifact identities.
2. Verify exact wheel and upgrade evidence for Windows, Linux and macOS.
   Preserve platform limits in the release checklist.
3. Recheck the WebKit keyboard issue and screen reader behavior.
   Track owner feedback on offline help and follow-up changes.

## Requires owner input

The [owner walkthrough](research/usability/owner.md), manual
screen-reader checks and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
or material spending without authorization. Do not recruit participants.

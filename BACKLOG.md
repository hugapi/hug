# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | Release verification and designer pairing | Check the clean wheel, source distribution and cross-platform matrix. Rehearse the guarded shared form |
| Applications | Shared form field repair | Review every caller and deny opaque usage before changing the helper |
| Source | Worker migration | Rehearse a same-version upgrade, both crossed installations and rollback |
| Storage | Concurrent SQLite adds | Measure a bounded writer queue against unchanged durability and contention controls |
| hug designer team | Separate designer branch | Canvas, keyboard, review, multi-file recovery, editor and local run |

## Ready to assign

See [core](research/core-readiness.md) and [application](research/application-readiness.md)
reviews for reproductions. Never infer access from a provider count.

1. Confirm designer pairing against the protocol 23 wheel and shared table
   catalog. Exercise an existing public inventory and guarded reviewer queue.
2. Verify stricter provider review with legacy snapshots across real apps.
   A matching actor declaration never establishes matching policy.
3. Verify packaging of the latest manual, owner walkthrough and platform
   upgrade paths using artifacts whose source and binary digests match.
4. Investigate the [sustained](benchmarks/sustained.md) SQLite drain cost.
   Do not extend busy waits or weaken durable acknowledgment.
5. Verify exact wheel and upgrade evidence for current Windows, Linux and
   macOS builds. Preserve the platform limits in the release checklist.
6. Recheck the WebKit keyboard issue and screen reader behavior.
   Track owner feedback on offline help and follow-up changes.

## Requires owner input

The [owner walkthrough](research/usability/owner.md), manual
screen-reader checks and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
or material spending without authorization. Do not recruit participants.

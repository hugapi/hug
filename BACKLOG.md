# Hug 3 engineering queue

Current work follows the [Flutter-first acceptance ledger](FLUTTER_FIRST.md).

Start with the [integrated baseline and next three tasks](FOUNDATION.md).

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## Independent execution

The [execution trial](research/execution.md) on codex/execution is ready
for independent use. The integrated engineering assignments are closed.
The one authorized AWS rehearsal is complete and cleaned up. Any new
account work requires new authorization.

Next, review draft HOPE-9999 and resolve compatibility beyond file digests,
deployment races, least-privilege end-user access and per-call attribution.
Keep the destination visible in each renderer. Design explicit durable
state bindings, idempotent effects, separately reviewed HTTP and event
publication, and Studio destination controls before expanding deployment.
Test numbered Lambda invocation in a future authorized account trial.

## Owner trial

The [overnight workshop](examples/workshop/MORNING.md) is ready for independent trial.
[Evidence](research/overnight.md) covers the paired update and rollback.
Keep the existing launcher and project directories stable. The integration,
storage, rules and mobile assignments are complete for this trial.

Next independent work after owner feedback, in order of risk

1. Storage — decide on explicit app schema migrations and export. Test
   indexed day queries and stable multi-page reports during concurrent edits.
2. Application UI — try row-selected corrections with draft comparison.
   Keep the ID, revision, editable fields and write permission explicit.
3. Sharing — design durable submission receipts scoped to member and
   operation, then test interrupted commits and reauthentication. Keep
   external serving disabled pending transport and membership review.
4. Mobile — run the iPhone simulator on macOS and connect the Android
   interpreter experiment to the app sandbox. Stress Linux shutdown
   during held reads before expanding distribution.
5. Studio — teach its source reader bounded annotations and display
   enforcement coverage without calling predicates. Test round trips.

Pause broader milestones for the owner's independent trial. Preserve
[HOPE 330](IMPLEMENTATION_STATUS.md#330--flutter-application-rendering)
follow-ups for installable offline mobile, navigation and editor parity.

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
screen-reader checks and a production deployment assessment remain open.
Keep preparatory work separate from outcomes. No release, public service,
or material spending without authorization. Do not recruit participants.

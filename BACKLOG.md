# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | Resource binding and local page links | Verify stable private IDs on protocol 20 and implement explicit internal links with guarded route checks |
| Applications | Bound actions | Two browsers, delayed results, stale IDs and actors, linked readers with JS on and off |
| Source | Local links | Expose literal link labels and destination spans. Dynamic calls remain opaque |
| Storage | Durable commit costs | Compare journal and lock timings for single and concurrent writers. Preserve full durability |
| hug designer team | Separate designer branch | Canvas, keyboard, review, multi-file recovery, editor and local run |

## Ready to assign

See [core](research/core-readiness.md) and [application](research/application-readiness.md)
reviews for reproductions. Never infer access from a provider count.

1. With hug designer, use the library checkout/return and issue-desk
   fixtures at designer revision 6add892a. Require explicit links and
   review of guarded destinations. Check edits and reject dangling routes.
2. For local images require mounted public paths and explicit alt text.
   No preview fetches, file serving by the editor or inferred publication.
3. Share the keyed inventory or reviewer queue through a component helper.
   Guard the reader separately and reject unsafe reuse. Preserve caller
   identity and public columns. Keep unsupported shapes read-only.
4. Repeat sustained overload with bounded application history. Include
   client misses and real file-backed commits alongside memory controls.
5. Verify exact wheel and upgrade evidence for current Windows, Linux and
   macOS builds. Preserve the platform limits in the release checklist.
6. Recheck the WebKit keyboard issue and independent screen reader review.
   Qualify tooling with real developers using only offline help.

## Requires outside evidence

Real first-exposure sessions, independent comprehension reviews, manual
screen-reader trials and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
external participant invitations or material spending without authorization.

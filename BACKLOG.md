# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | Multipart binding and paired board trials | Bound the full request, isolate raw bytes and verify paired HTML samples |
| Source | File intent | Reject ambiguous annotations and unsupported page placements, keep previews inert |
| Browser | Explicit submit | Verify keyboard selection, corrections, no automatic transfer and no file echo |
| Python | Typed file adapters | Test PNG conversion, denied submissions and unsupported interfaces with the wheel |
| hug designer team | Separate designer branch | Canvas, keyboard, review, multi-file recovery, editor and local run |

## Ready to assign

1. Verify both directions of authoring on shipping, board and tool library.
   Confirm identical behavior with the editor removed. Reject stale input,
   conflicting registrations, lost guards and ambiguous references.
2. Exercise changing and managing pages, including page removal and
   failed multi-file save. Ensure reload sees one complete revision.
3. Check user-selected provider wiring on a protected page with two
   readers. A callable's existing route does not confer access on a new one.
4. Complete paired fragment and write measurements, including independent
   commit counts. Review client dispatch cost and retention before claiming capacity.
5. Check current Windows and macOS builds, free-threaded feasibility and
   wheel verification. Keep release matrix claims tied to specific builds.
6. Verify editor navigation and repairs on stale and unsaved buffers.
   Measure project analysis latency and memory before enabling by default.

## Requires outside evidence

Real first-exposure sessions, independent comprehension reviews, manual
screen-reader trials and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
external participant invitations or material spending without authorization.

# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | M5 / M7 integration | Unbranded app and preview layouts, browser review, release checks and CI |
| Source | M6 HTTP | Verify stalled connection shutdown and build the board comparison |
| Forms | M7 manual and M4 review | Validate archived guides, template diagnostics and example data flow |
| Packaging | M7 release builds | Check hosted targets, cold installation and native build paths |
| GuiBuilder team | Separate designer branch | Visual tools, guarded edits, diff, explicit save and integration exercises |

## Ready to assign

1. **M5 visual review.** Verify shipping, board and CSV drafts through
   the real installed editor. Confirm private names, concurrent changes,
   source preservation, undo and rejection of unsupported edits.
2. **M6 callback cancellation.** Check disconnect and shutdown with a
   partly consumed upload, a stalled stream and nested async providers.
   Verify which phases can still commit and record coordinator deadlines.
3. **M7 documentation.** Validate the offline manual against the release
   archive, including defaults, typed examples, page preview and install
   errors. Find stale statements about local-only tools and optional extras.
4. **M6 performance.** Compare realistic board rendering, persistence
   and pagination with a contemporary stack under equivalent input
   validation and authorization. Report correctness before timings.
5. **M7 review.** Recheck optional dependencies, packaging provenance,
   Windows and macOS CI, no-compiler installs, stale launchers, the native
   extension boundary and any remaining release gates.
6. **M4 data flow.** Check if the storage and provider APIs can simplify
   the examples without obscuring transaction scope or authorization.
   Start with the expense tracker and a second-change exercise.

## Requires outside evidence

Real first-exposure sessions, independent comprehension reviews, manual
screen-reader trials and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
external participant invitations or material spending without authorization.

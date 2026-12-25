# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | M6 observability and integration | Verify browser and wheel changes, add private profile export and measure overhead |
| Source | M6 private proxy lifecycle | Reserve without listening, block pre-ready writes, verify startup and teardown |
| Forms | M7 built site | Check shipped links, bundled assets and anchor targets offline |
| Packaging | M7 release evidence | Repeatable clean installation or upgrade verification with failure tests and artifact identities |

## Ready to assign

1. **Reviewable interface changes.** Use an expense approval rule change
   to test what an offline reviewer can and cannot infer. Check unknown
   policy and output changes, avoid inferring permissions from UI visibility.
2. **M6 sustained memory.** Separate application audit growth from framework
   retention in repeated overload cycles. Check worker high water and RSS
   after idle periods with bounded audit data. Compare before optimizing.
3. **M4 application review.** Rehearse revocation and concurrent changes
   during a write in the protected tracker. Check actor and field visibility
   through each applicable interface. Use fictional identities.
4. **M5 authoring evidence.** Exercise layout changes across multiple apps
   and document friction and round-trip safety before widening editor scope.
5. **M7 platform and dependencies.** Check macOS wheel tags on hosted CI,
   optional image dependency advisories and clean portable builds. Verify
   each release artifact separately.

## Requires outside evidence

Real first-exposure sessions, independent comprehension reviews, manual
screen-reader trials and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
external participant invitations or material spending without authorization.

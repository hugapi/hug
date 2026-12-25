# Hug 3 engineering queue

[Roadmap](ROADMAP.md) defines release gates. [Status](IMPLEMENTATION_STATUS.md)
maps evidence to proposals. This file records independent work in flight
and what to pick up next. Update assignments at handoff. Use one writer per
area. The lead reviews diffs, runs integrated tests and pushes scoped commits.
Keep isolated build directories and environments for parallel verification.

## In flight

| Owner | Area | Acceptance check |
| --- | --- | --- |
| Lead | M6 admission and observability | Saturated and burst comparisons, cancellation and deadline race tests, asset isolation, bounded queue telemetry |
| Source | M2/M3/M5 static type inference and editor | Nullable choices and annotated controls agree across static, hover and live tools without imports |
| Forms | M4/M7 keyboard and error recovery | Real WebKit, Chromium and Firefox tests including failed saves, unrelated focus and no-JS behavior |
| Packaging | M7 release evidence | Repeatable clean installation or upgrade verification with failure tests and artifact identities |

## Ready to assign

1. **Independent proxy lifecycle review.** Review 19b927b3 and the latest
   admission changes together. Check resource lifetimes, stalled clients,
   cancellation and logging against the trusted Unix proxy assumptions.
   Reproduce findings locally. Keep public hosting disabled.
2. **Form field identity.** Reconcile dataclass reset and focus targets in
   Python component declarations and flattened page plans. Verify errors,
   privacy, nested forms and valid submissions on the installed wheel.
3. **Reviewable interface changes.** Use an expense approval rule change
   to test what an offline reviewer can and cannot infer. Check unknown
   policy and output changes, avoid inferring permissions from UI visibility.
4. **M6 telemetry.** Prototype opt-in local aggregate export. No network,
   bodies, parameters or credentials. Test closed sinks, bounded memory
   and timings in disabled, local and export modes. Keep startup separate.
5. **M7 documentation.** Audit the built site from an empty project through
   deployment rehearsal. Check internal links, command examples, offline
   assets and keyboard navigation. Verify the newly added proxy guide.
6. **M6 sustained memory.** Separate application audit growth from framework
   retention in repeated overload cycles. Check worker high water and RSS
   after idle periods with bounded audit data. Compare before optimizing.
7. **M4 application review.** Rehearse revocation and concurrent changes
   during a write in the protected tracker. Check actor and field visibility
   through each applicable interface. Use fictional identities.
8. **M5 authoring evidence.** Exercise layout changes across multiple apps
   and document friction and round-trip safety before widening editor scope.
9. **M7 platform and dependencies.** Check macOS wheel tags on hosted CI,
   optional image dependency advisories and clean portable builds. Verify
   each release artifact separately.

## Requires outside evidence

Real first-exposure sessions, independent comprehension reviews, manual
screen-reader trials and an authorized provider deployment remain open.
Keep preparatory work separate from outcomes. No release, public service,
external participant invitations or material spending without authorization.

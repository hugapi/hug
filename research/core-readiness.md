# Core release review

This review compares [accepted HOPEs 302–308 and 317–324](https://github.com/hugapi/HOPE/tree/3171644bbc6ca99abde1b18ca1b89f3887270e49/all)
with the Hug 3 development tree at `bbd1b247` and the pending editor
overlay. Reproductions used the Linux x86-64 CPython 3.12 wheel with
SHA-256 `bfce82e33e59024e4f1e070ce7f2470c1651ff4e140978e8c33d6bdf4f83a509`.
These are priorities for the [release gates](../ROADMAP.md), not approvals.

## Fixed during review

**Public asset registrations (308, 319).** In the wheel trial, adding
`hug.assets("/assets", directory="assets")` to a typed GET app changed
GET `/assets/site.css` from 404 to 200 while whole-app snapshots were
byte-identical and strict diff exited 0. The revised
[exporter](../python/hug/_snapshot.py) records mount declarations.
[Regression tests](../tests/test_asset_diff.py) check real responses,
changes of root and strict review of incomplete metadata. The comparison
cannot establish that files within a mount stayed unchanged.

## Block broad release claims

1. **Strict review cannot establish access parity (304, 307, 317–319).**
   The [expense regression](../tests/test_review_diff.py) replaces one
   provider and observes 403 become 200 with identical snapshots.
   [Counts](../docs/runtime-diff.md#review-an-approval-change) cannot
   distinguish an identity check from a database dependency. Strict review
   now flags matching nonzero counts as `providers_unknown`. This leaves
   the actual decision to reviewers. Record a reviewable declaration of
   required access where available. Preserve direct denial tests for both the
   original and edited actions. The [UI registration](../python/hug/_registry.py)
   accepts presentation settings only. Demonstrate protected GET and POST
   with a revoked session before promising that capability for standalone
   forms. The [tracker](../examples/issues/) exercises a composed page.
2. **Reload guarantees differ by OS (302, 320, 321).** The
   [Unix handoff](../ARCHITECTURE.md#development-worker-handoff)
   retains a listener. Windows rebinds the port. Run the currently
   [Unix-only tests](../tests/test_reload.py) against a Windows handoff,
   including imports interrupted by a second save, refused requests and
   a slow write. Require one durable outcome per ticket and zero replay.
   Until then bound availability claims by OS.

## Close before calling the experience complete

- **Discovery and plans (303–306, 317, 324).** A local dataclass
  `Parcel` containing `Address.zip_code` yielded one unresolved
  `parcel` input in static docs and `parcel.address.zip_code` in runtime
  inspection. `hug list --json` listed only the function. Explain public
  class declarations separately from runnable targets. Carry resolvable
  [record paths](../docs/records.md#reset-one-field-on-a-page) through
  source inspection, docs and reset suggestions without importing code.
  Keep [open-buffer navigation](../docs/editor.md#scope-and-memory)
  experimental until there is user demand and timing evidence for edits
  with multiple dependents. Extend the [warm plan counters](../tests/test_page_plans.py)
  to source reads and router construction across a reload.
- **Routing diagnostics (308, 318).** A literal
  `@hug.page('/hello/{person}')` with `person: str` passed strict source
  check. Runtime check returned the generic `HUG-PLAN-001`. Share the
  [address rules](../docs/routes.md) with diagnostics. Report unsupported
  syntax at the decorator, and resolve the requested path binding contract
  alongside the [tested query behavior](../tests/test_website.py).
- **Recovery and parity (305, 307, 320).** The
  [WebKit reproduction](webkit-fragments.md) still needs a keyboard
  workaround after a no-script error link. Verify real assistive technology
  before promising equivalent recovery. [Fixture checks](../docs/fixtures.md)
  cover opted-in adapters independently. Add one maintained matrix tying
  schema-derived negatives to expected errors, zero invocation and the
  resulting public bytes, including a renamed field on a paged record.
- **Distribution and scripts (321, 322).** Repeat the
  [manual trial](../packaging/manual.md) and [upgrade checks](../packaging/upgrade.md)
  on the exact candidate per supported platform. Run
  [missing requirements](../tests/test_requirements.py) and the
  [prepared image example](../tests/test_utilities.py) on that artifact.
  Record skipped extras and revisit the [optional Pillow finding](../packaging/python-audit.md).
- **Capacity and telemetry (302, 323).** The
  [overload sample](../benchmarks/overload.md#shared-workstation-sample)
  shows rising resident memory. Repeat longer with bounded application
  history, matched asset and write traffic, cleanup counts and rejection
  denominators. Pair with [local export overhead](../benchmarks/profile.md#local-jsonl-export)
  on the candidate. Report callback time separately from application time.

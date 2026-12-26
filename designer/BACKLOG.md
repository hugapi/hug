# Work queue

[Private beta 1 trials](research/acceptance/private-beta.md) take priority before broader
production checks. The framework tracks shared acceptance in `PRIVATE_BETA.md`.

See [status](IMPLEMENTATION_STATUS.md) for tested scope. The editor team
owns the local tool. Changes to runtime behavior or static semantics go
through the [hug integration agreement](INTEGRATION.md).

## Immediate beta walkthrough

- Keep the two ordinary shipping functions visible together on both surfaces.
  Check independent inputs, errors, results and keyboard focus through reflow.
- Verify an import sentinel and name collisions in a deep project. Check the
  same scope, field and result across both editors after a reviewed override,
  insertion, conflict, undo and reset. Test both running apps independently.
- Track limitations of eager source indexing separately from lazy form opening.

## Next integration

| Owner | Deliverable | Evidence to collect |
| --- | --- | --- |
| hug authoring | Provider-aware editing, signature checks, reusable components and semantic styling | Denial on identity change, stale actions, unsupported bodies and component preservation |
| Editor | Extend display and shared table sections to keyed actions and verify keyboard navigation | Verified keys, independent refreshes and focus, no handler activity or inferred access |
| Storage | Extend verified inverses across multiple modules and source edits | Concurrent writers, changed source and companion, link substitution, interrupted install and recovery |
| Examples | Verify selected interface checks on all supported systems and align regression capture across hosts | Named and explicit cases, unseen data, stale review, adapter failure, reset and replay |
| Workflow | Exercise editor jumps and live synchronization with more complex changes | Trusted editor setup, failed starts, stale signatures, multi-window reconciliation |
| Acceptance | Build and maintain applications through the editor and compare with code | Traceable tasks, private fields, invalid data, onboarding, rollback and independent use |
| Integration | Compatible builds and browser coverage | Repeat on aligned revisions and independent OS runners, record accessibility failures |

## Editing, usability and reliability

- Identify authored interfaces for CLI-only and registered functions.
  Separate a synthetic temporary form from runtime eligibility. Show
  unresolved imports and missing data dependencies without guessing.
- Exercise the saved and draft clipboards and canvas moves with long
  names, deep trees, offscreen destinations and touch input. Check
  keyboard focus and screen reader announcements.
- Handle renames, newly added and deleted functions, multiple editors,
  dropped sessions and reordered components. Compare draft, disk and base.
  Keep unsupported Python and comments intact. Evaluate local crash
  recovery without storing sample or secret data in a browser.
- Compare synthetic examples with the live app. Verify actual focus,
  announcements and recovery separately.
- Extend site navigation and theming to more layouts and role-specific designs. Keep apps free
  of framework branding. Demonstrate a realistic custom component through
  trusted metadata with no project imports during discovery.
- Audit path, input size, ambiguous encoding, review disclosure, stale
  preview races, keyboard and screen reader behavior. Test cross-platform
  storage, unusual permissions, clean removal and genuine cross-version upgrades.

## Acceptance backlog

| Application | Remaining challenge |
| --- | --- |
| Shipping | Repeat cold install and round trip on each supported platform. |
| CSV | Test how the owner interprets transformation choices, invalid content and result presentation after the [scripted conversion](research/acceptance/converters.md). |
| Images | Check the [file picker](research/acceptance/png-picker.md) and synthetic result guidance with the owner. |
| Expenses | Review the [receipt-reference workflow](research/acceptance/expense-sessions.md) with the owner, including how to reconcile a forgotten reference. |
| Blog | Repeat the [journal redesign](research/acceptance/blog.md) with the owner and assistive technology. |
| Board | Repeat the [two-engine board](research/acceptance/board-watch.md) with the owner and assess maintenance changes. |
| Issue tracker | Extend the [two-role rehearsal](research/acceptance/triage.md) to an owner walkthrough. |
| Tool library | Assess the [nested handover and live shelf](research/acceptance/lending_handover.md) with the owner. Check snapshot freshness and multi-host behavior. |

Reserve machine time for [benchmarks](BENCHMARKS.md). Evaluate cold and
warm launch, memory, hundreds and thousands of controls, sustained edits,
external file churn, long sessions, matched code and visual tasks and
changes 2, 5 and 10. Separate scripted rehearsals, agent attempts, aided and
unaided owner attempts. Record failures. Any live deployment or publication
requires separate approval.

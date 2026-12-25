# Work queue

See [status](IMPLEMENTATION_STATUS.md) for tested scope. The editor team
owns the local tool. Changes to runtime behavior or static semantics go
through the [Hug integration agreement](INTEGRATION.md).

## Next integration

| Owner | Deliverable | Evidence to collect |
| --- | --- | --- |
| Hug authoring | Provider-aware editing, signature checks, reusable components and semantic styling | Denial on identity change, stale actions, unsupported bodies and component preservation |
| Editor | Typed function creation, suggest layouts, expose relationship information and review authority | Empty directory, ordinary functions, no inferred registration or access |
| Storage | Extend verified inverses across multiple modules and source edits | Concurrent writers, changed source and companion, link substitution, interrupted install and recovery |
| Workflow | Exercise editor jumps and live synchronization with more complex changes | Trusted editor setup, failed starts, stale signatures, multi-window reconciliation |
| Acceptance | Build and maintain applications through the editor and compare with code | Traceable tasks, private fields, invalid data, onboarding, rollback and independent use |
| Integration | Compatible builds and browser coverage | Repeat on aligned revisions and independent OS runners, record accessibility failures |

## Editing, usability and reliability

- Identify authored interfaces for CLI-only and registered functions.
  Separate a synthetic temporary form from runtime eligibility. Show
  unresolved imports and missing data dependencies without guessing.
- Extend sibling moves to safe reparenting. Add internal copy and paste,
  responsive insertion targets, search, navigation, per-command shortcuts,
  focus after edits and keyboard equivalents. Test long names and deep trees.
- Handle renames, newly added and deleted functions, multiple editors,
  dropped sessions and reordered components. Compare draft, disk and base.
  Keep unsupported Python and comments intact. Evaluate local crash
  recovery without storing sample or secret data in a browser.
- Add synthetic loading, long-content, empty, invalid, denied and failed
  states with explicit fixtures. Verify actual focus and recovery separately.
- Build site navigation, shared sections, semantic typography, colors,
  contrast, spacing and themes against shared Hug support. Keep apps free
  of framework branding. Demonstrate a realistic custom component through
  trusted metadata with no project imports during discovery.
- Audit path, input size, ambiguous encoding, review disclosure, stale
  preview races, keyboard and screen reader behavior. Test cross-platform
  storage, unusual permissions, clean removal and genuine cross-version upgrades.

## Acceptance backlog

| Application | Remaining challenge |
| --- | --- |
| Shipping | Repeat cold install and round trip on each supported platform. |
| CSV | Confirm transformation choices, invalid content recovery and result presentation. |
| Images | Demonstrate appropriate input and result previews without accessing private files. |
| Expenses | Check categorization, approvals, totals, filtering and transaction failures. |
| Blog | Author pages, navigation, shared content, a theme and a subsequent redesign. |
| Board | Create from an empty project. Verify two-session updates, pagination, validation, focus, reset and restart. |
| Issue tracker | Exercise unauthorized reads, role changes, private output, stale edits and status transitions. |
| Tool library | Compose and reuse the desk note, verify nested dependencies and stale return recovery. |

Reserve machine time for [benchmarks](BENCHMARKS.md). Evaluate cold and
warm launch, memory, hundreds and thousands of controls, sustained edits,
external file churn, long sessions, matched code and visual tasks and
changes 2, 5 and 10. Separate scripted rehearsals, agent attempts, aided and
unaided participants. Record failures. Any live deployment or publication
requires separate approval.

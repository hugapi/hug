# Work queue

See [status](IMPLEMENTATION_STATUS.md) for tested scope. The editor team
owns the local tool. Changes to runtime behavior or static semantics go
through the [Hug integration agreement](INTEGRATION.md).

## Next integration

| Owner | Deliverable | Evidence to collect |
| --- | --- | --- |
| Hug authoring | Pure typed plan for a new page, deterministic Python, reviewed surface facts and proposals, typed stubs | Same-folder import, name collision, missing provider, invalid route and unsupported expression |
| Editor | Project browser, searchable component list, keyboard and drag composition of a new page, review and explicit save | Existing ordinary function, board from independent actions and readers, no implicit registration or execution |
| Storage | Prevent new-file clobber, guard dependencies and grouped writes, support undo and recovery | Concurrent writers, changed source and companion, link substitution, interrupted install and recovery |
| Workflow | Jump to an editor, deliberate trusted run, stop and reload with error states | Non-executing open, explicit confirmation on import, refusal on changed files, stale process shutdown |
| Acceptance | Real utilities and two-desk library, then blog and authenticated issue tracker | Installed pairs, private fields, invalid data, rollback and maintenance outside the designer |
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

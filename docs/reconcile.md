# Find pages affected by a Python signature change

Suppose the board's `create_post(email, text)` starts taking
`create_post(email, body)`. The composer still clears and focuses
`text` after submission. The old layout was valid, but the new one
cannot safely be edited from inferred controls.

An editor can review this change using two complete in-memory snapshots.
Pass `hug_author::reconcile(&before, &after)` the original and proposed
`Workspace` maps. Each maps a standalone file name such as `board.py` to
its UTF-8 source. Keep both the importing page and the function module
in each snapshot. No files are read or written and no Python runs.

For the board example, the report flags four impacts on the `home` page.

| Input | Impact | What to review |
| --- | --- | --- |
| `body` | `added` | Is this required input intended for the composer? |
| `text` | `removed` | Did its meaning or visibility change? |
| `text` | `stale_clear` | Which fields should reset on success? |
| `text` | `stale_focus` | Where should keyboard focus move? |

The developer decides whether the two names refer to the same concept.
Review the source diff, update each affected option deliberately, then
check the page again with `hug_source::pages_in_workspace`. Keep a stale
layout read-only. Verify input preservation and focus with a real
submission in a trusted test environment.

## Reading the report

`Report.impacts` contains the page file, page name, target function,
public input and a typed `ImpactKind`. Missing names mean the evidence
was insufficient at that level. For an unsupported path the label is
empty. The serialized `kind` uses snake case. An addition includes
`required`, and `control_changed` includes the previous and current
control names as `before` and `after`. Other changes include
`became_required`, `became_optional`, `type_changed` and
`choices_changed`. Choice values, defaults, docstrings and raw source
diagnostics stay out of the report.

The comparison starts from existing literal forms and tables, including
a direct `from board import create_post` in a sibling file. It uses the
original layout to recognize reset and focus targets. A `review` item
can mean an opaque control, invalid syntax, an ambiguous or missing
declaration, or a simultaneous change to the page or its surrounding
module. Inspect those cases in Python. This first version works with
standalone modules using portable ASCII file names.

New pages, default values, output schema, read effects, authorization
and private dependencies all need separate review. An empty result
cannot establish behavioral equivalence. Run
`cargo test -p hug-author --test reconcile` for the source-only fixtures.

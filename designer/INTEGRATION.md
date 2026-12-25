# GuiBuilder and Hug

[Hug 3 schedule](../ROADMAP.md) · [Pinned proposals](https://github.com/hugapi/HOPE/tree/2cddfd3db087cd3232e805d48390c0f3b69cfc7b/all) · [Evidence](IMPLEMENTATION_STATUS.md)

## Agreed on 25 December 2026

Timothy commissioned GuiBuilder as an optional first-class product. Hug owns
HOPE 300 and 313 revisions, discovery, signatures, application descriptions,
components, rendering, validation, runtime policy, diagnostics and the public
CLI. GuiBuilder owns this directory, the separate distribution, editor,
review, undo and conflict-checked presentation writes. Coordinate changes in
the two development threads and update this log at each integration.
Development branches are `codex/hug-3` and `codex/hug-3-designer`. Compare
committed revisions. Do not copy changes out of another checkout.

| Boundary | Agreement | Evidence needed |
| --- | --- | --- |
| Launcher | Hug resolves the target. Invoke the selected interpreter with `-I -m hug_designer --source ABSOLUTE_PY_FILE --function NAME --hug ABSOLUTE_HUG_CLI [--no-open]`. For a directory or empty invocation replace source and function with `--project ABSOLUTE_DIRECTORY`. | Test missing and installed optional package, namesakes and local shadow packages. |
| Static input | Use hug-source public symbols, never import to infer, never execute to preview. | Project, single target, import marker, private names, stale source. |
| Form | Hug owns hug-render preview feature. Call preview::candidate on the full proposed TOML, preview::render for inert HTML and describe_presentation for value origins. | Compare with `hug ui --preview`, `hug inspect --presentation --json` and trusted `hug ui` after explicit save. |
| Disk | Beside a selected source only, at most 64 KiB UTF-8. Preserve comments and unrelated functions. The editor can change button, order, label and hint on a temporary form. | Refuse stale source, stale TOML and unsafe files. Delete overrides and check original behavior. |
| Application | A temporary form says nothing about registered page layouts or permissions. Future composition must use Hug component semantics. | Agree on a source representation and inert component preview before shipping application edits. |

## Revision ledger

- Base `5935a8c78b571789f0d8b7a9d6bfefdc3ce18347` with HOPE
  `2cddfd3db087cd3232e805d48390c0f3b69cfc7b` has read-only presentation
  inspection and preview. Neither the launch hook nor in-memory preview API
  is in this commit. This is a baseline for comparison.

## Repeat for each integration

1. Read Hug's roadmap, status, current pin and relevant proposals. Review
   the diff in the shared crates and launcher. Agree on changes before use.
2. Build both wheels from the same checkout in separate target directories.
   Recreate a clean environment and run the installed tests outside the tree.
3. Compare the shipping fixture before and after save, reopen and removal.
   Rehearse the board and other applications whenever component behavior changes.
4. Record the Git revisions, build identities, platform, skipped checks and
   failures. Send actionable gaps to the owner. Retest after integration.

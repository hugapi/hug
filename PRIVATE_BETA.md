# hug 3 private beta 1

The Linux owner preview opens in your own copy of shipping. Run
`~/Projects/hug-beta/start` in a terminal, read file.py, then try each command separately.

```bash
hug run calculate_shipping 10
hug ui calculate_shipping
hug web calculate_shipping
hug design calculate_shipping
hug design --web calculate_shipping
```

Try 10 with International off and on for 12.5 and 45. Close each window
or press Ctrl+C to stop a server. In either editor review the diff before
saving. Opening source uses VS Code if available and no override is configured.

Use Tab to complete `hug run calc`. Type `hug-guide` to repeat the guide.
Your files live in `~/Projects/hug-beta/projects`. Try `cd ../blank` then
`hug design .` to start fresh. Siblings include express, board, library
and quotes. In quotes try `hug test quote_shipping --example International`.
Only execute trusted projects. Use fictional data.

## Change versions

- `~/Projects/hug-beta/start status` shows the active, previous and staged versions.
- `~/Projects/hug-beta/start update` installs the latest locally staged pair offline.
- `~/Projects/hug-beta/start rollback` retests and restores the previous install.

Reopen the launcher to switch. Existing terminals keep their packages.
The updater checks four wheel hashes, installs into a separate directory,
verifies dependencies and protocol, runs both quotes and checks both editor
previews before switching. Projects stay separate. Deleted samples stay deleted.
Older environments remain on disk for open sessions.

## Shared acceptance checklist

[Verified pair](research/release-evidence.md) uses core 1b32536c and
studio 3622566d, protocol 28. Individual trials below identify earlier
preview builds where applicable. Automated checks are separate from Timothy's trial.

- [x] Fresh install, interactive completion, editable samples and blank project.
- [x] Update from studio 10f314f9, rollback and switch forward. Preserve edits
  and a running process during a failed update in a disposable copy.
- [x] Launch both app surfaces from both studio hosts. Verify shipping prices.
- [x] Verify [board edits and validation](research/beta-apps.md), including
  persistence, focus and pagination. The guarded library exercise separately
  verified denial and session expiry.
- [x] Exercise [four standard library calls](research/beta-libraries.md), static
  browsing, explicit trust and generated application reuse. Numeric sequences
  still need an adapter. Both pickers now explain scalar inputs.
- [x] Start blank, create typed functions and pages, review both files and
  reopen. Implement a placeholder and verify the new 20.5 quote.
- [x] Drag components, jump to source with Vim, see changes, wire a form to a table and change site styling.
  Review Python, save, reopen and verify exact undo and conflict recovery.
  Studio 3622566d fixed the narrow-window first-save Run failure.
- [x] Check [named quotes](research/beta-quotes.md) against a deliberate mismatch,
  including stale review refusal, explicit disclosure and recovery.
- [x] Confirm inert example loads and reviewed regression capture in both editors.
- [ ] Record owner feedback separately. No external recruitment.

See [studio acceptance notes](https://github.com/hugapi/hug/blob/608a9ef8/designer/research/acceptance/private-beta.md)
for the editor revisions. In the browser example editor an empty string
and the literal string “(empty text)” can have identical labels.
Use the native editor for this case. The [production gates](ROADMAP.md) remain open.

## Maintainer handoff

Use trusted local receipts. A hash alone cannot authenticate the report.
For the [candidate check](packaging/candidate.md) supply both
`--core-commit` and `--studio-commit`. Use an older protocol of the same
release for `--previous`. Put each verified pair in its own wheelhouse
because builds may have identical filenames.
For a new directory only, pass --init once. Stage later pairs with

```bash
python3.12 -IB tools/beta/stage.py ~/Projects/hug-beta REPORT WHEELHOUSE QT_WHEELS
```

Launcher and smoke scripts are installed once. Version pin or launcher changes
need a separate migration. See tools/beta/rehearse.py for disposable tests.
Use `~/Projects/hug-beta/start hug ...` or `~/Projects/hug-beta/start python ...`
from scratch directories for automation. Never test against owner edits.

## Adaptive apps · HOPE 329

The first owner walkthrough added a second function to shipping. Keep
personal copies untouched. Check the candidate on a disposable copy.

The [nested project update](research/beta-adaptive.md) pairs core ab02a697
and studio 7ff84c12. It includes the single-module exercise, browsing one
level at a time and inherited layout preferences. Check
`~/Projects/hug-beta/start status` to distinguish the available update from
your active install. Project-wide search and named groups are under test.

- Open `hug ui .` and `hug web .` in a trusted directory with one module.
  Calculate 10 → 12.5, then add 12 + 8 → 20. Turn on International and
  check 45 with the sum still present. Resize with a draft in progress.
- Repeat after reordering in both studio hosts. Check the exact TOML diff,
  conflict handling, undo, reset and a newly added function.
- Check nested search and switching with colliding names, an import
  sentinel and a protected page before signing off the broader milestone.

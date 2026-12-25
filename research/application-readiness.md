# Application release review

Reviewed the [accepted HOPEs](https://github.com/hugapi/HOPE/tree/3171644bbc6ca99abde1b18ca1b89f3887270e49/all)
against core `bbd1b247`, pending SQLite integrity fixes and
[designer 5e3f4d62](https://github.com/hugapi/hug/blob/5e3f4d621de20d761e7029dc076dc67991e1a14f/designer/IMPLEMENTATION_STATUS.md).
The board is ready for controlled local trials. Prioritize these checks before
recommending production use.

## Protect application data

1. **Clear stale rows on page denial (309, 310).** Reproduced on Chromium.
   Use the [protected page fixture](../browser_tests/test_revocation.py)
   with two `entries` tables keyed `main` and `other`, no polling. Touch
   `revoked` and activate the first Refresh. The fragment returned 403.
   The second table still showed Ada's restricted note. The read log held
   just the two initial reads. This was stale display of previously authorized
   content. A second trial numbered the reads and held the third response
   until after denial. The other table then displayed row 3.
   [The updated client](../crates/hug-render/src/components.js) clears
   every table on 401 or 403 because page and reader denials look identical.
   A missing placement (404) clears just that table. Five checks passed
   in each of Chromium, Firefox and WebKit with a locally rebuilt native
   extension, including a delayed response, stopped polling and continued
   typing in a sibling draft. Repeat with the final wheel.
2. **Interrupt a real deployment rehearsal (312, 316).** The [proxy
   exercise](../docs/proxy.md) covers orderly restart and recovery to a
   snapshot. An ignored SQLite insert previously redirected to success
   without storing a row. With the candidate fix, [HTTP](../tests/test_board_integrity.py)
   and [browser checks](../browser_tests/test_board_storage.py) showed failure,
   a retained draft and a successful explicit retry across Chromium, Firefox
   and WebKit, with scripts on and off. Next kill the worker during writes
   behind the local proxy. Reopen the database, reconcile acknowledged and
   uncertain posts separately, reject old sessions and check private fields.
   Document how to check an uncertain outcome before retrying.
3. **Rehearse recovery on one wheel pair (313, 325).** [History
   checks](https://github.com/hugapi/hug/blob/5e3f4d621de20d761e7029dc076dc67991e1a14f/designer/docs/history.md)
   establish local restart behavior with limits on external callers. Create
   a protected board from functions, then add a typed stub from the canvas.
   Interrupt a multi-file edit while an independent development server watches.
   Require zero mixed revisions served, review recovery after reopening and
   reject undo after an intervening provider edit. Run the saved application
   without designer. Record both wheel hashes on each supported platform.

## Qualify user experience and performance claims

- **Keyboard and speech (311).** [Linux WebKit](webkit-fragments.md) can
  focus a native error target yet drop subsequent typing. Test on desktop
  Safari before generalizing. Follow the [manual checks](../docs/accessibility.md)
  with a screen reader. Verify the correction is spoken, success is heard
  once and typing survives a refresh.
- **Offline development (314, 316, 325).** I renamed `international` to
  `overseas` in a temporary shipping function. After rebuilding, search,
  reference and actual CLI help agreed on the new flag and dropped the old
  one. Extend the [rename test](../tests/test_docs.py) to compare live help.
  Run the [unaided study](usability/README.md) separately from a tutorial.
  Measure first success, later changes, recovery and whether reviewers spot
  permission changes. Separate installation and deployment clocks.
- **Write capacity (315).** The [HTML trial](../benchmarks/board_html.md)
  scheduled writes 20 ms apart. None overlapped. Increase offered load on
  a dedicated runner until overlap is observed. Record client headroom,
  queue delay, tail latency, refusals and committed rows for each candidate.

The original reproduction, storage and documentation checks used Linux x86-64, CPython 3.12 and wheel SHA-256
`0e54dfe8d0dec5a36ce3ea67dc1240d82a30b09ad005ab10e44929d3e486c7b0`.

# Editing and reopening a signed-in workshop

Use the [installed exercise](rehearse_workshop_studio.py) with two disposable
Linux environments. Install matching hug and hug-flutter wheels in both, and
hug-studio only in the editor environment. Run from the checkout matching
the application wheel. The test driver needs Playwright and a local Chromium
executable. Use an isolated home and a loopback-only network namespace.

```sh
python -IB research/rehearse_workshop_studio.py \
    --editor "$EDITOR_ENV" --app "$APP_ENV" --chromium "$CHROME"
```

The driver copies [the fictional workshop](../examples/workshop_team/app.py)
to temporary storage. It generates fresh codes for Jo and Kim and supplies
them only to the independent worker. Keep assertions enabled. Diagnostics
intentionally omit browser traces, URLs and request bodies.

## Observations

On Linux with Chrome 159.0.8154.58 and Playwright 1.66.1, a loopback-only
rehearsal passed with the archived example from `39a8e1c2` and studio
`82ecd6c1` (Flutter client `ac3ff74c`). The newer example using
`get_many` needs a matching newer core.

| Wheel | SHA-256 |
| --- | --- |
| hug | `a4b7e95536eb7e2054f7516fae75e3f9219ec1a87adf04b002461377b3649e90` |
| hug-flutter | `d264419eaa584dbc13d362c18999210206eb30244bdd7fa9f12269fc105c1683` |
| hug-studio | `c13f06d18dc2222265ea01bcd737bd57d0da699ebd8d3f1d0b1d5e1b56048b47` |

1. In browser studio, move Completed above Started and set four rows per
   page. Review identifies the actor provider. Save needs explicit
   acknowledgement and the reviewed digest. Before that, the project stays
   untouched. After save, only column order and page size differ in the
   Python syntax tree.
2. Close studio. The standalone app refuses the pre-edit review. Replacing
   the provider body invalidates a fresh review. Neither refusal creates a
   database. Restoring the reviewed bytes restores eligibility.
3. Sign in from separate 360 and 390 pixel browser contexts. The
   [two-member exercise](../flutter/test_workshop_team_live.py) checks
   filtered reads, a required handoff note, a concurrent stale correction,
   lost acknowledgement without write replay, reconnect and revocation.
   Stop the process, restart it and sign in again. The reordered table
   reports entry 2 at revision 3 with Jo's correction and the note Complete.
4. In another empty directory reopen the edited page in studio. Cancel Run.
   Changing the source or adding layout settings after review independently
   blocks approval. A fresh approval opens Sign in without revealing the
   protected page. Stop the managed child in studio.

The managed launch checks the sign-in boundary. Only the independent app
receives member codes. This exercise covers browser studio and browser
apps on one machine. It does not establish physical mobile or desktop
host behavior, deployment readiness or the safety of an arbitrary project.

## Peer notifications

The fixture at `ac5a5e26` adds `notify_peers="workshop"`. With editor
`ba02888c` (wheel digest prefix `e3f3b1831848`) on core `7b28f852`,
the same reviewed table edit preserved the notification channel and
actor declaration. Fresh launch, cancellation, stale Python and stale
layout checks passed. The independent [app-only installation](workshop-webkit.md)
at `cb824664` ran the saved page including the peer notification checks,
concurrent corrections, revocation and restart.
The same editor also passed the exercise with the `c87dadb7` example
using `item.row` and the app-only installation from `ac5a5e26`.

## Installed progression on 27 December

The [automated exercise](rehearse_workshop_studio.py) passed with core
`a1de8d6c` and studio `f1df39b8` in isolated Chromium. Earlier runs copied
the completed project. This run began in an empty directory, called a
plain function, then accepted a record into a list. It assembled the
remaining stages from the shipped workshop source, checking linked
collections, business rules and a protected page separately. Only the
Python file existed before studio opened it.

Studio changed the column order and page size. Stale source and provider
approvals failed before storage opened. The standalone app handled
concurrent corrections, revocation and reconnect. Managed Run refused
changes to either the source or layout until a fresh review. Adding
`Polish` to the task choices changed the review revision. After another
launch the completed entry still had ID 2 and revision 3. This checks
the scripted progression and persistence. It does not measure how long
a developer takes to discover the workflow.

# Watching a shared workshop across tabs

Use the [watch rehearsal](rehearse_workshop_watch.py) with a matching
app-only installation, the [signed-in team fixture](../examples/workshop_team/app.py)
and Playwright's cached browsers. Run in a private Linux namespace with
loopback only. Each attempt creates a disposable database, random sign-in
codes and separate browser contexts for the fictional workshop members.

```sh
for engine in webkit firefox chromium; do
    python -IB research/rehearse_workshop_watch.py --app "$APP_ENV" --engine "$engine"
done
```

Expect at least one 20-second server wait. The clients send just the
table IDs, operation and current session access in the wait request.
Keep assertions on. No authentication values belong in diagnostics.

## Background renewal

The installed `ac5a5e26` browser client sent another wait after a hidden
tab's pending wait expired in both WebKit and Firefox. A hidden tab can
retain a visible widget subtree, so relying only on Flutter's
`TickerMode` left that case uncovered.

[The lifecycle listener](../flutter/lib/change_watch.dart) allows the
in-flight request to finish. A denial must still end access. While hidden,
paused or detached the client suppresses renewals. Visible but inactive
windows can remain side by side. Showing the tab can start one new wait.
The separate check on resume still asks for changes without reading rows.
Unsubscribing suppresses late notices. Signing out or disposing the page
releases the listener. The [widget tests](../flutter/test/watch_test.dart)
also check overlapping lifecycle signals, a late negative check after a
positive notice and a pending reply after sign-out.

## Browser evidence

On Linux the tests paired the `ac5a5e26` app-only wheels with a disposable
release build of the matching Flutter web client plus the `109969d1`
watch fix and the `c87dadb7` example. WebKit 27.2, Firefox 162.0.1 and
Chromium 161.0.8219.4 passed with two 360 × 680 views each.

- Both sessions watched the same table. Jo's foreground wait renewed.
  Kim's expired while hidden without renewal. Returning showed a notice
  and preserved the unsent title and input focus. No automatic row read
  replaced the old snapshot. Refresh loaded the new entry.
- Dropping the next wait paused live notices. Dropping the explicit
  change check surfaced the connection warning. Another save was blocked.
  Reconnection sent only the probe and session access, preserving the draft.
- An update arriving after unsubscribe left the old rows and draft intact.
  After refresh, Kim subscribed again and closed that tab with a pending
  wait. A fresh session could still participate. Revocation ended Jo's
  session and removed the draft. Kim retained access and signed out.
- The test observes the closed tab's peers. It makes no timing claim
  about release of the closed tab's server slot.

The initial subscription uses a touch gesture. Other actions use Flutter's
semantic controls and keyboard events. Headless browsers kept both tabs
visible, so the rehearsal sends synthetic blur, visibility and focus
events with real timers and HTTP requests. Network failures are injected
at the request boundary. This is not a test of OS suspension, actual
mobile radio behavior, physical phones or background notifications.

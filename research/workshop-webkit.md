# First keystroke and two-client workshop

[The installed browser rehearsal](rehearse_workshop_webkit.py) pairs a
touch-enabled browser with an independent Linux Chrome session. In an
isolated Linux namespace with only loopback available, install the matching
hug and hug-flutter wheels in an empty app environment. The driver needs
Playwright, its cached browsers and a Chrome executable. Use the matching
framework checkout for the fictional workshop.

```sh
for engine in webkit chromium firefox; do
    python -IB research/rehearse_workshop_webkit.py \
        --app "$APP_ENV" --chromium "$CHROME" --engine "$engine"
done
```

Add `--focus-only --repeat 5` for rapid editable focus, Tab, Shift+Tab,
Escape and closing during traversal. Every round starts a fresh worker
and uses disposable codes. Leave assertions on. No physical device, LAN
connection or external site is needed.

## Why the timing matters

On `0090e687`, immediate typing after a touch could turn Cabinet into
abinet. Browser focus and the first input event arrived before Flutter's
editor had attached to its accessibility input. Inspection of event
timings and text lengths showed the first character arriving and then being
cleared. Ten rapid WebKit trials reproduced this ten times. A timer-based
frame helped WebKit but still lost the first keystroke in ten Chromium trials.

[The web entry point](../flutter/lib/main.dart) now lets focus notifications
finish and advances a pending frame in a microtask. It checks that the
app is resumed, the scheduler idle and the same mounted editor still
focused and writable. The begin/draw pair runs together, with the previous
animation time. This can cost an extra frame on editable focus. There is
no per-keystroke work, text capture or replay. Recheck these scheduler
assumptions on Flutter upgrades. Native apps do not install this listener.

## Installed evidence

The Linux archive `cb824664` produced these wheels.

| Wheel | SHA-256 |
| --- | --- |
| hug | `391e444f3c2443fb51db9ac755ae17a934757a9d42477190ae9e3d1d61cf4425` |
| hug-flutter | `db17077440e395a5a9e05ad0deea6f63073b9f3b40667bce034bf6e1e9b977c4` |

The installed run passed all three browser pairs and five focus-only
rounds per engine. One early run tried opening the task selector before
the project picker finished closing. The driver now waits for the
picker to disappear and each selection to appear before continuing.
With the notification-enabled example at `ac5a5e26`, all three pairs
also received a peer change notice without replacing the snapshot or
resubmitting the project form. Refresh then revealed the new row.

Keep the source and app versions aligned. The newer `item.row` example
at `c87dadb7` needs a newer app installation. Running it against
`cb824664` saved the entry but the table reader failed on refresh.
The same `c87dadb7` example passed all three pairs including the manual
change check, stale correction refusal and reconnect against the
`ac5a5e26` wheels (hug digest prefix `d7ca08f2b62b`, hug-flutter
`c64cd44dfcdc`). This exercise did not turn on continuous watching.

Playwright 1.66.1 used its iPhone 13 descriptor in Linux WebKit 27.2
(390 × 844 screen, 390 × 664 browser viewport, scale 3). Chromium
161.0.8219.4 and Firefox 162.0.1 used matching narrow touch viewports
with their own user agents. Firefox does not support the mobile viewport
flag. Desktop Chrome 159.0.8154.58 was the second identity.

The phone-sized session requires browser-trusted touch events, uses
keyboard traversal to reach offscreen controls, signs in with Enter and
starts typing the project title as soon as the browser reports focus.
Rapid traversal can leave focus on the Flutter view in WebKit or Chromium,
and on the input in Firefox. Returning to the field must preserve the
entire title. The exercise resizes to 664 × 390 and back before tapping
Create Project. It then checks a concurrent stale correction, drops the
response to a committed correction, checks for a blocked second write
and verifies revision 3 on both clients after reconnect. The desktop
peer uses the existing browser exercise's semantic action helper.

A separate [Linux desktop rehearsal](../flutter/native_smoke.py) in an
isolated KWin session checked AT-SPI focus for loaded inputs, selected
rows and validation, refocus after saving a board post, stale drafts,
polling and closing during a read. The native driver sets text through
AT-SPI. It does not simulate hardware keystrokes.

These checks establish neither physical iPhone operation nor VoiceOver
support. The soft keyboard, browser chrome, swipe scrolling and real radio
interruptions remain untested.

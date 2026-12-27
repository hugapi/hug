# Flutter-first migration

See [HOPE 330](https://github.com/hugapi/HOPE/blob/91f2d53359981499ec94f373adb420fbaa75c125/all/HOPE-330--Flutter-Application-Rendering.md).
Development branch `codex/hug-3`. Baseline 99f075f9. Linux private beta,
protocol 28. Open `~/Projects/hug-beta/start` and try each command separately.

```bash
hug ui calculate_shipping
hug web calculate_shipping
hug design .
hug design --web .
cd "$HUG_BETA_HOME/projects/flutter-first/practice"
hug ui .
# After closing, check the same history in a browser
hug web .
```

Add a fictional entry, select it for correction and check that its identity
and the number of rows stay fixed. The active launcher selects Flutter in new
terminals. The previous tools open with `~/Projects/hug-beta/start previous`
without switching the active version. `~/Projects/hug-beta/start rollback`
restores b05cf2a8 + 81f678de at this checkpoint.
A scratch installation rejected a protocol mismatch without switching and
retained edits across rollback. Existing terminals keep their versions.

| Active Linux wheels | Source | Bytes |
| --- | --- | ---: |
| hug 3.0.0a2 | f618fec6 | 7,678,958 |
| hug-flutter 0.1.0a1 | b05cf2a8 | 18,255,666 |
| hug-studio 0.1.0a1 | 81f678de | 31,162,550 |

Total 57,097,174 bytes compared with 98,417,873 for the earlier Qt set of four
wheels, excluding the unchanged optional SDK and separate preview assets.
The active venv has no PySide6. The optional Qt source and older test
adapters remain during migration. Use `hug web --html` for semantic HTML.
[Earlier wheel timings](research/flutter-pair.md) and
[cross-host trials](research/flutter-studio2.md) apply to their listed builds.

## Decision and responsibilities

* Rust CLI selects the host before import. Rust source discovery supplies
  the reviewed module capability, visible sections and layout. Python
  resolves trusted live callables and applies binding and validation.
  Visibility and prefilled fields grant no authority.
* Native Flutter uses private pipes. Web uses a loopback session.
  Explicit `hug web --html TARGET` selects semantic pages in the new CLI.
* Core owns app clients, commands and the sole beta. The studio team
  owns `designer/` including both editor hosts. Share form controls.
  Mobile trials live under `flutter/mobile/`.

## Acceptance ledger

This table combines development trials across revisions.
A dash means unverified. Record widget and bridge checks separately.

| Source | Desktop | Web | Studio desktop | Studio web | Required check |
| --- | --- | --- | --- | --- | --- |
| greeting | 007 | – | – | – | spaces, 007 and empty |
| shipping | 12.5, examples | 45, examples | inert label save | inert open | bounds and examples |
| shipping + sum | – | reflow and results | – | – | simultaneous forms and reflow |
| practice | selected, stale, reopen | two clients, narrow | – | – | selected row, conflict and restart |
| workshop | selected, stale, reopen | two clients, narrow | – | – | row edit on Android too |
| board | close during read | persisted row | – | narrow | focus, refresh and paging |
| [protected desk](research/flutter-access.md) | retry and revocation | retry and revocation | – | – | role denial, revocation, stale draft |
| nested library | – | – | – | – | import marker, aliases, trust |
| large project | – | – | – | – | search, switching and keyboard |
| blank to saved app | – | greeting | – | stub and review | edit, undo and launch without editor |

## Packaged checks and next steps

On the active pair, the desktop check saved a label before importing,
closed studio and submitted once for 12.5. The browser check opened
studio without importing and returned 45 in the separate app. On the preceding core with the same clients, Chromium
at 375 pixels also passed [library review](flutter/LIBRARIES.md) with
calendar and math including cancellation and trusted inspection. The
release suite passed 227 checks with 10 skips. Dart analysis was clean
and 45 Flutter tests passed.

1. Repeat library review on desktop. Verify first-key focus after validation.
2. Compare desktop bridge fixtures with actual client behavior. Finish
   dynamic navigation, image rendering and guarded destination checks
   before removing the old code. See [current navigation](flutter/NAVIGATION.md).
3. Repeat the [offline Android workshop](flutter/mobile/README.md) on a
   physical device. Build the [iOS host](flutter/mobile/ios/README.md)
   with Apple tooling. Device sharing and offline sync remain separate.
4. Recheck offline install, rollback, retained SDK and edits on each pair.
   Keep the application renderer independent of the studio installation.

The studio source at 81f678de is now integrated on the framework branch.
The [Flutter studio walkthrough](designer/flutter/README.md) covers
starting blank, reviewing source, launching and stopping. The installed
renderer is unchanged from b05cf2a8. The fixture adapter in f618fec6
uses its session protocol and reports reset and focus as intent only.
An intermittent missing first character after a Chromium validation
failure remains under investigation. Recheck the field before submitting.

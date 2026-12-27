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
restores 907fd808 + b7a20553 and flutter-e88337d7ac56d771 at this checkpoint.
A scratch installation rejected a protocol mismatch without switching and
retained edits across rollback. Existing terminals keep their versions.

| Active Linux wheels | Source | Bytes |
| --- | --- | ---: |
| hug 3.0.0a2 | 60c42d84 | 7,676,072 |
| hug-flutter 0.1.0a1 | 60c42d84 | 18,182,978 |
| hug-studio 0.1.0a1 | 541bdde6 | 31,110,430 |

Total 56,969,480 bytes compared with 98,417,873 for the previous four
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

Require fresh evidence on the packaged release pair for each host.
A dash means unverified. Record widget and bridge checks separately.

| Source | Desktop | Web | Studio desktop | Studio web | Required check |
| --- | --- | --- | --- | --- | --- |
| greeting | 007 | – | – | – | spaces, 007 and empty |
| shipping | 12.5, examples | 45, examples | inert label save | inert open | bounds and examples |
| shipping + sum | – | reflow and results | – | – | simultaneous forms and reflow |
| practice | selected, stale, reopen | two clients, narrow | – | – | selected row, conflict and restart |
| workshop | selected, stale, reopen | two clients, narrow | – | – | row edit on Android too |
| board | close during read | persisted row | – | narrow | focus, refresh and paging |
| protected desk | – | – | – | – | role denial, revocation, stale draft |
| nested library | – | – | – | – | import marker, aliases, trust |
| large project | – | – | – | – | search, switching and keyboard |
| blank to saved app | – | – | – | – | edit, undo and launch without editor |

## Queue

1. Repeat the Qt-free wheel checks on every new client. Test incompatible
   clients before import, native and browser transports, semantic HTML
   without scripts, first frame, memory and package size.
2. Exercise correction and retained drafts. Extend guarded pages, multiple
   routes, nested discovery, file controls, examples, filters and keyboard
   navigation. Keep unsupported cases explicit.
3. Integrate the studio wheel. Rehearse paired offline update, failure,
   rollback and intact SDK. Retire Qt after equivalent coverage. Update
   the manual and launch defaults. Never substitute a different renderer.
4. Check actual Android packaging and document iOS prerequisites.
   Separate local execution evidence from remote service and sync work.

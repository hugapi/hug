# Flutter-first migration

See [HOPE 330](https://github.com/hugapi/HOPE/blob/91f2d53359981499ec94f373adb420fbaa75c125/all/HOPE-330--Flutter-Application-Rendering.md).
Development branch `codex/hug-3`. Baseline 99f075f9. Installed 907fd808 + b7a20553 with flutter-e88337d7ac56d771. Start with `~/Projects/hug-beta/start`, then run

```bash
hug-flutter
cd "$HUG_BETA_HOME/projects/flutter-first/practice"
hug ui .
# After closing, check the same history in a browser
hug web .
```

Add a fictional entry, select it for correction and check that its identity
and the number of rows stay fixed. The shell selector covers both studio
hosts too. This transitional bundle retains Qt for the previous shell
defaults and the previous Flutter studio for function edits. Open another
terminal to return to the defaults. `~/Projects/hug-beta/start rollback`
restores 5d325709 + b7a20553 and flutter-2d5062306556acc5 at this checkpoint.
A scratch installation rejected a protocol mismatch without switching,
rolled back and updated again with edits intact.

[Separate Qt-free wheel trials](research/flutter-pair.md) cover shipping,
inert studio edits, responsive drafts and HTML without scripts. Timings
and hashes apply to those builds only.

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
| shipping | 45 | exact field name | – | – | bounds and examples |
| shipping + sum | – | reflow and results | – | – | simultaneous forms and reflow |
| practice | selected, stale, reopen | two clients, narrow | – | – | selected row, conflict and restart |
| workshop | selected, stale, reopen | two clients, narrow | – | – | row edit on Android too |
| board | – | – | – | – | focus, refresh and paging |
| protected desk | – | – | – | – | role denial, revocation, stale draft |
| nested library | – | – | – | – | import marker, aliases, trust |
| large project | – | – | – | – | search, switching and keyboard |
| blank to saved app | – | – | – | – | edit, undo and launch without editor |

## Queue

1. Verify the client wheel in a Qt-free environment. Test incompatible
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

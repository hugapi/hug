# Flutter-first migration

See [HOPE 330](https://github.com/hugapi/HOPE/blob/91f2d53359981499ec94f373adb420fbaa75c125/all/HOPE-330--Flutter-Application-Rendering.md).
Development branch `codex/hug-3`. Baseline 99f075f9. Keep the verified
pair 5d325709 + b7a20553 with flutter-2d5062306556acc5 until replacement
passes the paired gates. Check `~/Projects/hug-beta/start status`.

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
| greeting | – | – | – | – | spaces, 007 and empty |
| shipping | – | – | – | – | bounds and examples |
| shipping + sum | – | – | – | – | simultaneous forms and reflow |
| practice | – | – | – | – | selected row, conflict and restart |
| workshop | – | – | – | – | row edit on Android too |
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

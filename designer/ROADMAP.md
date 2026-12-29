# Delivery gates

Follow [hug's pinned proposals](../ROADMAP.md), especially
[HOPE 313](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-313--Visual-Interface-Authoring.md).
[HOPE 326](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-326--Native-and-Web-Interfaces.md)
requires evidence from both desktop and browser for each applicable gate.
Native is the default for `hug design` and `hug ui`. Check the default
with the matched Flutter wheels and with a missing renderer, `hug design --web`, `hug web`, and URL-only `--no-open`.
A missing desktop dependency must give instructions without opening a browser.
These gates belong to hug studio. hug tracks its own gates. Work can
overlap. A gate needs evidence for the whole outcome, including failure
cases. [Status](IMPLEMENTATION_STATUS.md) lists verified slices.

## A small change at every gate

[Progressive Complexity](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-331--Progressive-Complexity.md)
and [First-Class Invariants](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-332--First-Class-Invariants.md)
apply across the milestones. Use the [studio acceptance walk](research/acceptance/progression.md)
before adding a required concept. Record the immediate benefit and the
cost of the next change, including what happens on removal. Keep evidence
separate for each editor and app renderer.

- First open an ordinary untyped greeting. Show text supplied by the
  local interface and an unknown Python type. Check that a first label
  edit requires no authored page and reset reveals current defaults.
- Follow one rule from its declaration through controls, authoritative
  validation, inspection, help, schemas, tests and the change review.
  Show partial coverage and opaque behavior. Never add an executable
  rule to presentation settings or derive permission from validation.
- Test one correction in a disposable log. Check stable identity and
  count, stale edits, rollback before commit and refresh after commit.
  Make generated trials and regression capture separate opt-in steps.

## Shared Flutter renderer for private beta 1

[HOPE 330](https://github.com/hugapi/HOPE/blob/91f2d53359981499ec94f373adb420fbaa75c125/all/HOPE-330--Flutter-Application-Rendering.md) supersedes the toolkit choice in HOPE 326. Keep one definition and
one set of access rules across desktop, phone and web applications. Keep
semantic HTML for websites, documentation and progressive enhancement.

1. Ship a [private Flutter editor](flutter/README.md) with both bridges,
   inert shared controls, reviewed creation, save, refresh and conflict tests.
   Check an app restart without studio. Retain the existing editors throughout.
2. Verify the [offline exercise](research/acceptance/offline-log.md) from an
   empty folder. Preserve history, correction and reactive connections across
   hosts. Move page composition, connections, recovery and remaining tools
   into Flutter before considering a default change.
3. Require packaged desktop, web and real on-device phone tests including
   offline restart, local data lifetime, permissions, large text, screen
   readers, failure and denial. Prove upgrade and rollback before migration.

## Adaptive applications for private beta 1

[HOPE 329](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-329--Adaptive-Application-Discovery-and-Layout.md)
starts with shipping and sum in one application. Test the two independent
forms first. Follow with nested projects, duplicate names, keyboard search,
inherited preferences and reviewed edits that survive a change of host.
An authored page keeps priority. Discovery must never run the application.
See the [walkthrough](research/acceptance/private-beta.md).

| Gate | Prerequisite | Exit demonstration |
| --- | --- | --- |
| M0 Foundation | Agreed contracts | Isolated reproducible wheel pair, CI and static inspection, research, measured baseline and safety review |
| M1 Ordinary functions | M0 | Customize shipping by name, review and reopen, exercise keyboard, undo, reset and conflicts. Confirm identical Python, CLI and HTTP behavior and remove hug studio. |
| M2 Visual composition | M1 and static component descriptions | Build a responsive layout from independent functions and reusable components. Insert, select, move, nest, copy, paste and remove with keyboard and pointer. Inspect the resulting source without the editor. |
| M3 Reactive applications | M2 and hug event semantics | Author and trace explicit form and table relationships. Verify the persistent board, denial, validation, focus, draft preservation, independent paging and two browsers. |
| M4 Applications and sites | M2–M3 and shared routing | Create pages, navigation, shared sections and a theme. Exercise all eight apps, access checks, concurrent users and private data. |
| M5 Professional editing | M1–M4 | Demonstrate source synchronization, safe repairs, an extensible custom component, visual debugging, accessibility review and recovery across editors. |
| M6 Hardening | Instrument from M0 | Measure realistic and large tasks, sustained editing, memory, file churn, comparable environments and owner comprehension and usability in the [solo walkthrough](research/trials/owner.md). Audit threats, accessibility and recovery. |
| M7 Release | All above | Test an aligned candidate pair, upgrades, clean installs and removal across supported systems. Verify tutorials, examples, compatibility and release process. Publication needs separate authorization. |

The [backlog](BACKLOG.md) tracks work in progress. Record proposed
changes to shared behavior with the hug maintainers first. Document
explicitly agreed deferrals separately from open work.

[HOPE 327](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-327--First-Class-Examples.md)
adds examples to the ordinary function and professional editing gates.
Verify named inputs, synthetic states, independent expectations and actual
results in both hosts. Exercise companion review, repair, recovery and
the transition from a stub to tested Python. Check privacy, inert loading
and deliberate adapter execution separately.

[HOPE 328](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-328--Using-Existing-Python-Libraries.md)
adds library browsing to discovery and composition. Check module and
callable selection in both hosts, including aliases, competing origins,
declared and inferred input evidence, explicit execution and app reuse.
Use `calendar.isleap`, `colorsys.rgb_to_hsv`, `math.sqrt` and the
[nested package](research/acceptance/library_explorer_fixture.py).
Verify imports and calls separately and preserve dependency bytes.

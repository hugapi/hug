# Visual application authoring

Track the [accepted foundation](https://github.com/hugapi/HOPE/blob/4e39262701be933871932fb598d8f0658788728e/all/HOPE-333--Visual-Application-Authoring.md)
against [the milestone](../STUDIO_GOAL.md) at 74d7e641. A check requires an
installed workflow and recorded evidence. A widget test alone cannot close
one. Use disposable projects. Leave beta installation to the coordinated
three-wheel rehearsal. Do not modify existing sessions or personal files.

## Code first

- [ ] Open the [activity module](flutter/fixtures/activities.py) by file and
  directory in both hosts. See the inferred layout, select layers, fields
  and results in place, and keep context in the inspector. Verify no imports,
  editable generated timestamps, private values or hidden live controls.
- [ ] Exclude and restore export, add a heading and instructions, rearrange
  with pointer and keyboard. Compare a wide table and narrow cards, map and
  reset fields. Preserve Python byte for byte. Time the first edit and a
  subsequent hand edit. Count decisions and repeated declarations.
- [ ] Save and close both studios. Run each Flutter host without studio.
  Verify one write, one refresh, retained drafts, invalid input, failed
  refresh with read-only retry, no resize work, selection and pagination.
- [ ] Prove automatic additions, curated membership, content-only,
  restoration, alias, rename, duplicate, private and stale field handling.
  Demonstrate per-interface membership independent of authorization.
- [ ] Exercise exact sparse diff, undo, redo, comments, external edits,
  conflict comparison, interrupted save recovery and per-property reset.

## Screen and behavior

- [ ] Nested rows, columns, stacks, grids, groups, cards and tabs. Insert,
  move, resize, wrap, align, set proportions, padding and bounds. Duplicate,
  remove, undo and check reading order and overflow with keyboard and pointer.
- [ ] Labels, heading, paragraph, help, icons, meaningful and decorative
  local images, links, buttons, dividers, fixed and flexible space. No remote
  reads or implicit mounts. Shared definition, placement and detach.
- [ ] Automatic, tables, lists, cards, grids, timelines, calendars, charts,
  summaries, structured JSON, selection and custom views. Field order, titles,
  subtitle, badges, icons, formats and grouping. Explain incompatible shapes,
  stale mappings, authorized projection and identity across all surfaces.
- [ ] Trace passive snapshots, explicit reads, writes, confirmation,
  validation, success refresh, focus, clear, retain, navigation, selected
  row prefill without submit, retries and denial. Test two views of one read.
- [ ] Compare synchronized desktop, tablet, iPhone, Android and browser sizes,
  light and dark, enlarged text and independent synthetic empty, one, many,
  long, loading, invalid, denied, offline and failed states. Distinguish
  simulations, safe examples, real runs and actual devices.
- [ ] Property provenance and reset across project, package, module, page,
  placement, target and authored precedence. Reject ties. Verify parent edits
  and target differences without duplicated behavior or additional authority.
- [ ] Shared typography, colors, spacing, shape and interaction tokens,
  accessible names and contrast. Scoped website CSS with external reference
  review and semantic reading and submission with CSS disabled.

## Studio first and round trips

- [ ] Start empty. Sketch, bind, generate typed Python, review imports and
  effects, open the chosen editor, replace the placeholder, reflect changes
  and return through the opposite studio. Keep mocks inert and stubs explicit.
- [ ] Promote to a page or reusable section. Add routes and navigation,
  inspect registration, preserve unrelated opaque code, update one use
  independently. Reopen, save, undo and run without studio.
- [ ] Separate preview, selection and application Run. Show dependencies,
  save state and exact context for project, package, module, page, route,
  group, section, component, function, field, action and result. Check a
  guarded placement under denial, credentials, parameters, trust, stale
  selections and managed Stop in all four host combinations.
- [ ] Independent review, paired update and rollback rehearsal, current
  sessions, QuickPython and project integrity, one verified beta update.
  No public release or external trial.

## Interaction decisions

Keep the live scope visible during selection. Put overrides at the point
of change and make inheritance and reset explicit. [Webflow's breakpoint
guide](https://help.webflow.com/hc/en-us/articles/33961300305811-Breakpoints-overview)
illustrates showing the source of a style at a selected width. In studio
the first choice is shared across widths. A width-specific choice belongs
only to that width range. Use the shared Rust planner for persisted meaning
and the same Flutter controls for sample and application rendering.

## Installed evidence

All runs use disposable fictional data. The independent environment has
the core and Flutter renderer installed without studio. These are private
development builds, unrelated to the active beta slots.

| Studio | Core and Flutter | Installed check |
| --- | --- | --- |
| e5c9eb78 | c39affd0 | Chromium opened the file and directory without importing Python. A reviewed layout excluded export, added content, rearranged tools and mapped the table and cards. Invalid input produced no write. Correction produced one write and one refresh. A resize preserved the draft. |
| e5c9eb78 | c39affd0 | Isolated Linux desktop editor under KWin saved the fictional module layout and left the source and import sentinel untouched. Independent native app showed a generated timestamp, retained the unsent second entry through a 472 px window and back. No separate native refresh count in this check. |
| 69aa6b84 | 564a8a71 | Installed Chromium repeated the activity workflow, then used a blank folder, typed record, stale-layout rejection, reviewed save, disposable Vim adapter at the stub, implementation, reopen and independent app correction. A third run nested the two tools in tabs, curated membership, added a new function, explicitly included and undid it, and kept a draft while switching tabs. |
| 69aa6b84 | 564a8a71 | Native Linux editor started blank and saved a dataclass with generated timestamp, writer stub, process-local list, reader and a separate heading override. No native editor handoff or independent blank-project run in this check. |

Reproduce with isolated launcher wrappers accepting `hug` followed by CLI
arguments, one with studio and one with only the two runtime wheels.

```sh
python -IB flutter/rehearse_visual.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_blank.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_nested.py "$studio" --app-launcher "$runtime"
```
